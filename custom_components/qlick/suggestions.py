"""Suggesting actions for a remote's buttons: the matching rules. Plain Python.

A Home Assistant device offers two things that a button of a remote can do: what its media
players support, and its button entities, by their names. There is no knowledge of brands
here. The registry reading is in `ha/offers.py`, and `action_suggester.py` applies the
suggestions.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NamedTuple

from .definition import Button
from .names import button_keys, normalise


class Player(NamedTuple):
    """A media player, and what it supports: Home Assistant's MediaPlayerEntityFeature."""

    entity_id: str
    name: str
    features: int


class Press(NamedTuple):
    """A button entity. Its name is without that of its device."""

    entity_id: str
    name: str


class Offer(NamedTuple):
    """What one Home Assistant device can be asked to do."""

    id: str
    name: str
    entities: frozenset[str]
    players: tuple[Player, ...]
    presses: tuple[Press, ...]


class Suggestion(NamedTuple):
    action: dict[str, Any]
    text: str


# The features of a media player, as in Home Assistant's MediaPlayerEntityFeature.
_PAUSE, _VOLUME_SET, _VOLUME_MUTE, _PREVIOUS, _NEXT = 1, 4, 8, 16, 32
_VOLUME_STEP, _STOP, _PLAY = 1024, 4096, 16384

# What a media player can do for a button with this name: the action, the features of which
# it needs one, and how to say it.
_PLAYER_ACTIONS = {
    "volumeup": ("volume_up", _VOLUME_STEP | _VOLUME_SET, "turn up the volume of {}"),
    "volumedown": ("volume_down", _VOLUME_STEP | _VOLUME_SET, "turn down the volume of {}"),
    "mute": ("volume_mute", _VOLUME_MUTE, "mute or unmute {}"),
    "play": ("media_play", _PLAY, "play on {}"),
    "pause": ("media_pause", _PAUSE, "pause {}"),
    "stop": ("media_stop", _STOP, "stop {}"),
    "skipforward": ("media_next_track", _NEXT, "skip to the next track on {}"),
    "skipback": ("media_previous_track", _PREVIOUS, "skip to the previous track on {}"),
}

# Other names that a button entity can have for what a button of a remote is called.
_OTHER_NAMES = {
    "volumeup": ("volup",),
    "volumedown": ("voldown",),
    "mute": ("volumemute", "mutetoggle", "togglemute"),
    "channelup": ("chup", "channelplus"),
    "channeldown": ("chdown", "channelminus"),
    "play": ("playpause",),
    "pause": ("playpause",),
    "skipforward": ("next", "nexttrack", "skipnext"),
    "skipback": ("previous", "previoustrack", "skipprevious"),
    "fastforward": ("forward",),
    "rewind": ("fastrewind",),
    "ok": ("select", "enter", "center"),
    "back": ("return",),
}


def _press(offer: Offer, names: Iterable[str]) -> Suggestion | None:
    """Press the button entity with one of these names, the first that is there.

    A name that two of them have is not guessed.
    """
    for name in names:
        found = [press for press in offer.presses if normalise(press.name) == name]
        if len(found) == 1:
            action = {"action": "button.press", "target": {"entity_id": found[0].entity_id}}
            return Suggestion(action, f"press {found[0].name} on {offer.name}")
    return None


def _play(offer: Offer, keys: Iterable[str], preferred: Iterable[str]) -> Suggestion | None:
    """What a media player of the device can do for this button.

    With several, such as the zones of a receiver, one that the activity uses goes first.
    """
    players = sorted(offer.players, key=lambda p: (p.entity_id not in preferred, p.entity_id))
    for key in keys:
        service, needs, text = _PLAYER_ACTIONS.get(key, ("", 0, ""))
        for player in players:
            if player.features & needs:
                action: dict[str, Any] = {
                    "action": f"media_player.{service}",
                    "target": {"entity_id": player.entity_id},
                }
                if service == "volume_mute":
                    # Home Assistant has no action that toggles it.
                    muted = f"is_state_attr('{player.entity_id}', 'is_volume_muted', true)"
                    action["data"] = {"is_volume_muted": f"{{{{ not {muted} }}}}"}
                return Suggestion(action, text.format(player.name))
    return None


def suggest(
    buttons: Iterable[Button], offer: Offer, preferred: Iterable[str] = ()
) -> dict[str, Suggestion]:
    """What each button could do on this device, by button id, where there is something.

    A button entity with the same name fits best, because it is what the device's own remote
    does. One with another name for the same thing comes after the media player: "Play-Pause"
    for Play also pauses.
    """
    preferred = frozenset(preferred)
    found: dict[str, Suggestion] = {}
    for button in buttons:
        keys = sorted(button_keys(button))
        others = [name for key in keys for name in _OTHER_NAMES.get(key, ())]
        suggestion = (
            _press(offer, keys) or _play(offer, keys, preferred) or _press(offer, others)
        )
        if suggestion is not None:
            found[button.id] = suggestion
    return found
