"""Qlick: set up a remote in Home Assistant and map its buttons to actions."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import websocket_api as ha_websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import services
from .const import DOMAIN
from .definition import load_definitions
from .errors import ConfigError
from .ha import devices, frontend, storage
from .ha.hair import HaHair
from .ha.media import HaMedia
from .ha.offers import HaOffers
from .ha.power import HaPower
from .ha.references import HaReferences
from .ha.scripts import HaScripts
from .ha.triggers import HaTriggers
from .integration import Qlick
from .persistence import Persistence
from .websocket_api import COMMANDS

_LOGGER = logging.getLogger(__name__)

HERE = Path(__file__).parent
REMOTES_DIR = HERE / "remotes"
STATIC_DIR = HERE / "www"

PLATFORMS = [Platform.REMOTE]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Build Qlick once. Each config entry (one per remote) registers with it."""
    definitions = await hass.async_add_executor_job(load_definitions, REMOTES_DIR)
    qlick = Qlick(
        actions=HaScripts(hass),
        triggers=HaTriggers(hass),
        references=HaReferences(hass),
        trigger_source=HaHair(hass),
        offers=HaOffers(hass),
        power=HaPower(hass),
        media=HaMedia(hass),
        persistence=Persistence(storage.make_store(hass)),
        definitions=definitions,
    )
    await qlick.async_load()
    hass.data[DOMAIN] = qlick
    services.async_register(hass, qlick.input_selector)

    await frontend.serve_static(hass, STATIC_DIR, REMOTES_DIR)
    for command in COMMANDS:
        ha_websocket_api.async_register_command(hass, command)
    version = await frontend.integration_version(hass)
    icon_registered = frontend.register_icon(hass, version)
    frontend.register_card(hass, version)
    await frontend.register_panel(hass, version, icon_registered)

    known = {entry.entry_id for entry in hass.config_entries.async_entries(DOMAIN)}
    for remote_id in qlick.persistence.remote_ids():
        if remote_id not in known:
            _LOGGER.warning(
                "Saved settings for remote %s have no matching remote and were left in place",
                remote_id,
            )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start one remote and show it as a device with a `remote` entity."""
    qlick: Qlick = hass.data[DOMAIN]
    try:
        remote = await qlick.async_add_remote(entry.entry_id, entry.data["model"])
    except ConfigError as err:
        raise ConfigEntryError(str(err)) from err
    devices.ensure_device(hass, entry, remote.definition)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_entry_updated))
    return True


async def _entry_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Keep the device's name in step when the remote is renamed."""
    qlick: Qlick = hass.data[DOMAIN]
    remote = qlick.remote(entry.entry_id)
    if remote is not None:
        devices.ensure_device(hass, entry, remote.definition)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop one remote. Its saved settings stay, in case it is turned back on."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    qlick: Qlick = hass.data[DOMAIN]
    await qlick.async_remove_remote(entry.entry_id)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The remote was deleted: Home Assistant will not clean our file, so we do."""
    qlick: Qlick = hass.data[DOMAIN]
    await qlick.async_delete_remote_data(entry.entry_id)
