"""What the setup panel reports as wrong, in broad categories.

A problem says what it is about and a category. It is about a button's trigger or action,
or about an activity's startup or shutdown actions, and then it has no button or gesture.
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

from .const import HOLD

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


def make_problem(where: str, category: str, message: str = "") -> dict[str, Any]:
    """`where` is "bindings.<button>.<gesture>" for a trigger, "mappings.<scope>.<button>.<gesture>"
    for an action, or "activities.<activity>.<phase>" for a startup or shutdown. No id has a dot."""
    section, *rest = where.split(".")
    scope = button = gesture = None
    if section == "activities":
        scope, kind = rest
        name = "action"
    else:
        *scopes, button, gesture = rest
        scope = scopes[0] if scopes else None  # a trigger has none
        kind = "trigger" if section == "bindings" else "action"
        name = f"Hold {kind}" if gesture == HOLD else kind
    return {
        "where": where,
        "button": button,
        "gesture": gesture,
        "kind": kind,
        "scope": scope,
        "category": category,
        "text": _TEXT[category].format(kind=name),
        "message": message,
    }
