"""HairImporter: imports triggers from a HAIR remote.

An application service. It proposes which HAIR trigger belongs to each button, and
applies the chosen ones through the Configurator, as ordinary bindings. The matching
rules are in `hair_import.py`. It holds no state.
"""

from __future__ import annotations

from typing import Any, Protocol

from . import hair_import
from .configurator import Configurator
from .errors import ConfigError
from .qlick_remote import QlickRemote


class HairAdapter(Protocol):
    def hair_remotes(self) -> list[dict[str, Any]]: ...


class HairImporter:
    def __init__(self, hair: HairAdapter, configurator: Configurator) -> None:
        self._hair = hair
        self._configurator = configurator

    def hair_remotes(self) -> list[dict[str, Any]]:
        """HAIR's remotes with their triggers, or [] when HAIR is not there."""
        return self._hair.hair_remotes()

    def _triggers(self, hair_id: str) -> list[dict[str, str]]:
        for found in self.hair_remotes():
            if found["id"] == hair_id:
                return found["triggers"]
        raise ConfigError("HAIR has no such remote.")

    def propose(self, remote: QlickRemote, hair_id: str) -> dict[str, str]:
        """Which HAIR trigger (entity id) goes with which button, by name."""
        return hair_import.propose(remote.buttons(), self._triggers(hair_id))

    async def apply(
        self, remote: QlickRemote, hair_id: str, picks: dict[str, str | None]
    ) -> dict[str, str]:
        """Bind each picked button to its HAIR trigger. None removes the triggers it has.
        Returns {button: error}.

        Each button is applied on its own, so one refused trigger does not stop
        the others.
        """
        allowed = {t["entity_id"] for t in self._triggers(hair_id)}
        failed: dict[str, str] = {}
        for button, entity_id in picks.items():
            if entity_id == "":
                continue
            try:
                if entity_id is not None and entity_id not in allowed:
                    raise ConfigError("That is not a trigger of this HAIR remote.")
                triggers = [] if entity_id is None else [hair_import.trigger_config(entity_id)]
                await self._configurator.set_binding(remote, button, triggers)
            except ConfigError as err:
                failed[button] = err.message
        return failed
