"""Constants for Qlick."""

from __future__ import annotations

DOMAIN = "qlick"
VERSION = "0.2.7"

STATIC_URL = f"/{DOMAIN}_static"
PANEL_URL_PATH = DOMAIN
PANEL_COMPONENT = "qlick-panel"
PANEL_MODULE_URL = f"{STATIC_URL}/qlick-panel.js?v={VERSION}"
PANEL_TITLE = "Qlick"
PANEL_ICON = "mdi:remote"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
SAVE_DELAY = 1  # seconds; a burst of edits makes one disk write

# Mappings run queued, so every press runs, in the order tapped.
SCRIPT_MODE = "queued"
MAX_RUNS = 50

GLOBAL = "global"
HAIR_DOMAIN = "hair"
