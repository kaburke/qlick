"""Reading HAIR's remotes from Home Assistant's registries. HAIR is optional."""

from __future__ import annotations

from typing import Any

from ..const import HAIR_DOMAIN
from ..hair_import import trigger_name


class HaHair:
    """Qlick's HairAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    def hair_remotes(self) -> list[dict[str, Any]]:
        """HAIR's remotes and their triggers, read from Home Assistant's registries.

        Empty when HAIR is not installed or has no triggers. Each HAIR trigger has an
        `event` entity named "<trigger> - Signal" on its remote's device; that
        entity fires once per press. Nothing here calls HAIR's own code.
        """
        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er

        entities = er.async_get(self._hass).entities.values()
        devices = dr.async_get(self._hass)
        found: dict[str, dict[str, Any]] = {}
        for entity in entities:
            if entity.platform != HAIR_DOMAIN or entity.domain != "event":
                continue
            if entity.disabled_by is not None or entity.device_id is None:
                continue
            device = devices.async_get(entity.device_id)
            if device is None:
                continue
            device_name = device.name_by_user or device.name or ""
            raw = entity.name or entity.original_name
            if not raw:
                state = self._hass.states.get(entity.entity_id)
                raw = (state.attributes.get("friendly_name") if state else "") or ""
            name = trigger_name(raw, device_name)
            if name is None:
                continue
            remote = found.setdefault(
                device.id, {"id": device.id, "name": device_name, "triggers": []}
            )
            remote["triggers"].append({"name": name, "entity_id": entity.entity_id})
        remotes = sorted(found.values(), key=lambda r: r["name"].casefold())
        for remote in remotes:
            remote["triggers"].sort(key=lambda t: t["name"].casefold())
        return remotes
