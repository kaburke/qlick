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
STORAGE_VERSION = 4
POWER_TIME_LIMIT = 10  # seconds; a power command that takes longer has failed
POWER_SETTLE_TIME = 30  # seconds; how late an entity may report what Qlick just did
SAVE_DELAY = 1  # seconds; a burst of edits makes one disk write

# Mappings run queued, so every press runs, in the order tapped.
SCRIPT_MODE = "queued"
MAX_RUNS = 50

GLOBAL = "global"
HAIR_DOMAIN = "hair"
