"""Importing triggers: what a trigger source offers, and the matching rules. Plain Python."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .definition import Button
from .names import button_keys, normalise

# A complete set of triggers for one button: {gesture: [<trigger>, ...]}.
TriggerSet = dict[str, list[dict[str, Any]]]


class Choice(StrEnum):
    """What a button responds to. The setup panel uses these values too."""

    PRESS = "press"  # only to a press
    REPEAT = "repeat"  # to a press, and again and again while it is held
    HOLD = "hold"  # to a press, and to a hold on its own


@dataclass(frozen=True)
class SourceButton:
    """A button of a trigger source, with a set of triggers for each choice it supports.

    One of the sets is used, never two together.
    """

    id: str
    name: str
    sets: dict[Choice, TriggerSet]


@dataclass(frozen=True)
class SourceRemote:
    id: str
    name: str
    buttons: tuple[SourceButton, ...]


def propose(buttons: Iterable[Button], source_buttons: Iterable[SourceButton]) -> dict[str, str]:
    """Match buttons to source buttons by name. {button id: source button id}.

    They match if the source button's normalised name equals the button's label or id.
    A name that fits two buttons, on either side, is left unmatched rather than guessed.
    """
    by_name: dict[str, set[str]] = {}
    for source_button in source_buttons:
        by_name.setdefault(normalise(source_button.name), set()).add(source_button.id)
    fits = {b.id: set().union(*(by_name.get(key, ()) for key in button_keys(b))) for b in buttons}
    wanted = [found for ids in fits.values() for found in ids]
    return {
        button: next(iter(ids))
        for button, ids in fits.items()
        if len(ids) == 1 and wanted.count(next(iter(ids))) == 1
    }
