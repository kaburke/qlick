"""Coordinator: the single entry point for button presses and activity switches.

It holds no domain state. It asks the QlickRemote what a press means and hands the result
to the Executor. Every way of pressing a button (a bound trigger, the `remote` entity)
ends up in `press`, and every way of changing the activity in `switch`, so they
cannot behave differently.

A switch turns devices on and off, which takes time. Switches of one remote run one at a
time, in the order they were asked for. Different remotes do not wait for each other.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from weakref import WeakKeyDictionary

from .const import POWER_TIME_LIMIT
from .errors import ConfigError
from .executor import Executor, Step, owner_for
from .mapping import ResolvedSwitch
from .persistence import Persistence
from .qlick_remote import QlickRemote
from .tracker import DeviceTracker

_LOGGER = logging.getLogger(__name__)


def _power_step(device: str, on: bool) -> Step:
    """The step that turns one device on or off, with the standard action of its domain."""
    domain = device.partition(".")[0]
    action = {
        "action": f"{domain}.turn_{'on' if on else 'off'}",
        "target": {"entity_id": device},
    }
    return Step(f"Turning {'on' if on else 'off'} {device}", [action], POWER_TIME_LIMIT)


class Coordinator:
    def __init__(
        self, executor: Executor, devices: DeviceTracker, persistence: Persistence
    ) -> None:
        self._executor = executor
        self._devices = devices
        self._persistence = persistence
        self._locks: WeakKeyDictionary[QlickRemote, asyncio.Lock] = WeakKeyDictionary()
        self._switches: set[asyncio.Task[None]] = set()

    async def switch(self, remote: QlickRemote, target: str | None, context: Any = None) -> None:
        """Switch a remote to an activity, or to None, which is Off, and wait until it has.

        Switching to what is already current does nothing. Raises ConfigError if the
        activity does not exist.
        """
        # A task of its own, so the switch completes even if the caller is cancelled,
        # such as an automation that restarts.
        task = asyncio.create_task(self._switch_in_turn(remote, target, context))
        self._switches.add(task)
        task.add_done_callback(self._switches.discard)
        await asyncio.shield(task)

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
                await self._change_devices(
                    remote, activity.devices if activity is not None else (), context
                )
                remote.activate(target)
            finally:
                remote.abandon_switch()  # does nothing once the activity has changed
            self._persistence.save(remote.id, remote.to_saved())

    async def _change_devices(
        self, remote: QlickRemote, devices: tuple[str, ...], context: Any
    ) -> None:
        """Turn on what is needed now and off what no remote needs any more."""
        turn_off, turn_on = self._devices.claim(remote.id, devices)
        changes = [(device, False) for device in turn_off] + [(device, True) for device in turn_on]
        steps = [_power_step(device, on) for device, on in changes]
        failed = await self._executor.run_steps(steps, context)
        for step, (device, on) in zip(steps, changes, strict=True):
            if step not in failed:
                self._devices.record(device, on)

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
