"""Activity: a named mode of one remote, such as "Watch TV".

A data structure. It describes what the activity needs: the devices that have to be on,
and what to run when it starts and when it ends. It knows nothing about the remote's
buttons: what a button does in an activity is a mapping, and mappings belong to the
QlickRemote.

A device is a Home Assistant entity that can be turned on and off, kept by its entity id.
Each one says when it is ready after Qlick has turned it on, because some equipment
ignores commands while it starts. That only counts when Qlick has just turned it on, which
a delay in the startup actions could not know. It is set for each activity, because whether
to wait depends on what the activity does next. One setting for all of them would let a
change in one activity silently change the others.

Saved form:

    {
      "id": "watch_tv", "name": "Watch TV", "icon": "mdi:television",      or null
      "devices": [{"entity_id": "media_player.tv", "ready": 40000}, ...],
      "startup": [<action>, ...], "shutdown": [<action>, ...]
    }
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from .mapping import ActionList, is_step_list
from .names import clean_name, is_id

# When a device is ready: at once, or a number of milliseconds after it is turned on.
AT_ONCE = "at_once"
MAX_READY_DELAY = 300_000

# The two action lists of an activity.
STARTUP = "startup"
SHUTDOWN = "shutdown"
PHASES = (STARTUP, SHUTDOWN)

_ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_ICON = re.compile(r"[^\s:]+:[^\s:]+")


def is_entity_id(value: Any) -> bool:
    return isinstance(value, str) and _ENTITY_ID.fullmatch(value) is not None


def is_icon(value: Any) -> bool:
    """Whether a value has the form of a Home Assistant icon name, such as "mdi:movie"."""
    return isinstance(value, str) and _ICON.fullmatch(value) is not None


def is_ready_rule(value: Any) -> bool:
    if isinstance(value, int) and not isinstance(value, bool):
        return 1 <= value <= MAX_READY_DELAY
    return value == AT_ONCE


@dataclass(frozen=True)
class Device:
    entity_id: str
    ready: str | int = AT_ONCE

    @property
    def start_time(self) -> float:
        """How many seconds after it is turned on the device is ready."""
        return 0 if self.ready == AT_ONCE else int(self.ready) / 1000

    def to_dict(self) -> dict[str, Any]:
        return {"entity_id": self.entity_id, "ready": self.ready}


@dataclass(frozen=True)
class Activity:
    """The id is fixed when the activity is created. The name can change."""

    id: str
    name: str
    devices: tuple[Device, ...] = ()
    startup: ActionList = field(default_factory=list)
    shutdown: ActionList = field(default_factory=list)
    icon: str | None = None

    @property
    def device_ids(self) -> tuple[str, ...]:
        return tuple(device.entity_id for device in self.devices)

    def action_lists(self) -> dict[str, ActionList]:
        """A copy of its action lists that are not empty, by phase."""
        lists = {STARTUP: self.startup, SHUTDOWN: self.shutdown}
        return {phase: copy.deepcopy(actions) for phase, actions in lists.items() if actions}

    def to_dict(self) -> dict[str, Any]:
        """The shape that is saved, and that the setup panel receives."""
        return {
            "id": self.id,
            "name": self.name,
            "icon": self.icon,
            "devices": [device.to_dict() for device in self.devices],
            STARTUP: copy.deepcopy(self.startup),
            SHUTDOWN: copy.deepcopy(self.shutdown),
        }


def _parse_devices(data: Any) -> tuple[Device, ...]:
    """Read saved devices, leaving out any that cannot be used."""
    found: dict[str, Device] = {}
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and is_entity_id(item.get("entity_id")):
            ready = item.get("ready")
            device = Device(item["entity_id"], ready if is_ready_rule(ready) else AT_ONCE)
            found.setdefault(device.entity_id, device)
    return tuple(found.values())


def _parse_actions(data: Any) -> ActionList:
    return copy.deepcopy(data) if is_step_list(data) else []


def parse_activities(data: Any) -> list[Activity]:
    """Read saved activities, leaving out any that cannot be used."""
    found: dict[str, Activity] = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        activity_id, name = item.get("id"), clean_name(item.get("name"))
        icon = item.get("icon")
        if is_id(activity_id) and name:
            activity = Activity(
                activity_id,
                name,
                _parse_devices(item.get("devices")),
                _parse_actions(item.get(STARTUP)),
                _parse_actions(item.get(SHUTDOWN)),
                icon if is_icon(icon) else None,
            )
            found.setdefault(activity_id, activity)
    return list(found.values())
