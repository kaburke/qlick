"""The only file that calls Home Assistant's script, trigger, storage and panel helpers.

These helpers are internal Home Assistant code, not a published interface. If a
release changes a signature, this is the one file to fix. The script and trigger
calls were proven on Home Assistant 2026.12.3 by the spike. The storage, device
and panel calls are standard, and are checked on a real system in iteration 1.
"""

from __future__ import annotations

import inspect
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .const import (
    DOMAIN,
    HAIR_DOMAIN,
    MAX_RUNS,
    PANEL_COMPONENT,
    ICON_MODULE_FILE,
    PANEL_ICON,
    PANEL_ICON_FALLBACK,
    PANEL_MODULE_FILE,
    PANEL_TITLE,
    PANEL_URL_PATH,
    SCRIPT_MODE,
    STATIC_URL,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .definition import RemoteDefinition
from .errors import ConfigError
from .hair_import import trigger_name
from .persistence import migrate
from .problems import MISSING

_LOGGER = logging.getLogger(__name__)

_ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
_NOT_AN_ID = ("all", "none")


def _ids(value: Any) -> list[str]:
    """Plain ids from what Home Assistant's extraction returns: a string or a list of them.

    Templates and the words "all" and "none" are not ids and are left out.
    """
    if value is None:
        return []
    items = [value] if isinstance(value, str) else list(value)
    return [
        i for i in items if isinstance(i, str) and "{" not in i and i not in _NOT_AN_ID
    ]


def _message(err: Exception) -> str:
    """A short, readable description of what Home Assistant complained about."""
    text = str(err).strip()
    return f"{type(err).__name__}: {text}" if text else type(err).__name__


def normalise_triggers(triggers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn editor output into the form the trigger helper validates.

    The editor writes the user-facing form (`trigger: ...`). Automations pass it
    through cv.TRIGGER_SCHEMA first, and the helper then reads the internal
    `platform` key. We do the same. If the schema is missing, fall back to
    renaming the key by hand and let the helper judge.
    """
    from homeassistant.helpers import config_validation as cv

    schema = getattr(cv, "TRIGGER_SCHEMA", None)
    if schema is not None:
        try:
            return schema(triggers)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("cv.TRIGGER_SCHEMA rejected the triggers: %s", err)
            raise ConfigError(_message(err)) from err
    fixed = []
    for item in triggers:
        item = dict(item)
        if "platform" not in item and "trigger" in item:
            item["platform"] = item.pop("trigger")
        fixed.append(item)
    return fixed


def _trigger_log(level: int, message: str, **kwargs: Any) -> None:
    """Receive log lines from Home Assistant's trigger machinery."""
    _LOGGER.log(level, "trigger: %s", message)


class HaAdapter:
    """What the Executor and the Listener use to reach Home Assistant."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    # -- actions ----------------------------------------------------------------

    async def validate_actions(self, actions: list[dict[str, Any]]) -> list[Any]:
        """Check an action list with Home Assistant's own validator."""
        from homeassistant.helpers.script import async_validate_actions_config

        try:
            return await async_validate_actions_config(self._hass, actions)
        except Exception as err:  # noqa: BLE001 - anything here means "not valid"
            raise ConfigError(_message(err)) from err

    def build_script(self, validated: list[Any], name: str) -> Any:
        """Build a runner for an action list. It is not registered, so it is not listed."""
        from homeassistant.helpers.script import Script

        try:
            return Script(
                self._hass,
                validated,
                name,
                DOMAIN,
                script_mode=SCRIPT_MODE,
                max_runs=MAX_RUNS,
            )
        except Exception as err:  # noqa: BLE001
            raise ConfigError(_message(err)) from err

    async def unload_script(self, script: Any) -> None:
        """Discard a runner. Works whether Home Assistant makes this sync or async."""
        try:
            result = script.async_unload()
            if inspect.isawaitable(result):
                await result
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unloading a script failed")

    # -- triggers ---------------------------------------------------------------

    async def validate_triggers(self, triggers: list[dict[str, Any]]) -> list[Any]:
        """Normalise and validate triggers. Raises ConfigError if they are not valid."""
        from homeassistant.helpers import trigger as trigger_helper

        normalised = normalise_triggers(triggers)
        try:
            return await trigger_helper.async_validate_trigger_config(
                self._hass, normalised
            )
        except ConfigError:
            raise
        except Exception as err:  # noqa: BLE001
            raise ConfigError(_message(err)) from err

    async def attach_triggers(
        self, validated: list[Any], action: Callable[..., Any], name: str
    ) -> Callable[[], None]:
        """Attach validated triggers. Returns the function that detaches them."""
        from homeassistant.helpers import trigger as trigger_helper

        try:
            detach = await trigger_helper.async_initialize_triggers(
                self._hass, validated, action, DOMAIN, name, _trigger_log
            )
        except Exception as err:  # noqa: BLE001
            raise ConfigError(_message(err)) from err
        if detach is None:
            raise ConfigError("Home Assistant did not attach the trigger.")
        return detach


    # -- things that are referred to but are not there -----------------------------------

    def missing_in_triggers(self, validated: list[Any]) -> list[str]:
        """Categories of what validated triggers refer to but cannot be found.

        Home Assistant's own extraction lists what each trigger refers to (the same
        functions it uses for a script's "wait for trigger"). Home Assistant accepts a
        trigger on something that is gone, and it simply never fires, so nothing else
        reports it. Needs triggers that have been validated, not the saved form.
        """
        from homeassistant.const import TargetKey
        from homeassistant.helpers import trigger as trigger_helper

        refs: dict[str, set[str]] = {kind: set() for kind in MISSING}
        for conf in validated:
            try:
                refs["entity"].update(_ids(trigger_helper.async_extract_entities(conf)))
                refs["device"].update(_ids(trigger_helper.async_extract_devices(conf)))
                for kind, key in (
                    ("area", TargetKey.AREA_ID),
                    ("floor", TargetKey.FLOOR_ID),
                    ("label", TargetKey.LABEL_ID),
                ):
                    refs[kind].update(_ids(trigger_helper.async_extract_targets(conf, key)))
            except Exception:  # noqa: BLE001 - an odd trigger must not break the panel
                _LOGGER.debug("Could not list what a trigger refers to", exc_info=True)
        return self._absent(refs)

    def missing_in_script(self, script: Any) -> list[str]:
        """Categories of what a built script refers to but cannot be found.

        The script lists what it refers to itself, including inside nested steps and
        conditions. Entities in templates are not listed, so they are not checked.
        """
        refs: dict[str, set[str]] = {kind: set() for kind in MISSING}
        for kind, attribute in (
            ("entity", "referenced_entities"),
            ("device", "referenced_devices"),
            ("area", "referenced_areas"),
            ("floor", "referenced_floors"),
            ("label", "referenced_labels"),
        ):
            try:
                refs[kind].update(_ids(getattr(script, attribute)))
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Could not list the %s a script refers to", kind, exc_info=True)
        return self._absent(refs)

    def _absent(self, refs: dict[str, set[str]]) -> list[str]:
        """The categories (in a fixed order) that have at least one id that is not there."""
        found = []
        for kind, ids in refs.items():
            if kind == "entity":
                ids = {i for i in ids if _ENTITY_ID.match(i)}
            if any(not self._exists(kind, i) for i in sorted(ids)):
                found.append(MISSING[kind])
        return found

    def _exists(self, kind: str, item: str) -> bool:
        """Whether a referenced id is there. If it cannot be looked up, say it is."""
        try:
            if kind == "entity":
                return self._hass.states.get(item) is not None
            if kind == "device":
                from homeassistant.helpers import device_registry as dr

                return dr.async_get(self._hass).async_get(item) is not None
            if kind == "area":
                from homeassistant.helpers import area_registry as ar

                return ar.async_get(self._hass).async_get_area(item) is not None
            if kind == "floor":
                from homeassistant.helpers import floor_registry as fr

                return fr.async_get(self._hass).async_get_floor(item) is not None
            from homeassistant.helpers import label_registry as lr

            return lr.async_get(self._hass).async_get_label(item) is not None
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not look up %s %s", kind, item, exc_info=True)
            return True

    # -- HAIR (optional) -----------------------------------------------------------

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


# -- storage ----------------------------------------------------------------------


def make_store(hass: Any) -> Any:
    """The Store for Qlick's configuration, with migrations from older versions."""
    from homeassistant.helpers.storage import Store

    class QlickStore(Store):
        async def _async_migrate_func(
            self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
        ) -> dict[str, Any]:
            return migrate(old_major_version, old_data)

    return QlickStore(hass, STORAGE_VERSION, STORAGE_KEY)


# -- devices ----------------------------------------------------------------------


def ensure_device(hass: Any, entry: Any, definition: RemoteDefinition) -> None:
    """Make sure the remote appears as a Home Assistant device, named like its entry."""
    from homeassistant.helpers import device_registry as dr

    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        model=definition.name,
    )


# -- the setup panel ---------------------------------------------------------------


async def serve_static(hass: Any, directory: Path) -> None:
    """Serve the panel's folder."""
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(directory), False)]
    )


