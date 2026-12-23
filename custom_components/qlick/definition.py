"""RemoteDefinition: the static description of a remote model.

A data structure, not an object: it holds values and has no behavior that changes
it. One definition serves any number of remotes. Plain Python: nothing here
imports Home Assistant.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Group:
    id: str
    label: str


@dataclass(frozen=True)
class Button:
    id: str
    label: str
    group: str


@dataclass(frozen=True)
class RemoteDefinition:
    id: str
    name: str
    groups: tuple[Group, ...]
    buttons: tuple[Button, ...]

    @property
    def button_ids(self) -> frozenset[str]:
        return frozenset(b.id for b in self.buttons)

    def to_payload(self) -> dict[str, Any]:
        """The shape the setup panel receives."""
        return {
            "id": self.id,
            "name": self.name,
            "groups": [{"id": g.id, "label": g.label} for g in self.groups],
            "buttons": [
                {"id": b.id, "label": b.label, "group": b.group} for b in self.buttons
            ],
        }


def parse_definition(data: dict[str, Any], source: str = "definition") -> RemoteDefinition:
    """Build a RemoteDefinition from loaded JSON, checking it as it goes."""
    for key in ("id", "name", "groups", "buttons"):
        if key not in data:
            raise ValueError(f"{source} has no {key!r}")
    groups: list[Group] = []
    group_ids: set[str] = set()
    for item in data["groups"]:
        if "id" not in item or "label" not in item:
            raise ValueError(f"A group in {source} needs an id and a label")
        if item["id"] in group_ids:
            raise ValueError(f"Group id {item['id']} appears twice in {source}")
        group_ids.add(item["id"])
        groups.append(Group(str(item["id"]), str(item["label"])))
    buttons: list[Button] = []
    seen: set[str] = set()
    for item in data["buttons"]:
        if "id" not in item or "label" not in item:
            raise ValueError(f"A button in {source} needs an id and a label")
        if item["id"] in seen:
            raise ValueError(f"Button id {item['id']} appears twice in {source}")
        group = str(item.get("group", ""))
        if group not in group_ids:
            raise ValueError(
                f"Button {item['id']} in {source} is in an unknown group {group!r}"
            )
        seen.add(item["id"])
        buttons.append(Button(str(item["id"]), str(item["label"]), group))
    return RemoteDefinition(
        str(data["id"]), str(data["name"]), tuple(groups), tuple(buttons)
    )


def load_definition(path: Path) -> RemoteDefinition:
    """Read and check one definition file."""
    path = Path(path)
    return parse_definition(json.loads(path.read_text(encoding="utf-8")), str(path))


def load_definitions(directory: Path) -> dict[str, RemoteDefinition]:
    """Read every definition file in a folder, keyed by definition id."""
    found: dict[str, RemoteDefinition] = {}
    for path in sorted(Path(directory).glob("*.json")):
        definition = load_definition(path)
        if definition.id in found:
            raise ValueError(f"Two definitions share the id {definition.id}")
        found[definition.id] = definition
    return found
