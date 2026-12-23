"""Showing a remote as a Home Assistant device."""

from __future__ import annotations

from typing import Any

from ..const import DOMAIN
from ..definition import RemoteDefinition


def ensure_device(hass: Any, entry: Any, definition: RemoteDefinition) -> None:
    """Make sure the remote appears as a Home Assistant device, named like its entry."""
    from homeassistant.helpers import device_registry as dr

    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        model=definition.name,
    )
