"""Activity: a named mode of one remote, such as "Watch TV".

A data structure. It describes what the activity needs, such as the devices that have
to be on, and knows nothing about the remote's buttons: what a button does in an
activity is a mapping, and mappings belong to the QlickRemote.

A device is a Home Assistant entity that can be turned on and off, kept by its entity
id. Plain Python: nothing here imports Home Assistant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .names import clean_name, is_id

_ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")


def is_device(value: Any) -> bool:
    """Whether a value has the form of an entity id."""
    return isinstance(value, str) and _ENTITY_ID.fullmatch(value) is not None


@dataclass(frozen=True)
class Activity:
    """The id is fixed when the activity is created. The name can change."""

    id: str
    name: str
    devices: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """The shape that is saved, and that the setup panel receives."""
        return {
            "id": self.id,
            "name": self.name,
            "devices": [{"entity_id": device} for device in self.devices],
        }


def _parse_devices(data: Any) -> tuple[str, ...]:
    """Read saved devices, leaving out any that cannot be used."""
    items = data if isinstance(data, list) else []
    ids = [item.get("entity_id") for item in items if isinstance(item, dict)]
    return tuple(dict.fromkeys(i for i in ids if is_device(i)))


def parse_activities(data: Any) -> list[Activity]:
    """Read saved activities, leaving out any that cannot be used."""
    found: dict[str, Activity] = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        activity_id, name = item.get("id"), clean_name(item.get("name"))
        if is_id(activity_id) and name:
            devices = _parse_devices(item.get("devices"))
            found.setdefault(activity_id, Activity(activity_id, name, devices))
    return list(found.values())
