"""Suggesting actions for a remote's buttons: the matching rules. Plain Python.

A Home Assistant device offers three things that a button of a remote can do: what its media
players support, its button entities, and the commands of its `remote` entities, the last two by
their names. There is no knowledge of any particular integration here. The registry reading is in `ha/offers.py`, and `action_suggester.py` applies the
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


class Command(NamedTuple):
    """A command that a `remote` entity accepts, with the action that sends it."""

    id: str
    name: str
    action: dict[str, Any]


class Offer(NamedTuple):
    """What one Home Assistant device can be asked to do."""

    id: str
    name: str
    entities: frozenset[str]
    players: tuple[Player, ...]
    presses: tuple[Press, ...]
    integration: str = ""  # its name, to tell devices with the same name apart
    commands: tuple[Command, ...] = ()


class Choice(NamedTuple):
    """One thing a device can do for a button. `under` is the heading it is listed with."""

    id: str
    label: str
    under: str
    action: dict[str, Any]


# The features of a media player, as in Home Assistant's MediaPlayerEntityFeature.
_PAUSE, _VOLUME_SET, _VOLUME_MUTE, _PREVIOUS, _NEXT = 1, 4, 8, 16, 32
_VOLUME_STEP, _STOP, _PLAY = 1024, 4096, 16384

# What a media player can do for a button with this name: the action, the features of which
# it needs one, and what it is called in the list of choices.
_PLAYER_ACTIONS = {
    "volumeup": ("volume_up", _VOLUME_STEP | _VOLUME_SET, "Turn up the volume"),
    "volumedown": ("volume_down", _VOLUME_STEP | _VOLUME_SET, "Turn down the volume"),
    "mute": ("volume_mute", _VOLUME_MUTE, "Mute or unmute"),
    "play": ("media_play", _PLAY, "Play"),
    "pause": ("media_pause", _PAUSE, "Pause"),
    "stop": ("media_stop", _STOP, "Stop"),
    "skipforward": ("media_next_track", _NEXT, "Next track"),
    "skipback": ("media_previous_track", _PREVIOUS, "Previous track"),
}

# Other names that a button entity or a command can have for what a button of a remote is called.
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


def _player_choice(player: Player, key: str) -> Choice | None:
    """What a media player can do for a button with this name. None if it doesn't support it."""
    service, needs, label = _PLAYER_ACTIONS.get(key, ("", 0, ""))
    if not player.features & needs:
        return None
    action: dict[str, Any] = {
        "action": f"media_player.{service}",
        "target": {"entity_id": player.entity_id},
    }
    if service == "volume_mute":
        # Home Assistant has no action that toggles it.
        muted = f"is_state_attr('{player.entity_id}', 'is_volume_muted', true)"
        action["data"] = {"is_volume_muted": f"{{{{ not {muted} }}}}"}
    return Choice(f"{player.entity_id}/{service}", label, player.name, action)


def _press_choice(press: Press) -> Choice:
    action = {"action": "button.press", "target": {"entity_id": press.entity_id}}
    return Choice(press.entity_id, press.name or press.entity_id, "Buttons", action)


def _by_name(offer: Offer) -> list[tuple[str, str]]:
    """The name and the id of the choice, of everything that is matched by its name."""
    return [
        *((press.name, _press_choice(press).id) for press in offer.presses),
        *((command.name, command.id) for command in offer.commands),
    ]


def choices(offer: Offer) -> list[Choice]:
    """Everything a device can do for a button: its button entities, commands and media players."""
    presses = sorted(offer.presses, key=lambda p: (p.name.casefold(), p.entity_id))
    found = [_player_choice(player, key) for player in offer.players for key in _PLAYER_ACTIONS]
    commands = [Choice(c.id, c.name, "Commands", c.action) for c in offer.commands]
    return [*map(_press_choice, presses), *commands, *(c for c in found if c is not None)]


def _named(offer: Offer, names: Iterable[str]) -> str | None:
    """The button entity or command with one of these names, the first that is there.

    A name that two of them have is not guessed.
    """
    for name in names:
        found = [choice for own, choice in _by_name(offer) if normalise(own) == name]
        if len(found) == 1:
            return found[0]
    return None


def _with_two_names(offer: Offer, names: Iterable[str]) -> str | None:
    """The button entity or command called, say, "Select/OK", if all its names are among these.

    One such as "Back/Exit" could be for either of two buttons, so it is not guessed.
    """
    found = []
    for own, choice in _by_name(offer):
        parts = {normalise(part) for part in own.split("/")} - {""}
        if parts and parts <= set(names):
            found.append(choice)
    return found[0] if len(found) == 1 else None


def _play(offer: Offer, keys: Iterable[str], preferred: Iterable[str]) -> str | None:
    """What a media player of the device can do for a button with one of these names.

    With several, such as the zones of a receiver, one that the activity uses goes first.
    """
    players = sorted(offer.players, key=lambda p: (p.entity_id not in preferred, p.entity_id))
    for key in keys:
        for player in players:
            if (choice := _player_choice(player, key)) is not None:
                return choice.id
    return None


def suggest(
    buttons: Iterable[Button], offer: Offer, preferred: Iterable[str] = ()
) -> dict[str, str]:
    """The id of the choice that fits each button best, by button id, where one does.

    A button entity or command with the same name fits best, because it is what the device's own
    remote does. One with another name for the same thing comes after the media player: "Play-Pause"
    for Play also pauses.
    """
    preferred = frozenset(preferred)
    found: dict[str, str] = {}
    for button in buttons:
        keys = sorted(button_keys(button))
        others = [name for key in keys for name in _OTHER_NAMES.get(key, ())]
        choice = (
            _named(offer, keys)
            or _play(offer, keys, preferred)
            or _named(offer, others)
            or _with_two_names(offer, [*keys, *others])
        )
        if choice is not None:
            found[button.id] = choice
    return found
