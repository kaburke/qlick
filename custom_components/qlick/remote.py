"""QlickRemoteEntity: Home Assistant's view of one remote.

Home Assistant loads an integration's `remote` entities from this file name. The
entity is an adapter: it subscribes to its QlickRemote and shows its current activity,
and turns Home Assistant's `remote` actions into Coordinator calls. It holds no state
of its own, and restores none: Qlick saves the current activity itself.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_ACTIVITY,
    ATTR_DELAY_SECS,
    ATTR_HOLD_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    DEFAULT_HOLD_SECS,
    DEFAULT_NUM_REPEATS,
    RemoteEntity,
    RemoteEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, HOLD, PRESS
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


class QlickRemoteEntity(RemoteEntity):
    """Shows one QlickRemote, and passes on what is asked of it."""

    _attr_has_entity_name = True
    _attr_name = None  # the entity is the device's main feature, so it takes its name
    _attr_should_poll = False
    _attr_supported_features = RemoteEntityFeature.ACTIVITY
    # What the runtime card needs to draw the remote. It has no use in the history.
    _unrecorded_attributes = frozenset({"model", "own_buttons"})

    def __init__(self, remote: QlickRemote, coordinator: Coordinator) -> None:
        self._remote = remote
        self._coordinator = coordinator
        self._attr_unique_id = remote.id
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, remote.id)})

    # -- what it shows ---------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        return self._remote.is_on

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
        return {
            "last_activity": last.name if last is not None else None,
            "switching": self._remote.switching,
            "model": self._remote.definition.id,
            "own_buttons": [
                {"id": b.id, "name": b.label, "icon": self._remote.button_icon(b.id)}
                for b in self._remote.own_buttons()
            ],
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._remote.subscribe(self.async_write_ha_state))

    # -- what it does ----------------------------------------------------------------

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start an activity, given by name or id. With none given, the default one.

        A dashboard toggle gives none. Home Assistant's Harmony integration works the
        same way, apart from its configurable default.
        """
        if wanted := kwargs.get(ATTR_ACTIVITY):
            activity = self._remote.find_activity(wanted)
            if activity is None:
                raise ServiceValidationError(f"This remote has no activity called {wanted}.")
        else:
            activity = self._remote.default_activity
        if activity is not None:
            await self._coordinator.switch(self._remote, activity.id, self._context)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._coordinator.switch(self._remote, None, self._context)

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Press buttons, given by id, in order. The same as pressing them by hand.

        With `hold_secs` above 0 they are held. How long makes no difference: a button only
        has actions for a press and for a hold.
        """
        buttons = list(command)
        for button in buttons:
            if not self._remote.has_button(button):
                raise ServiceValidationError(f"This remote has no button called {button}.")
        presses = buttons * kwargs.get(ATTR_NUM_REPEATS, DEFAULT_NUM_REPEATS)
        delay = kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)
        gesture = HOLD if kwargs.get(ATTR_HOLD_SECS, DEFAULT_HOLD_SECS) > 0 else PRESS
        for i, button in enumerate(presses):
            if i:
                await asyncio.sleep(delay)
            await self._coordinator.press(
                self._remote, button, "entity", context=self._context, gesture=gesture
            )
