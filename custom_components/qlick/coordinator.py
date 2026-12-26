"""Coordinator: the single entry point for button presses and activity switches.

It holds no domain state. It asks the QlickRemote what a press means and hands the result
to the Executor. Every way of pressing a button (a bound trigger, the `remote` entity)
ends up in `press`, and every way of changing the activity in `switch`, so they
cannot behave differently.

A switch turns devices on and off and runs the activities' own actions, which takes time.
Switches of one remote run one at a time, in the order they were asked for. Different
remotes do not wait for each other.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from weakref import WeakKeyDictionary

from .activity import SHUTDOWN, STARTUP, WHEN_ON, Activity
from .errors import ConfigError
from .executor import Executor, owner_for
from .mapping import ResolvedSwitch
from .persistence import Persistence
from .qlick_remote import QlickRemote
from .steps import actions_step, power_step, ready_step
from .tracker import DeviceTracker

_LOGGER = logging.getLogger(__name__)


class Coordinator:
    def __init__(
        self, executor: Executor, devices: DeviceTracker, persistence: Persistence
    ) -> None:
        self._executor = executor
        self._devices = devices
        self._persistence = persistence
        self._locks: WeakKeyDictionary[QlickRemote, asyncio.Lock] = WeakKeyDictionary()
        self._switches: WeakKeyDictionary[QlickRemote, set[asyncio.Task[None]]] = (
            WeakKeyDictionary()
        )

    async def switch(self, remote: QlickRemote, target: str | None, context: Any = None) -> None:
        """Switch a remote to an activity, or to None, which is Off, and wait until it has.

        Switching to what is already current does nothing. Raises ConfigError if the
        activity does not exist.
        """
        # A task of its own, so the switch completes even if the caller is cancelled,
        # such as an automation that restarts.
        task = asyncio.create_task(self._switch_in_turn(remote, target, context))
        tasks = self._switches.setdefault(remote, set())
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            caller = asyncio.current_task()
            if not task.cancelled() or (caller is not None and caller.cancelling()):
                raise
            _LOGGER.info("A switch of remote %s was cancelled", remote.id)

    async def cancel(self, remote: QlickRemote) -> None:
        """End a switch in progress, and any that wait for it. The activity stays the same."""
        tasks = list(self._switches.get(remote, ()))
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def finish(self, remote: QlickRemote) -> None:
        """Wait until every switch asked for so far has ended."""
        async with self._lock(remote):
            pass

    def _lock(self, remote: QlickRemote) -> asyncio.Lock:
        return self._locks.setdefault(remote, asyncio.Lock())

    async def _switch_in_turn(
        self, remote: QlickRemote, target: str | None, context: Any
    ) -> None:
        async with self._lock(remote):
            current = remote.current_activity
            if target == (current.id if current is not None else None):
                return
            activity = remote.begin_switch(target)
            try:
                await self._run_switch(remote, current, activity, context)
                remote.activate(target)
            finally:
                remote.abandon_switch()  # does nothing once the activity has changed
            self._persistence.save(remote.id, remote.to_saved())

    async def _run_switch(
        self, remote: QlickRemote, old: Activity | None, new: Activity | None, context: Any
    ) -> None:
        """Run the old activity's shutdown, change the devices, and run the new one's startup."""
        needed = new.devices if new is not None else ()
        changes = self._devices.claim(remote.id, [device.entity_id for device in needed])
        ending = actions_step(remote.id, old, SHUTDOWN) if old is not None else None
        starting = actions_step(remote.id, new, STARTUP) if new is not None else None
        turned_off = {power_step(d, on=False): d for d in changes.turn_off}
        turned_on = {power_step(d, on=True): d for d in changes.turn_on}
        waits = {
            step: device
            for device in needed
            if device.entity_id in changes.turn_on
            and (step := ready_step(device)) is not None
        }
        plan = [
            [ending] if ending is not None else [],
            *([step] for step in (*turned_off, *turned_on)),
            list(waits),  # all at the same time
            [starting] if starting is not None else [],
        ]
        came_on = set()
        async for step, worked in self._executor.run_steps(plan, context):
            if not worked:
                continue
            if step in turned_off:
                self._devices.record(turned_off[step], False)
            elif step in turned_on:
                self._devices.record(turned_on[step], True)
                came_on.add(turned_on[step])
            elif step in waits:
                # Its entity had until now to catch up. A delay alone does not prove that
                # a device is on, so then its power step must have worked too.
                device = waits[step]
                if device.ready == WHEN_ON or device.entity_id in came_on:
                    self._devices.record(device.entity_id, True)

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
