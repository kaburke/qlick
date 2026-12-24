"""Activity: a named mode of one remote, such as "Watch TV".

A data structure. It describes what the activity needs and knows nothing about
the remote's buttons: what a button does in an activity is a mapping, and mappings
belong to the QlickRemote. Plain Python: nothing here imports Home Assistant.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .names import clean_name, is_id


@dataclass(frozen=True)
class Activity:
    """The id is fixed when the activity is created. The name can change."""

    id: str
    name: str

    def to_dict(self) -> dict[str, Any]:
        """The shape that is saved, and that the setup panel receives."""
        return {"id": self.id, "name": self.name}


def parse_activities(data: Any) -> list[Activity]:
    """Read saved activities, leaving out any that cannot be used."""
    found: dict[str, Activity] = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        activity_id, name = item.get("id"), clean_name(item.get("name"))
        if is_id(activity_id) and name:
            found.setdefault(activity_id, Activity(activity_id, name))
    return list(found.values())
