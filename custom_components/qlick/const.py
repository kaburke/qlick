"""Constants for Qlick."""

from __future__ import annotations

DOMAIN = "qlick"

STATIC_URL = f"/{DOMAIN}_static"
REMOTES_URL = f"/{DOMAIN}_remotes"
PANEL_URL_PATH = DOMAIN
PANEL_COMPONENT = "qlick-panel"
PANEL_MODULE_FILE = "qlick-panel.js"
ICON_MODULE_FILE = "qlick-icon.js"
CARD_MODULE_FILE = "qlick-remote-card.js"
PANEL_TITLE = "Qlick"
# The icon is Qlick's own glyph, registered by qlick-icon.js under this prefix. If
# that script could not be added, the sidebar uses the stock icon instead.
ICON_PREFIX = DOMAIN
PANEL_ICON = f"{ICON_PREFIX}:remote"
PANEL_ICON_FALLBACK = "mdi:remote"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 8
# Until a switch ends, the remote's action buttons do nothing. So a power command has a
# limit. The user's own actions have none: they may contain any delay.
POWER_TIME_LIMIT = 10  # seconds; a power command that takes longer has failed
# How late an entity may report what Qlick just did. The same for every device, however long
# it takes to start: this is about the entity, and a delay is about the equipment.
POWER_SETTLE_TIME = 30  # seconds
SAVE_DELAY = 1  # seconds; a burst of edits makes one disk write

# Mappings run queued, so every press runs, in the order tapped.
SCRIPT_MODE = "queued"
MAX_RUNS = 50

# What an entity shows while its device is off, or while it does not know.
OFF_STATES = ("off", "standby")
UNKNOWN_STATES = ("unavailable", "unknown")
NOT_ON_STATES = (*OFF_STATES, *UNKNOWN_STATES)

GLOBAL = "global"

# The ways to use a button. Each has its own triggers and its own actions, by scope. These are
# only keys: which one it was is decided by the trigger, or by the card for a touch. The value
# is the one whose actions run if a gesture has none.
PRESS = "press"
HOLD = "hold"
GESTURES = {PRESS: None, HOLD: PRESS}

HAIR_DOMAIN = "hair"
