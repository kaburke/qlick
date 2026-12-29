"""Coordinator: the single entry point for button presses and activity switches.

It holds no domain state. It asks the QlickRemote what a press means and hands the result
to the Executor. Every way of pressing a button (a bound trigger, the `remote` entity)
ends up in `press`, and every way of changing the activity in `switch`, so they
cannot behave differently.

A switch turns devices on and off and runs the activities' own actions, which takes time.
Each remote runs one at a time, and the last one asked for wins: it interrupts the one in
progress. Only what must not be cut off half way, shutdown actions and a power command that
was already sent, finishes first. Different remotes do not wait for each other.

In a switch to an activity, turning devices off is a task of its own, which nothing waits
for: a device that is still starting can only be turned off later, and the new activity has
no use for it. A switch to Off is done when they are off, so there it is part of the switch.

A switch to where the remote already is starts it again, without the shutdown actions. Help
is a switch to wherever that is.

What is on or ready is for the DeviceTracker to say. The Coordinator never reads an entity.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine, Iterable
from dataclasses import dataclass, field
from typing import Any
from weakref import WeakKeyDictionary

from .activity import SHUTDOWN, STARTUP, Activity
from .const import PRESS
from .errors import ConfigError
from .executor import Executor, owner_for
from .mapping import CURRENT, ResolvedSwitch
from .persistence import Persistence
from .qlick_remote import QlickRemote
from .steps import actions_step, power_step
from .tracker import DeviceTracker

_LOGGER = logging.getLogger(__name__)

# How often a switch sends "on" to a device that is not on. A command can get lost, such as
# one by infrared, so once is too few. If the second has no effect either, the equipment or
# its entity is the problem, and more would only hold up the switch.
ON_ATTEMPTS = 2


@dataclass(eq=False)
class _Switch:
    """One request to switch, from when it is made until it has completed or was replaced."""

    target: str | None
    replaces: _Switch | None
    again: bool = False  # the target is the current activity
    interrupted: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None


class _Work:
    """What the Coordinator is busy with for one remote."""

    def __init__(self) -> None:
        self.newest: _Switch | None = None
        self.tasks: set[asyncio.Task[None]] = set()
        # Turning off what the last switch to an activity left, and how to stop that.
        self.turning_off: asyncio.Task[None] | None = None
        self.stop_turning_off = asyncio.Event()

    def start(self, coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task


async def _is_set_within(event: asyncio.Event, seconds: float) -> bool:
    """Wait for an event, but no longer than this. Returns whether it is set."""
    try:
        async with asyncio.timeout(seconds):
            await event.wait()
    except TimeoutError:
        pass
    return event.is_set()


class Coordinator:
    def __init__(
        self, executor: Executor, devices: DeviceTracker, persistence: Persistence
    ) -> None:
        self._executor = executor
        self._devices = devices
        self._persistence = persistence
        self._work: WeakKeyDictionary[QlickRemote, _Work] = WeakKeyDictionary()

    async def switch(self, remote: QlickRemote, target: str | None, context: Any = None) -> None:
        """Switch a remote to an activity, or to None, which is Off.

        Returns when the switch has completed, or when a newer one has replaced it. A switch
        to where the remote is already going starts nothing. One to where it already is puts
        right what is not as it should be: the current activity starts again, and Off turns
        off what is still on from the last activity. Raises ConfigError if the activity does
        not exist.

        CURRENT, which is Help, is a switch to where the remote already is. It does nothing
        while a switch is in progress: that is putting things right already.
        """
        work = self._work.setdefault(remote, _Work())
        newest = work.newest
        current = remote.current_activity
        if target == CURRENT:
            if newest is not None:
                return
            target = current.id if current is not None else None
        remote.check_target(target)
        again = False
        if newest is None:
            again = current is not None and target == current.id
            last = remote.last_activity
            if target is None and current is None and (last is None or not last.devices):
                return
        elif newest.target == target:
            await self._wait_for(remote, newest)
            return
        else:
            newest.interrupted.set()
        switch = _Switch(target, replaces=newest, again=again)
        # A task of its own, so the switch completes even if the caller is cancelled,
        # such as an automation that restarts.
        switch.task = work.start(self._take_over(remote, work, switch, context))
        work.newest = switch
        await self._wait_for(remote, switch)

    async def _wait_for(self, remote: QlickRemote, switch: _Switch) -> None:
        task = switch.task
        assert task is not None
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            caller = asyncio.current_task()
            if not task.cancelled() or (caller is not None and caller.cancelling()):
                raise
            _LOGGER.info("A switch of remote %s was cancelled", remote.id)

    async def cancel(self, remote: QlickRemote) -> None:
        """Stop everything in progress for a remote. The current activity stays the same."""
        work = self._work.get(remote)
        if work is None:
            return
        tasks = list(work.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if work.newest is not None:  # it was cancelled before it had begun
            self._end(remote, work)

    async def finish(self, remote: QlickRemote) -> None:
        """Wait until no switch is in progress."""
        work = self._work.get(remote)
        while work is not None and work.newest is not None:
            assert work.newest.task is not None
            await asyncio.wait({work.newest.task})

    async def _take_over(
        self, remote: QlickRemote, work: _Work, switch: _Switch, context: Any
    ) -> None:
        """Run a switch, once the one it replaces has let go."""
        continues = switch.replaces is not None
        try:
            if switch.replaces is not None:
                assert switch.replaces.task is not None
                await asyncio.wait({switch.replaces.task})
                switch.replaces = None
            if not switch.interrupted.is_set():
                await self._run_switch(remote, work, switch, continues, context)
            if not switch.interrupted.is_set():
                remote.activate(switch.target)
        finally:
            if work.newest is switch:
                self._end(remote, work)

    def _end(self, remote: QlickRemote, work: _Work) -> None:
        work.newest = None
        remote.abandon_switch()  # does nothing once the activity has changed
        self._persistence.save(remote.id, remote.to_saved())

    async def _run_switch(
        self,
        remote: QlickRemote,
        work: _Work,
        switch: _Switch,
        continues: bool,
        context: Any,
    ) -> None:
        """End the old activity, change the devices, and start the new activity.

        `continues` says that this switch replaced one that had not completed.
        """
        in_off = remote.current_activity is None and switch.target is None
        last = remote.last_activity
        new = remote.begin_switch(switch.target)
        # This switch may need what the last one is about to turn off.
        work.stop_turning_off.set()
        # Starting it again does not leave the activity. If that is interrupted, the switch
        # that does leave it still has to run the shutdown actions.
        if not switch.again and (old := remote.activity_to_end) is not None:
            if (ending := actions_step(remote.id, old, SHUTDOWN)) is not None:
                await self._executor.run_step(ending, context)
            remote.note_shutdown_ran()
        if work.turning_off is not None and not work.turning_off.done():
            # A command that was already sent finishes.
            await asyncio.wait({work.turning_off})
        if switch.interrupted.is_set():
            return
        if switch.again and new is not None:
            self._devices.claim_again(remote.id, new.device_ids)
        else:
            self._devices.claim(
                remote.id,
                new.device_ids if new is not None else (),
                also_leaving=last.device_ids if in_off and last is not None else (),
                continues=continues,
            )
        if new is None:
            await self._turn_off(remote, switch.interrupted, context)
            return
        work.stop_turning_off = asyncio.Event()
        work.turning_off = work.start(self._turn_off(remote, work.stop_turning_off, context))
        await self._turn_on(remote, new, switch.interrupted, context)
        if switch.interrupted.is_set():
            return
        remote.note_startup_begins()
        if (beginning := actions_step(remote.id, new, STARTUP)) is not None:
            async for _ in self._executor.run_steps([beginning], context, switch.interrupted):
                pass

    async def _turn_on(
        self, remote: QlickRemote, activity: Activity, interrupted: asyncio.Event, context: Any
    ) -> None:
        """Turn on what an activity needs, and wait until all of it is ready."""
        for _ in range(ON_ATTEMPTS):
            turn_on = self._devices.changes(remote.id).turn_on
            steps = {
                power_step(d.entity_id, on=True): d
                for d in activity.devices
                if d.entity_id in turn_on
            }
            async for step, worked in self._executor.run_steps(steps, context, interrupted):
                self._devices.record_on(steps[step], worked)
            # Also what was already starting, for this remote or for another one.
            await self._until_ready(activity.device_ids, interrupted)
            if interrupted.is_set():
                return
        for entity_id in self._devices.changes(remote.id).turn_on:
            _LOGGER.warning("%s did not come on, so %s starts without it", entity_id, activity.name)

    async def _until_ready(self, devices: Iterable[str], interrupted: asyncio.Event) -> None:
        devices = tuple(devices)
        while seconds := max(map(self._devices.ready_in, devices), default=0):
            if await _is_set_within(interrupted, seconds):
                return

    async def _turn_off(self, remote: QlickRemote, stop: asyncio.Event, context: Any) -> None:
        """Turn off what a remote let go of. What is still starting is turned off when ready."""
        while not stop.is_set():
            changes = self._devices.changes(remote.id)
            if changes.turn_off:
                entity_id = changes.turn_off[0]
                self._devices.begin_off(entity_id)
                worked = await self._executor.run_step(power_step(entity_id, on=False), context)
                self._devices.record_off(entity_id, worked)
            elif changes.not_yet:
                await _is_set_within(stop, min(map(self._devices.ready_in, changes.not_yet)))
            else:
                return

    async def press(
        self,
        remote: QlickRemote,
        button: str,
        source: str = "trigger",
        run_variables: dict[str, Any] | None = None,
        context: Any = None,
        gesture: str = PRESS,
    ) -> dict[str, Any]:
        """Handle one press, or a hold: `gesture` says which. Never raises: a failing action
        must not break triggers.

        Returns what happened: whether anything was mapped and whether it failed.
        """
        found = remote.resolve(button, gesture)
        if found is None:
            return {"mapped": False}
        if isinstance(found, ResolvedSwitch):
            return await self._press_switch(remote, button, found.target, context)
        variables = dict(run_variables or {})
        variables.update(
            qlick_remote=remote.id, qlick_button=button, qlick_source=source
        )
        owner = owner_for(remote.id, found.scope, button, found.gesture)
        try:
            await self._executor.run(owner, found.actions, variables, context)
        except ConfigError as err:
            # A mapping that cannot be built does nothing. It does not fall back to
            # another mapping, which could do something the person did not intend.
            _LOGGER.warning(
                "The %s action for %s (%s) could not be built, so nothing ran: %s",
                found.scope,
                button,
                found.gesture,
                err.message,
            )
            return {"mapped": True, "scope": found.scope, "error": True}
        except Exception:  # noqa: BLE001 - a bad action must not stop Qlick
            _LOGGER.exception(
                "The %s action for %s (%s) failed", found.scope, button, found.gesture
            )
            return {"mapped": True, "scope": found.scope, "error": True}
        return {"mapped": True, "scope": found.scope}

    async def _press_switch(
        self, remote: QlickRemote, button: str, target: str | None, context: Any
    ) -> dict[str, Any]:
        try:
            await self.switch(remote, target, context)
        except ConfigError as err:
            _LOGGER.warning("The switch for %s did nothing: %s", button, err)
            return {"mapped": True, "error": True}
        return {"mapped": True}
