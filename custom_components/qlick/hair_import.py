"""Importing triggers from a HAIR remote: the matching rules.

HAIR is an optional integration that turns a physical remote's IR presses into
Home Assistant `event` entities. For each trigger you create in HAIR it makes an
entity named "<trigger name> - Signal" on the HAIR remote's device. Qlick reads
those entities (through Home Assistant's registries, never HAIR's own code) and
offers to bind each one to a button. This file holds only the pure rules; the
registry reading is in `ha/hair.py`, and `hair_importer.py` applies the matches.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .definition import Button
from .names import button_keys, normalise

SUFFIX = " - Signal"

def trigger_name(entity_name: str, device_name: str = "") -> str | None:
    """The HAIR trigger name in an entity's name, or None if it is not a signal entity.

    "Play - Signal" and "Onkyo Ctrl Remote Play - Signal" both give "Play".
    """
    name = (entity_name or "").strip()
    if not name.endswith(SUFFIX):
        return None
    name = name[: -len(SUFFIX)].strip()
    if device_name and name.startswith(device_name + " "):
        name = name[len(device_name) :].strip()
    return name or None


def propose(
    buttons: Iterable[Button], triggers: list[dict[str, str]]
) -> dict[str, str]:
    """Match buttons to HAIR triggers by name. {button id: entity id}.

    `triggers` is [{"name", "entity_id"}]. A button matches a trigger whose
    normalised name equals the button's label or id. Each trigger is used once,
    and a name that fits two buttons is left unmatched rather than guessed.
    """
    buttons = tuple(buttons)
    by_name: dict[str, list[dict[str, str]]] = {}
    for trigger in triggers:
        by_name.setdefault(normalise(trigger["name"]), []).append(trigger)
    claimed: dict[str, list[str]] = {}
    for button in buttons:
        for key in button_keys(button):
            for trigger in by_name.get(key, []):
                claimed.setdefault(trigger["entity_id"], [])
                if button.id not in claimed[trigger["entity_id"]]:
                    claimed[trigger["entity_id"]].append(button.id)
    matches: dict[str, str] = {}
    for entity_id, fits in claimed.items():
        if len(fits) == 1:
            matches[fits[0]] = entity_id
    # a button that fits two triggers is not guessed either
    per_button: dict[str, set[str]] = {}
    for button in buttons:
        for key in button_keys(button):
            for trigger in by_name.get(key, []):
                per_button.setdefault(button.id, set()).add(trigger["entity_id"])
    return {b: e for b, e in matches.items() if len(per_button.get(b, ())) == 1}


def trigger_config(entity_id: str) -> dict[str, Any]:
    """The Home Assistant trigger that fires when that HAIR entity receives a press."""
    return {"trigger": "state", "entity_id": entity_id}
