"""What the setup panel reports as wrong with a button, in broad categories.

A problem says which button, whether it is the trigger or the action, and a category.
The details are in the editor, so the wording here stays short. Plain Python.

Categories:
    missing_entity, missing_device, missing_area, missing_floor, missing_label
        something the trigger or action refers to is not there (a warning: Home
        Assistant accepted the configuration, but it will not do what was meant)
    missing_activity
        the button switches to an activity that was deleted
    bad
        Home Assistant refuses the saved trigger or action, so it is not active
    not_on_remote
        the button is not on this remote's definition file, so it is not active
"""

from __future__ import annotations

from typing import Any

MISSING = {
    "entity": "missing_entity",
    "device": "missing_device",
    "area": "missing_area",
    "floor": "missing_floor",
    "label": "missing_label",
}
MISSING_ORDER = list(MISSING.values())

_TEXT = {
    "missing_entity": "missing entity in {kind}",
    "missing_device": "missing device in {kind}",
    "missing_area": "missing area in {kind}",
    "missing_floor": "missing floor in {kind}",
    "missing_label": "missing label in {kind}",
    "missing_activity": "switches to an activity that was deleted",
    "bad": "bad {kind}",
    "not_on_remote": "not on this remote",
}


def split_where(where: str) -> tuple[str, str]:
    """("trigger" | "action", button id) from "bindings.<button>" or "mappings.<scope>.<button>"."""
    if where.startswith("bindings."):
        return "trigger", where.split(".", 1)[1]
    return "action", where.rsplit(".", 1)[-1]


def scope_of(where: str) -> str | None:
    """The scope of a mapping's problem; None for a trigger, which has no scope."""
    return None if where.startswith("bindings.") else where.split(".", 2)[1]


def make_problem(where: str, category: str, message: str = "") -> dict[str, Any]:
    kind, button = split_where(where)
    return {
        "where": where,
        "button": button,
        "kind": kind,
        "scope": scope_of(where),
        "category": category,
        "text": _TEXT[category].format(kind=kind),
        "message": message,
    }
