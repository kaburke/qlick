"""QlickRemoteEntity: Home Assistant's view of one remote.

Home Assistant loads an integration's `remote` entities from this file name. The
entity is thin: it shows what its QlickRemote holds and turns Home Assistant's
`remote` actions into Coordinator calls. It owns no Qlick state.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_ACTIVITY,
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    DEFAULT_NUM_REPEATS,
    RemoteEntity,
    RemoteEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoredExtraData, RestoreEntity

from .const import DOMAIN
from .coordinator import Coordinator
from .integration import Qlick
from .qlick_remote import QlickRemote

# Presses and switches go to the Coordinator as they come.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the entity for one remote."""
    qlick: Qlick = hass.data[DOMAIN]
    remote = qlick.remote(entry.entry_id)
    if remote is not None:
        async_add_entities([QlickRemoteEntity(remote, qlick.coordinator)])


class QlickRemoteEntity(RemoteEntity, RestoreEntity):
    """On while the remote has a current activity."""

    _attr_has_entity_name = True
    _attr_name = None  # the entity is the device's main feature, so it takes its name
    _attr_should_poll = False
    _attr_supported_features = RemoteEntityFeature.ACTIVITY

    def __init__(self, remote: QlickRemote, coordinator: Coordinator) -> None:
        self._remote = remote
        self._coordinator = coordinator
        self._attr_unique_id = remote.id
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, remote.id)})

    # -- what it shows ---------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        return self._remote.current_activity is not None

    @property
    def current_activity(self) -> str | None:
        current = self._remote.current_activity
        return current.name if current is not None else None

    @property
    def activity_list(self) -> list[str]:
        return [a.name for a in self._remote.activities()]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        last = self._remote.last_activity
        return {"last_activity": last.name if last is not None else None}

    # -- keeping the current activity across a restart ----------------------------------

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Saved by Home Assistant with the state. Ids, so a rename cannot break it."""
        current, last = self._remote.current_activity, self._remote.last_activity
        return RestoredExtraData(
            {
                "current_activity": current.id if current is not None else None,
                "last_activity": last.id if last is not None else None,
            }
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (saved := await self.async_get_last_extra_data()) is not None:
            data = saved.as_dict()
            self._remote.restore(data.get("current_activity"), data.get("last_activity"))
        self.async_on_remove(self._remote.subscribe(self.async_write_ha_state))

    # -- what it does ----------------------------------------------------------------

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start an activity, given by name or id. With none given, the default one."""
        if wanted := kwargs.get(ATTR_ACTIVITY):
            activity = self._remote.find_activity(wanted)
            if activity is None:
                raise ServiceValidationError(f"This remote has no activity called {wanted}.")
        else:
            activity = self._remote.default_activity
        if activity is not None:
            await self._coordinator.switch(self._remote, activity.id)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._coordinator.switch(self._remote, None)

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Press buttons, given by id, in order. The same as pressing them by hand."""
        buttons = list(command)
        for button in buttons:
            if not self._remote.has_button(button):
                raise ServiceValidationError(f"This remote has no button called {button}.")
        presses = buttons * kwargs.get(ATTR_NUM_REPEATS, DEFAULT_NUM_REPEATS)
        delay = kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)
        for i, button in enumerate(presses):
            if i:
                await asyncio.sleep(delay)
            await self._coordinator.press(
                self._remote, button, "entity", context=self._context
            )
