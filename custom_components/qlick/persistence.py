"""Persistence: saves and loads what is kept for each remote.

One file (Home Assistant's `Store`, kept in `.storage/`) holds a section per
remote, keyed by the remote's id (its config entry id). Home Assistant never
touches this file, so removing a remote must delete its section here.

The store is passed in, so this class needs no Home Assistant code to be tested.
Anything with `async_load`, `async_delay_save` and `async_save` works.

    {"version": 8, "remotes": {"<remote id>": <that QlickRemote's saved form>}}
"""

from __future__ import annotations

import copy
import logging
from typing import Any, Protocol

from .const import GLOBAL, PRESS, SAVE_DELAY, STORAGE_VERSION
from .errors import ConfigError

_LOGGER = logging.getLogger(__name__)


class StoreLike(Protocol):
    async def async_load(self) -> Any: ...
    def async_delay_save(self, data_func: Any, delay: float = 0) -> None: ...
    async def async_save(self, data: Any) -> None: ...


def migrate(old_version: int, data: dict[str, Any]) -> dict[str, Any]:
    """Bring stored data from an older version up to the current one.

    Each change to the stored shape adds a step here and a test that loads a sample.
    What still has an equivalent is kept, and the rest is dropped.

    Version 1: bindings, and mappings with only the global scope.
    Version 2: each remote also has a list of activities.
    Version 3: mappings are kept by button, and a switch has no scope.
    Version 4: each activity also has a list of devices.
    Version 5: each device also says when it is ready, and each activity has startup and
    shutdown actions.
    Version 6: each activity also has an icon, or null.
    Version 7: Off and Help also have an icon, or null.
    Version 8: triggers and actions are kept by gesture. All there were become those of a press.
    """
    if old_version > STORAGE_VERSION:
        raise ConfigError(
            f"The saved Qlick data is version {old_version}, but this Qlick only "
            f"understands up to version {STORAGE_VERSION}. Update Qlick."
        )
    remotes = data.get("remotes")
    for remote in remotes.values() if isinstance(remotes, dict) else ():
        if not isinstance(remote, dict):
            continue
        if old_version < 2:
            remote.setdefault("activities", [])
        if old_version < 3:
            remote["mappings"] = _mappings_by_button(remote)
        if old_version < 6:
            activities = remote.get("activities")
            for activity in activities if isinstance(activities, list) else ():
                if isinstance(activity, dict):
                    _complete_activity(activity)
        if old_version < 7:
            # What the panel showed for them until now.
            remote.setdefault("icons", {"off": "mdi:power", "help": "mdi:help-circle"})
        if old_version < 8:
            bindings, mappings = remote.get("bindings"), remote.get("mappings")
            if isinstance(bindings, dict):
                remote["bindings"] = {button: {PRESS: found} for button, found in bindings.items()}
            for mapping in mappings.values() if isinstance(mappings, dict) else ():
                if isinstance(mapping, dict) and "actions" in mapping:
                    mapping["actions"] = {PRESS: mapping["actions"]}
            remote["version"] = STORAGE_VERSION
    data["version"] = STORAGE_VERSION
    return data


def _complete_activity(activity: dict[str, Any]) -> None:
    """Add what versions 4 to 6 brought to an activity."""
    activity.setdefault("icon", None)
    for key in ("devices", "startup", "shutdown"):
        activity.setdefault(key, [])
    devices = activity["devices"]
    for device in devices if isinstance(devices, list) else ():
        if isinstance(device, dict):
            device.setdefault("ready", "at_once")


def _mappings_by_button(remote: dict[str, Any]) -> dict[str, Any]:
    """Version 2 kept {scope: {button: <action list> or {"switch": <target>}}}."""
    activities = remote.get("activities")
    activities = activities if isinstance(activities, list) else []
    targets = [None, *(a.get("id") for a in activities if isinstance(a, dict))]
    old = remote.get("mappings")
    by_button: dict[str, dict[str, Any]] = {}
    for scope, buttons in old.items() if isinstance(old, dict) else ():
        for button, mapping in buttons.items() if isinstance(buttons, dict) else ():
            if isinstance(mapping, dict) and mapping.get("switch") not in targets:
                _LOGGER.warning("Dropped the switch on %s: its activity is gone", button)
                continue
            by_button.setdefault(button, {})[scope] = mapping
    new: dict[str, Any] = {}
    for button, scopes in by_button.items():
        if all(isinstance(m, list) for m in scopes.values()):
            new[button] = {"actions": scopes}
        elif set(scopes) == {GLOBAL}:
            new[button] = scopes[GLOBAL]
        else:
            _LOGGER.warning(
                "Dropped what %s does: a switch can no longer differ by activity or be "
                "combined with actions. Set it again in the Qlick panel",
                button,
            )
    return new


class Persistence:
    def __init__(self, store: StoreLike) -> None:
        self._store = store
        self._remotes: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        remotes = stored.get("remotes") if isinstance(stored, dict) else None
        if not isinstance(remotes, dict):
            remotes = {}
        self._remotes = {
            str(k): v for k, v in (remotes or {}).items() if isinstance(v, dict)
        }

    def remote_ids(self) -> list[str]:
        return list(self._remotes)

    def get(self, remote_id: str) -> dict[str, Any] | None:
        """A copy of one remote's saved configuration, or None."""
        found = self._remotes.get(remote_id)
        return copy.deepcopy(found) if found is not None else None

    def save(self, remote_id: str, saved: dict[str, Any]) -> None:
        """Keep one remote's saved form and schedule a write."""
        self._remotes[remote_id] = copy.deepcopy(saved)
        self._store.async_delay_save(self._snapshot, SAVE_DELAY)

    async def async_delete(self, remote_id: str) -> None:
        """Forget one remote's configuration and write straight away."""
        if self._remotes.pop(remote_id, None) is not None:
            await self._store.async_save(self._snapshot())

    async def async_flush(self) -> None:
        await self._store.async_save(self._snapshot())

    def _snapshot(self) -> dict[str, Any]:
        return {"version": STORAGE_VERSION, "remotes": copy.deepcopy(self._remotes)}
