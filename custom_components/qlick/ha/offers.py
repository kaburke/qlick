"""Reading what Home Assistant's devices offer that a button of a remote can do."""

from __future__ import annotations

from typing import Any

from ..suggestions import Command, Offer, Player, Press
from .commands import commands_of

PLAYER, BUTTON, REMOTE = "media_player", "button", "remote"


class HaOffers:
    """The ActionSuggester's OfferAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    def offers(self) -> list[Offer]:
        """Every device with a media player, a button entity, or a `remote` entity whose commands
        Qlick knows.

        A media player without a device, such as one from a Template helper or from YAML,
        counts as one by itself.
        """
        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er

        devices = dr.async_get(self._hass)
        entities: dict[str, set[str]] = {}
        players: dict[str, list[Player]] = {}
        presses: dict[str, list[Press]] = {}
        commands: dict[str, list[Command]] = {}
        names: dict[str, str] = {}
        domains: dict[str, str] = {}  # the integration of each device's first one
        platforms: dict[str, str] = {}  # that of each media player without a device
        with_device = set()
        for entity in er.async_get(self._hass).entities.values():
            if entity.disabled_by is not None:
                continue
            if entity.device_id is None:
                platforms[entity.entity_id] = entity.platform
                continue
            device = devices.async_get(entity.device_id)
            if device is None:
                continue
            with_device.add(entity.entity_id)
            names[device.id] = device.name_by_user or device.name or entity.entity_id
            entities.setdefault(device.id, set()).add(entity.entity_id)
            if entity.domain == PLAYER:
                player = self._player(entity.entity_id, entity.supported_features)
                players.setdefault(device.id, []).append(player)
                domains.setdefault(device.id, entity.platform)
            elif entity.domain == BUTTON and entity.entity_category is None:
                # One with a category is about the device itself, such as "Restart".
                press = Press(entity.entity_id, entity.entity_name)
                presses.setdefault(device.id, []).append(press)
                domains.setdefault(device.id, entity.platform)
            elif entity.domain == REMOTE:
                if known := commands_of(entity.platform, entity.entity_id):
                    commands.setdefault(device.id, []).extend(known)
                    domains.setdefault(device.id, entity.platform)
        for state in self._hass.states.async_all(PLAYER):
            if state.entity_id not in with_device:
                player = self._player(state.entity_id, None)
                names[player.entity_id] = player.name
                entities[player.entity_id] = {player.entity_id}
                players[player.entity_id] = [player]
                domains[player.entity_id] = platforms.get(player.entity_id, "")
        return [
            Offer(
                found,
                names[found],
                frozenset(entities[found]),
                tuple(players.get(found, ())),
                tuple(presses.get(found, ())),
                self._integration(domains[found]),
                tuple(commands.get(found, ())),
            )
            for found in entities
            if found in domains
        ]

    def _integration(self, domain: str) -> str:
        """The name of an integration, or "" if it is not loaded."""
        from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration

        try:
            return async_get_loaded_integration(self._hass, domain).name
        except IntegrationNotLoaded:
            return ""

    def _player(self, entity_id: str, registered: int | None) -> Player:
        """The state says what it supports now. The registry is for one without a state."""
        state = self._hass.states.get(entity_id)
        attributes = state.attributes if state is not None else {}
        features = attributes.get("supported_features", registered) or 0
        return Player(entity_id, attributes.get("friendly_name") or entity_id, int(features))
