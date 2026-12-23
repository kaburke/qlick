"""The Store that keeps Qlick's configuration."""

from __future__ import annotations

from typing import Any

from ..const import STORAGE_KEY, STORAGE_VERSION
from ..persistence import migrate


def make_store(hass: Any) -> Any:
    """The Store for Qlick's configuration, with migrations from older versions."""
    from homeassistant.helpers.storage import Store

    class QlickStore(Store):
        async def _async_migrate_func(
            self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
        ) -> dict[str, Any]:
            return migrate(old_major_version, old_data)

    return QlickStore(hass, STORAGE_VERSION, STORAGE_KEY)
