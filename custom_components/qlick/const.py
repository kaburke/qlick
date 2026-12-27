"""Constants for Qlick."""

from __future__ import annotations

DOMAIN = "qlick"

STATIC_URL = f"/{DOMAIN}_static"
PANEL_URL_PATH = DOMAIN
PANEL_COMPONENT = "qlick-panel"
PANEL_MODULE_FILE = "qlick-panel.js"
ICON_MODULE_FILE = "qlick-icon.js"
PANEL_TITLE = "Qlick"
# The icon is Qlick's own glyph, registered by qlick-icon.js under this prefix. If
# that script could not be added, the sidebar uses the stock icon instead.
ICON_PREFIX = DOMAIN
PANEL_ICON = f"{ICON_PREFIX}:remote"
PANEL_ICON_FALLBACK = "mdi:remote"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 5
# Until a switch ends, the remote's action buttons do nothing. So the steps that are
# Qlick's own have a limit. The user's own actions have none: they may contain any delay.
POWER_TIME_LIMIT = 10  # seconds; a power command that takes longer has failed
READY_TIME_LIMIT = 120  # seconds; how long to wait for a device to report that it is on
POWER_SETTLE_TIME = 30  # seconds; how late an entity may report what Qlick just did
SAVE_DELAY = 1  # seconds; a burst of edits makes one disk write

# Mappings run queued, so every press runs, in the order tapped.
SCRIPT_MODE = "queued"
MAX_RUNS = 50

# What an entity shows while its device is off, or while it does not know.
OFF_STATES = ("off", "standby")
UNKNOWN_STATES = ("unavailable", "unknown")
NOT_ON_STATES = (*OFF_STATES, *UNKNOWN_STATES)

GLOBAL = "global"
HAIR_DOMAIN = "hair"