async def integration_version(hass: Any) -> str | None:
    """Qlick's version, as Home Assistant read it from manifest.json.

    The manifest is the only place the version is written. If Home Assistant does not
    give it, the files are served without a version in their address and a warning is
    logged; the panel still works, but a browser may keep an old copy of it.
    """
    try:
        from homeassistant.loader import async_get_integration

        integration = await async_get_integration(hass, DOMAIN)
        version = integration.version
    except Exception as err:  # noqa: BLE001 - the version is only for cache-busting
        _LOGGER.warning("Could not read Qlick's version from Home Assistant: %s", err)
        return None
    return str(version) if version else None


def static_url(filename: str, version: str | None) -> str:
    """Where a file in the panel's folder is served. The version makes a browser fetch it again after an update."""
    url = f"{STATIC_URL}/{filename}"
    return f"{url}?v={version}" if version else url


def register_icon(hass: Any, version: str | None) -> bool:
    """Have every page load qlick-icon.js, which registers the sidebar icon.

    The sidebar draws before the panel's own script is loaded, so the icon cannot be
    registered by the panel. Returns False if Home Assistant refused; the panel then
    keeps the stock icon.
    """
    try:
        from homeassistant.components.frontend import add_extra_js_url

        add_extra_js_url(hass, static_url(ICON_MODULE_FILE, version))
    except Exception as err:  # noqa: BLE001 - a missing icon must not stop Qlick
        _LOGGER.warning("Could not add Qlick's sidebar icon, using the stock icon: %s", err)
        return False
    return True


async def register_panel(hass: Any, version: str | None, icon_registered: bool) -> None:
    """Add Qlick to the sidebar. Only an administrator sees it."""
    from homeassistant.components import panel_custom

    if PANEL_URL_PATH in hass.data.get("frontend_panels", {}):
        return
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_COMPONENT,
        frontend_url_path=PANEL_URL_PATH,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON if icon_registered else PANEL_ICON_FALLBACK,
        module_url=static_url(PANEL_MODULE_FILE, version),
        embed_iframe=False,
        require_admin=True,
    )
