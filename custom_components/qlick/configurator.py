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

from .activity import Activity
from .const import GLOBAL, PRESS
from .errors import ConfigError
from .executor import Executor, owner_for, phase_owner_for
from .listener import Listener
from .mapping import ActionLists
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
                where = f"mappings.{GLOBAL}.{button}.{PRESS}"
                message = "That button is not on this remote."
                _LOGGER.warning("Skipping %s: %s", where, message)
                problems[where] = {"category": "not_on_remote", "message": message}
        for button, by_gesture in remote.action_lists().items():
            if not remote.has_button(button):
                continue
            for gesture, lists in by_gesture.items():
                for scope, actions in lists.items():
                    owner = owner_for(remote.id, scope, button, gesture)
                    where = f"mappings.{scope}.{button}.{gesture}"
                    await self._build(owner, actions, where, problems)
        for activity in remote.activities():
            await self._build_phases(remote, activity, problems)
        problems.update(await self._listener.register(remote))
        self._problems[remote.id] = problems

    async def _build_phases(
        self, remote: QlickRemote, activity: Activity, problems: dict[str, dict[str, str]]
    ) -> None:
        for phase, actions in activity.action_lists().items():
            owner = phase_owner_for(remote.id, activity.id, phase)
            await self._build(owner, actions, f"activities.{activity.id}.{phase}", problems)

    async def _build(
        self,
        owner: str,
        actions: list[dict[str, Any]],
        where: str,
        problems: dict[str, dict[str, str]],
    ) -> None:
        """Build one saved action list, or note why Home Assistant refuses it."""
        try:
            await self._executor.validate(owner, actions)
        except ConfigError as err:
            _LOGGER.warning("Skipping %s: %s", where, err.message)
            problems[where] = {"category": "bad", "message": err.message}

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
        self, remote: QlickRemote, button: str, triggers: dict[str, list[dict[str, Any]]]
    ) -> None:
        """Set the triggers of a button for the given gestures, all of them or none. An empty
        list removes them."""
        triggers = remote.check_binding(button, triggers)
        await self._listener.bind(remote, button, triggers)
        try:
            remote.set_binding(button, triggers)
        except ConfigError:  # the button was deleted while Home Assistant was checking
            await self._listener.bind(remote, button, dict.fromkeys(triggers, []))
            raise
        self._persistence.save(remote.id, remote.to_saved())
        for gesture in triggers:
            self._clear(remote.id, f"bindings.{button}.{gesture}")

    async def set_actions(
        self,
        remote: QlickRemote,
        button: str,
        actions: dict[str, list[dict[str, Any]]],
        scope: str = GLOBAL,
    ) -> None:
        """Set what a button runs in one scope for the given gestures, all of them or none. An
        empty list clears one."""
        remote.check_actions(button, actions, scope)
        owners = {gesture: owner_for(remote.id, scope, button, gesture) for gesture in actions}
        await self._executor.validate_all(
            {gesture: (owners[gesture], wanted) for gesture, wanted in actions.items() if wanted}
        )
        try:
            remote.set_actions(button, actions, scope)
        except ConfigError:  # the button or activity changed in the meantime
            for owner in owners.values():
                await self._executor.discard(owner)
            raise
        self._persistence.save(remote.id, remote.to_saved())
        for gesture, wanted in actions.items():
            self._clear(remote.id, f"mappings.{scope}.{button}.{gesture}")
            if not wanted:
                await self._executor.discard(owners[gesture])

    async def set_switch(self, remote: QlickRemote, button: str, target: str | None) -> None:
        """Make a button switch to an activity, or to Off (None). Its actions go."""
        remote.check_switch(button, target)
        replaced = remote.action_lists().get(button, {})
        remote.set_switch(button, target)
        self._persistence.save(remote.id, remote.to_saved())
        await self._discard_actions(remote, button, replaced)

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

    async def move_button(self, remote: QlickRemote, button: str, position: int) -> None:
        remote.move_button(button, position)
        self._persistence.save(remote.id, remote.to_saved())

    async def delete_button(self, remote: QlickRemote, button: str) -> None:
        """Delete one of the remote's own buttons, its triggers and its mapping."""
        deleted = remote.action_lists().get(button, {})
        gestures = remote.bindings().get(button, {})
        remote.delete_button(button)
        self._persistence.save(remote.id, remote.to_saved())
        for gesture in gestures:
            self._clear(remote.id, f"bindings.{button}.{gesture}")
        await self._listener.bind(remote, button, dict.fromkeys(gestures, []))
        await self._discard_actions(remote, button, deleted)

    async def _discard_actions(self, remote: QlickRemote, button: str, gone: ActionLists) -> None:
        """Let go of what was live for action lists that a button no longer has."""
        for gesture, lists in gone.items():
            for scope in lists:
                self._clear(remote.id, f"mappings.{scope}.{button}.{gesture}")
                await self._executor.discard(owner_for(remote.id, scope, button, gesture))

    async def add_activity(self, remote: QlickRemote, name: str) -> None:
        remote.add_activity(name)
        self._persistence.save(remote.id, remote.to_saved())

    async def copy_activity(self, remote: QlickRemote, activity_id: str, name: str) -> None:
        """Add a copy of an activity. What Home Assistant refuses in it was already a
        problem in the original, so it is reported for the copy too, and refuses nothing."""
        new = remote.check_copy_activity(activity_id, name)
        problems: dict[str, dict[str, str]] = {}
        for button, by_gesture in remote.action_lists().items():
            for gesture, lists in by_gesture.items():
                if activity_id in lists and remote.has_button(button):
                    owner = owner_for(remote.id, new.id, button, gesture)
                    where = f"mappings.{new.id}.{button}.{gesture}"
                    await self._build(owner, lists[activity_id], where, problems)
        await self._build_phases(remote, new, problems)
        try:
            remote.copy_activity(activity_id, name)
        except ConfigError:  # the activities changed in the meantime
            await self._executor.discard_scope(remote.id, new.id)
            raise
        self._persistence.save(remote.id, remote.to_saved())
        self._problems.setdefault(remote.id, {}).update(problems)

    async def rename_activity(self, remote: QlickRemote, activity_id: str, name: str) -> None:
        remote.rename_activity(activity_id, name)
        self._persistence.save(remote.id, remote.to_saved())

    async def move_activity(self, remote: QlickRemote, activity_id: str, position: int) -> None:
        remote.move_activity(activity_id, position)
        self._persistence.save(remote.id, remote.to_saved())

    async def set_icon(self, remote: QlickRemote, target: str | None, icon: str | None) -> None:
        """Set the icon of an activity, of Off (None) or of Help."""
        remote.set_icon(target, icon)
        self._persistence.save(remote.id, remote.to_saved())

    async def set_activity_devices(
        self, remote: QlickRemote, activity_id: str, devices: list[dict[str, Any]]
    ) -> None:
        """Set the devices an activity needs. Turns nothing on or off by itself."""
        remote.set_activity_devices(activity_id, devices)
        self._persistence.save(remote.id, remote.to_saved())

    async def set_activity_actions(
        self, remote: QlickRemote, activity_id: str, phase: str, actions: list[dict[str, Any]]
    ) -> None:
        """Set what runs when an activity starts or ends. An empty list clears it."""
        remote.check_activity_actions(activity_id, phase, actions)
        owner = phase_owner_for(remote.id, activity_id, phase)
        if actions:
            await self._executor.validate(owner, actions)
        try:
            remote.set_activity_actions(activity_id, phase, actions)
        except ConfigError:  # the activity was deleted while Home Assistant was checking
            await self._executor.discard(owner)
            raise
        self._persistence.save(remote.id, remote.to_saved())
        self._clear(remote.id, f"activities.{activity_id}.{phase}")
        if not actions:
            await self._executor.discard(owner)

    async def delete_activity(self, remote: QlickRemote, activity_id: str) -> None:
        """Delete an activity, its action lists and the switches to it.

        Home Assistant has nothing to refuse here, so the commit comes first. The
        scripts go last: once the action lists are gone, no press can build them again.
        """
        remote.delete_activity(activity_id)
        self._persistence.save(remote.id, remote.to_saved())
        problems = self._problems.get(remote.id, {})
        gone = (f"mappings.{activity_id}.", f"activities.{activity_id}.")
        for where in [w for w in problems if w.startswith(gone)]:
            del problems[where]
        await self._executor.discard_scope(remote.id, activity_id)

    def _clear(self, remote_id: str, where: str) -> None:
        self._problems.get(remote_id, {}).pop(where, None)
