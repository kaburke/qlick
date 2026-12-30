"""The commands that `remote` entities accept, for the integrations that Qlick knows.

Home Assistant has no way to ask a `remote` entity what it accepts, and every integration has
names of its own. So this has a table for each integration that somebody could test. The
names on the left are what the buttons of a remote are matched with (see `suggestions.py`).
"""

from __future__ import annotations

from ..suggestions import Command

# From RemoteKeyCode in androidtvremote2 0.3.3, the library of this integration. Its MUTE is
# the microphone's.
_ANDROID_TV_REMOTE = {
    "Up": "DPAD_UP",
    "Down": "DPAD_DOWN",
    "Left": "DPAD_LEFT",
    "Right": "DPAD_RIGHT",
    "OK": "DPAD_CENTER",
    "Back": "BACK",
    "Home": "HOME",
    "Menu": "MENU",
    "Info": "INFO",
    "Guide": "GUIDE",
    "Page up": "PAGE_UP",
    "Page down": "PAGE_DOWN",
    "Volume up": "VOLUME_UP",
    "Volume down": "VOLUME_DOWN",
    "Mute": "VOLUME_MUTE",
    "Channel up": "CHANNEL_UP",
    "Channel down": "CHANNEL_DOWN",
    "Play": "MEDIA_PLAY",
    "Pause": "MEDIA_PAUSE",
    "Play/Pause": "MEDIA_PLAY_PAUSE",
    "Stop": "MEDIA_STOP",
    "Rewind": "MEDIA_REWIND",
    "Fast forward": "MEDIA_FAST_FORWARD",
    "Previous": "MEDIA_PREVIOUS",
    "Next": "MEDIA_NEXT",
    "Record": "MEDIA_RECORD",
    **{str(n): str(n) for n in range(10)},
    "Enter": "ENTER",
    "Delete": "DEL",
    "Search": "SEARCH",
    "Settings": "SETTINGS",
    "Captions": "CAPTIONS",
    "Input": "TV_INPUT",
    "Power": "POWER",
}

_BY_INTEGRATION = {"androidtv_remote": _ANDROID_TV_REMOTE}


def commands_of(integration: str, entity_id: str) -> tuple[Command, ...]:
    """What a `remote` entity of this integration accepts. Empty if Qlick doesn't know it."""

    def action(command: str) -> dict:
        return {
            "action": "remote.send_command",
            "target": {"entity_id": entity_id},
            # Without this, Home Assistant waits 0.4 seconds after each command. A button that
            # repeats faster than that would go on after it is let go.
            "data": {"command": command, "delay_secs": 0},
        }

    known = _BY_INTEGRATION.get(integration, {})
    return tuple(Command(f"{entity_id}/{c}", name, action(c)) for name, c in known.items())
