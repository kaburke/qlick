"""What the setup panel reports as wrong, in broad categories.

A problem says what it is about and a category. It is about a button's trigger or action,
or about an activity's startup or shutdown actions, and then it has no button.
The details are in the editor, so the wording here stays short. Plain Python.

Categories:
    missing_entity, missing_device, missing_area, missing_floor, missing_label
        something the trigger or action refers to is not there (a warning: Home
        Assistant accepted the configuration, but it will not do what was meant)
    bad
        Home Assistant refuses the saved trigger or action, so it is not active
    not_on_remote
        the button is not on this remote's definition file, so it is not active
    repeats
        a trigger repeats while the button is held, but the button is a switch button,
        so holding it can start its activity again and again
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
    "bad": "bad {kind}",
    "not_on_remote": "not on this remote",
    "repeats": "repeats while held, but it is an Activity button",
}


def split_where(where: str) -> tuple[str, str | None]:
    """What a problem is about and the button, if it is about one.

    "bindings.<button>" is a trigger, "mappings.<scope>.<button>" an action, and
    "activities.<activity>.<phase>" a startup or shutdown.
    """
    if where.startswith("activities."):
        return where.rsplit(".", 1)[-1], None
    if where.startswith("bindings."):
        return "trigger", where.split(".", 1)[1]
    return "action", where.rsplit(".", 1)[-1]


def scope_of(where: str) -> str | None:
    """The scope or activity of a problem; None for a trigger, which has neither."""
    return None if where.startswith("bindings.") else where.split(".", 2)[1]


def make_problem(where: str, category: str, message: str = "") -> dict[str, Any]:
    kind, button = split_where(where)
    return {
        "where": where,
        "button": button,
        "kind": kind,
        "scope": scope_of(where),
        "category": category,
        "text": _TEXT[category].format(kind=kind if button is not None else "action"),
        "message": message,
    }
