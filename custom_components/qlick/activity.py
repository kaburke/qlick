"""Activity: a named mode of one remote, such as "Watch TV".

A data structure. It describes what the activity needs and knows nothing about
the remote's buttons: what a button does in an activity is a mapping, and mappings
belong to the QlickRemote. Plain Python: nothing here imports Home Assistant.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .const import GLOBAL


@dataclass(frozen=True)
class Activity:
    """The id is fixed when the activity is created. The name can change."""

    id: str
    name: str

    def to_dict(self) -> dict[str, Any]:
        """The shape that is saved, and that the setup panel receives."""
        return {"id": self.id, "name": self.name}


def clean_name(name: Any) -> str:
    """A name without stray spaces, or "" if it is not usable text."""
    return " ".join(name.split()) if isinstance(name, str) else ""


def new_id(name: str, taken: Iterable[str]) -> str:
    """A readable id made from the name, such as "watch_tv", that is not in `taken`.

    It is also used as a mapping scope, so it never equals the global scope, and
    has only letters, digits and underscores.
    """
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_") or "activity"
    used = {GLOBAL, *(t.casefold() for t in taken)}
    candidate, n = base, 2
    while candidate in used:
        candidate, n = f"{base}_{n}", n + 1
    return candidate


def parse_activities(data: Any) -> list[Activity]:
    """Read saved activities, leaving out any that cannot be used."""
    found: dict[str, Activity] = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        activity_id, name = item.get("id"), clean_name(item.get("name"))
        if (
            isinstance(activity_id, str)
            and re.fullmatch(r"[a-z0-9_]+", activity_id)
            and activity_id != GLOBAL
            and name
        ):
            found.setdefault(activity_id, Activity(activity_id, name))
    return list(found.values())
