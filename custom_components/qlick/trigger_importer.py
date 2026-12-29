"""TriggerImporter: imports triggers from a trigger source, such as HAIR.

An application service. It proposes which button of a source belongs to each button of
a QlickRemote, and applies the chosen ones through the Configurator, as ordinary
bindings. What a press is in a source, and which triggers it takes, only the source's
adapter knows. The matching rules are in `trigger_import.py`. It holds no state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from . import trigger_import
from .configurator import Configurator
from .const import GESTURES
from .errors import ConfigError
from .qlick_remote import QlickRemote
from .trigger_import import Choice, SourceButton, SourceRemote, TriggerSet


class TriggerSource(Protocol):
    def source_remotes(self) -> list[SourceRemote]:
        """The remotes that triggers can be imported from, or [] if there are none."""
        ...


@dataclass(frozen=True)
class Pick:
    """The source button chosen for a button, and what the button responds to."""

    source_button: str
    choice: str = Choice.PRESS


class TriggerImporter:
    def __init__(self, source: TriggerSource, configurator: Configurator) -> None:
        self._source = source
        self._configurator = configurator

    def source_remotes(self) -> list[SourceRemote]:
        return self._source.source_remotes()

    def _buttons(self, source_id: str) -> tuple[SourceButton, ...]:
        for found in self.source_remotes():
            if found.id == source_id:
                return found.buttons
        raise ConfigError("The remote to import from is not there.")

    def propose(self, remote: QlickRemote, source_id: str) -> dict[str, str]:
        """Which source button goes with which button, by name. {button id: source button id}"""
        return trigger_import.propose(remote.buttons(), self._buttons(source_id))

    async def apply(
        self, remote: QlickRemote, source_id: str, picks: dict[str, Pick | None]
    ) -> dict[str, str]:
        """Replace the triggers of each picked button. None removes the triggers it has.
        Returns {button: error}.

        Each button is applied on its own, so one refused trigger does not stop
        the others.
        """
        offered = {b.id: b for b in self._buttons(source_id)}
        failed: dict[str, str] = {}
        for button, pick in picks.items():
            try:
                triggers = {} if pick is None else self._triggers(offered, pick)
                # All that the button had goes, also for a gesture that isn't in the set.
                await self._configurator.set_binding(
                    remote, button, {gesture: triggers.get(gesture, []) for gesture in GESTURES}
                )
            except ConfigError as err:
                failed[button] = err.message
        return failed

    @staticmethod
    def _triggers(offered: dict[str, SourceButton], pick: Pick) -> TriggerSet:
        source_button = offered.get(pick.source_button)
        if source_button is None:
            raise ConfigError("That is not a button of the remote to import from.")
        if pick.choice not in source_button.sets:
            raise ConfigError("The remote to import from doesn't support that for this button.")
        return source_button.sets[pick.choice]
