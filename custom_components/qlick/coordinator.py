"""Coordinator: the single entry point for button presses and activity switches.

It holds no domain state. It asks the QlickRemote what a press means and hands the result
to the Executor. Every way of pressing a button (a bound trigger, the `remote` entity)
ends up in `press`, and every way of changing the activity in `switch`, so they
cannot behave differently.

A switch turns devices on and off and runs the activities' own actions, which takes time.
Each remote runs one at a time, and the last one asked for wins: it interrupts the one in
progress. Only what must not be cut off half way, shutdown actions and a power command that
was already sent, finishes first. Different remotes do not wait for each other.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine, Iterator
from dataclasses import dataclass, field
from typing import Any
from weakref import WeakKeyDictionary

from .activity import SHUTDOWN, STARTUP
from .errors import ConfigError
from .executor import Executor, Step, owner_for
from .mapping import ResolvedSwitch
from .persistence import Persistence
from .qlick_remote import QlickRemote
from .steps import actions_step, power_step, ready_step, start_time
from .tracker import DeviceTracker, Starting

_LOGGER = logging.getLogger(__name__)


@dataclass(eq=False)
class _Switch:
    """One request to switch, from when it is made until it has completed or was replaced."""

    target: str | None
    replaces: _Switch | None
    interrupted: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None


class _Work:
    """What the Coordinator is busy with for one remote."""

    def __init__(self) -> None:
        self.newest: _Switch | None = None
        self.tasks: set[asyncio.Task[None]] = set()
        # The ones that turn off a device once it has started.
        self.late: set[asyncio.Task[None]] = set()
        # Held while deciding which devices to change, and while a device that has become
        # ready is turned off, so that a switch never decides on a state that is changing.
        self.deciding = asyncio.Lock()

    def start(self, coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task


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
        to where the remote already is, or is going, starts nothing. Off in Off is the
        exception: it turns off what is still on from the last activity. Raises ConfigError
        if the activity does not exist.
        """
        remote.check_target(target)
        work = self._work.setdefault(remote, _Work())
        newest = work.newest
        if newest is None:
            current, last = remote.current_activity, remote.last_activity
            if target is not None and current is not None and target == current.id:
                return
            if target is None and current is None and (last is None or not last.devices):
                return
        elif newest.target == target:
            await self._wait_for(remote, newest)
            return
        else:
            newest.interrupted.set()
        switch = _Switch(target, replaces=newest)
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
        try:
            if switch.replaces is not None:
                assert switch.replaces.task is not None
                await asyncio.wait({switch.replaces.task})
                switch.replaces = None
            if not switch.interrupted.is_set():
                await self._run_switch(remote, work, switch, context)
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
        self, remote: QlickRemote, work: _Work, switch: _Switch, context: Any
    ) -> None:
        """End the old activity, change the devices, and start the new activity."""
        in_off = remote.current_activity is None and switch.target is None
        last = remote.last_activity
        new = remote.begin_switch(switch.target)
        needed = new.devices if new is not None else ()
        async with work.deciding:
            if switch.interrupted.is_set():
                return
            changes = self._devices.claim(
                remote.id,
                [device.entity_id for device in needed],
                also_leaving=last.device_ids if in_off and last is not None else (),
            )
        for entity_id in changes.turn_off_when_ready:
            late = work.start(self._turn_off_when_ready(work, entity_id, context))
            work.late.add(late)
            late.add_done_callback(work.late.discard)
        turned_off = {power_step(d, on=False): d for d in changes.turn_off}
        turned_on = {
            power_step(d.entity_id, on=True): d for d in needed if d.entity_id in changes.turn_on
        }
        waits: dict[Step, Starting] = {}

        def plan() -> Iterator[list[Step]]:
            """The steps, in order. Each is made when the one before it has ended."""
            old = remote.activity_to_end
            if old is not None:
                if (ending := actions_step(remote.id, old, SHUTDOWN)) is not None:
                    yield [ending]
                remote.note_shutdown_ran()
            for step in (*turned_off, *turned_on):
                if switch.interrupted.is_set():
                    return
                yield [step]
            if switch.interrupted.is_set():
                return
            for device in needed:  # also those that were already starting
                if (starting := self._devices.starting(device.entity_id)) is not None:
                    waits[ready_step(starting)] = starting
            yield list(waits)  # all at the same time
            if switch.interrupted.is_set() or new is None:
                return
            remote.note_startup_begins()
            if (beginning := actions_step(remote.id, new, STARTUP)) is not None:
                yield [beginning]

        steps = self._executor.run_steps(plan(), context, switch.interrupted)
        async for step, worked in steps:
            if step in turned_off:
                self._devices.record_off(turned_off[step], worked)
            elif step in turned_on:
                device = turned_on[step]
                self._devices.record_on(device, worked, start_time(device))
            elif step in waits:
                self._devices.record_ready(waits[step], worked)
        if new is None:
            await self._until_all_are_off(work, switch)

    async def _until_all_are_off(self, work: _Work, switch: _Switch) -> None:
        """Wait for the devices that are still starting, also those an earlier switch left."""
        interrupted = asyncio.ensure_future(switch.interrupted.wait())
        try:
            while work.late and not switch.interrupted.is_set():
                await asyncio.wait(
                    {*work.late, interrupted}, return_when=asyncio.FIRST_COMPLETED
                )
        finally:
            interrupted.cancel()

    async def _turn_off_when_ready(self, work: _Work, entity_id: str, context: Any) -> None:
        """Turn off a device that is still starting, unless something needs it by then."""
        while (starting := self._devices.starting(entity_id)) is not None:
            worked = await self._executor.run_step(ready_step(starting), context)
            self._devices.record_ready(starting, worked)
        async with work.deciding:
            if self._devices.take_off_when_ready(entity_id):
                worked = await self._executor.run_step(power_step(entity_id, on=False), context)
                self._devices.record_off(entity_id, worked)

    async def press(
        self,
        remote: QlickRemote,
        button: str,
        source: str = "trigger",
        run_variables: dict[str, Any] | None = None,
        context: Any = None,
    ) -> dict[str, Any]:
        """Handle one press. Never raises: a failing action must not break triggers.

        Returns what happened: whether anything was mapped and whether it failed.
        """
        found = remote.resolve(button)
        if found is None:
            return {"mapped": False}
        if isinstance(found, ResolvedSwitch):
            return await self._press_switch(remote, button, found.target, context)
        variables = dict(run_variables or {})
        variables.update(
            qlick_remote=remote.id, qlick_button=button, qlick_source=source
        )
        owner = owner_for(remote.id, found.scope, button)
        try:
            await self._executor.run(owner, found.actions, variables, context)
        except ConfigError as err:
            # A mapping that cannot be built does nothing. It does not fall back to
            # another mapping, which could do something the person did not intend.
            _LOGGER.warning(
                "The %s action for %s could not be built, so nothing ran: %s",
                found.scope,
                button,
                err.message,
            )
            return {"mapped": True, "scope": found.scope, "error": True}
        except Exception:  # noqa: BLE001 - a bad action must not stop Qlick
            _LOGGER.exception("The %s action for %s failed", found.scope, button)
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
