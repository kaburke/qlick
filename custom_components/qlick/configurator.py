"""Configurator: keeps the live pieces in step with a QlickRemote's configuration.

A QlickRemote only holds configuration. Making it live means registering its triggers
(Listener) and building its scripts (Executor). The Configurator does that when a
remote starts, and again on every change, and it saves the result.

Every change is checked first and committed last, so a change that Home Assistant
refuses leaves everything exactly as it was:

    1. check the change against the QlickRemote (nothing changes)
    2. make it live: register the new triggers, or build the new script
       (if Home Assistant refuses, stop here: the old ones are still in place)
    3. commit it to the QlickRemote, which cannot fail after step 1
    4. save it through Persistence

It also remembers what could not be made live at start, so the setup panel can
show it.
"""

from __future__ import annotations

import logging
from typing import Any

from .const import GLOBAL
from .errors import ConfigError
from .executor import Executor, owner_for
from .listener import Listener
from .persistence import Persistence
from .problems import make_problem
from .qlick_remote import QlickRemote

_LOGGER = logging.getLogger(__name__)


class Configurator:
    def __init__(
        self, listener: Listener, executor: Executor, persistence: Persistence
    ) -> None:
        self._listener = listener
        self._executor = executor
        self._persistence = persistence
        self._problems: dict[str, dict[str, dict[str, str]]] = {}

    # -- starting and stopping a remote ------------------------------------------

    async def activate(self, remote: QlickRemote) -> None:
        """Make a remote's saved configuration live."""
        problems: dict[str, dict[str, str]] = {}
        for button in remote.mappings():
            if not remote.has_button(button):
                where = f"mappings.{GLOBAL}.{button}"
                message = "That button is not on this remote."
                _LOGGER.warning("Skipping %s: %s", where, message)
                problems[where] = {"category": "not_on_remote", "message": message}
        for button, lists in remote.action_lists().items():
            if not remote.has_button(button):
                continue
            for scope, actions in lists.items():
                try:
                    await self._executor.validate(owner_for(remote.id, scope, button), actions)
                except ConfigError as err:
                    where = f"mappings.{scope}.{button}"
                    _LOGGER.warning("Skipping %s: %s", where, err.message)
                    problems[where] = {"category": "bad", "message": err.message}
        problems.update(await self._listener.register(remote))
        self._problems[remote.id] = problems

    async def deactivate(self, remote_id: str) -> None:
        """Release everything a remote made live."""
        self._listener.unregister(remote_id)
        await self._executor.discard_remote(remote_id)
        self._problems.pop(remote_id, None)

    def problems(self, remote_id: str) -> list[dict[str, Any]]:
        """What could not be made live for a remote, as problems (see problems.py)."""
        return [
            make_problem(where, found["category"], found["message"])
            for where, found in self._problems.get(remote_id, {}).items()
        ]

    # -- changing a remote ----------------------------------------------------------

    async def set_binding(
        self, remote: QlickRemote, button: str, triggers: list[dict[str, Any]]
    ) -> None:
        triggers = remote.check_binding(button, triggers)
        await self._listener.bind(remote, button, triggers)
        try:
            remote.set_binding(button, triggers)
        except ConfigError:  # the button was deleted while Home Assistant was checking
            await self._listener.bind(remote, button, [])
            raise
        self._persistence.save(remote.id, remote.to_saved())
        self._clear(remote.id, f"bindings.{button}")

    async def set_actions(
        self,
        remote: QlickRemote,
        button: str,
        actions: list[dict[str, Any]],
        scope: str = GLOBAL,
    ) -> None:
        """Set what a button runs in one scope. An empty list clears it."""
        remote.check_actions(button, actions, scope)
        owner = owner_for(remote.id, scope, button)
        if actions:
            await self._executor.validate(owner, actions)
        try:
            remote.set_actions(button, actions, scope)
        except ConfigError:  # the button or activity changed in the meantime
            await self._executor.discard(owner)
            raise
        self._persistence.save(remote.id, remote.to_saved())
        self._clear(remote.id, f"mappings.{scope}.{button}")
        if not actions:
            await self._executor.discard(owner)

    async def set_switch(self, remote: QlickRemote, button: str, target: str | None) -> None:
        """Make a button switch to an activity, or to Off (None). Its actions go."""
        remote.check_switch(button, target)
        replaced = remote.action_lists().get(button, {})
        remote.set_switch(button, target)
        self._persistence.save(remote.id, remote.to_saved())
        for scope in replaced:
            self._clear(remote.id, f"mappings.{scope}.{button}")
            await self._executor.discard(owner_for(remote.id, scope, button))

    async def clear_switch(self, remote: QlickRemote, button: str) -> None:
        """Stop a button from switching."""
        remote.clear_switch(button)
        self._persistence.save(remote.id, remote.to_saved())

    async def add_button(self, remote: QlickRemote, label: str) -> None:
        remote.add_button(label)
        self._persistence.save(remote.id, remote.to_saved())

    async def rename_button(self, remote: QlickRemote, button: str, label: str) -> None:
        remote.rename_button(button, label)
        self._persistence.save(remote.id, remote.to_saved())

    async def delete_button(self, remote: QlickRemote, button: str) -> None:
        """Delete one of the remote's own buttons, its triggers and its mapping."""
        scopes = remote.action_lists().get(button, {})
        remote.delete_button(button)
        self._persistence.save(remote.id, remote.to_saved())
        self._clear(remote.id, f"bindings.{button}")
        await self._listener.bind(remote, button, [])
        for scope in scopes:
            self._clear(remote.id, f"mappings.{scope}.{button}")
            await self._executor.discard(owner_for(remote.id, scope, button))

    async def add_activity(self, remote: QlickRemote, name: str) -> None:
        remote.add_activity(name)
        self._persistence.save(remote.id, remote.to_saved())

    async def rename_activity(self, remote: QlickRemote, activity_id: str, name: str) -> None:
        remote.rename_activity(activity_id, name)
        self._persistence.save(remote.id, remote.to_saved())

    async def set_activity_devices(
        self, remote: QlickRemote, activity_id: str, devices: list[str]
    ) -> None:
        """Set the devices an activity needs. Turns nothing on or off by itself."""
        remote.set_activity_devices(activity_id, devices)
        self._persistence.save(remote.id, remote.to_saved())

    async def delete_activity(self, remote: QlickRemote, activity_id: str) -> None:
        """Delete an activity, its action lists and the switches to it.

        Home Assistant has nothing to refuse here, so the commit comes first. The
        scripts go last: once the action lists are gone, no press can build them again.
        """
        remote.delete_activity(activity_id)
        self._persistence.save(remote.id, remote.to_saved())
        problems = self._problems.get(remote.id, {})
        for where in [w for w in problems if w.startswith(f"mappings.{activity_id}.")]:
            del problems[where]
        await self._executor.discard_scope(remote.id, activity_id)

    def _clear(self, remote_id: str, where: str) -> None:
        self._problems.get(remote_id, {}).pop(where, None)
