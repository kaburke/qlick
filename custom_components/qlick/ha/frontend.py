"""The setup panel, the runtime card, the sidebar icon, and the files they are served from."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from ..const import (
    CARD_MODULE_FILE,
    DOMAIN,
    ICON_MODULE_FILE,
    PANEL_COMPONENT,
    PANEL_ICON,
    PANEL_ICON_FALLBACK,
    PANEL_MODULE_FILE,
    PANEL_TITLE,
    PANEL_URL_PATH,
    REMOTES_URL,
    STATIC_URL,
)

_LOGGER = logging.getLogger(__name__)


async def serve_static(hass: Any, scripts: Path, definitions: Path) -> None:
    """Serve the folder with the scripts, and the one with the definition files."""
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(STATIC_URL, str(scripts), False),
            StaticPathConfig(REMOTES_URL, str(definitions), False),
        ]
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
    """Where a script is served. The version makes a browser fetch it again after an update.

    A script that loads another file passes the version on (see qlick-remote-view.js).
    """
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


def register_card(hass: Any, version: str | None) -> None:
    """Have every page load qlick-remote-card.js, so that the card can be used on any dashboard."""
    try:
        from homeassistant.components.frontend import add_extra_js_url

        add_extra_js_url(hass, static_url(CARD_MODULE_FILE, version))
    except Exception as err:  # noqa: BLE001 - a missing card must not stop Qlick
        _LOGGER.warning("Could not add Qlick's remote card to the dashboards: %s", err)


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
