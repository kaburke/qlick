"""The trigger source for HAIR, read from Home Assistant's registries. HAIR is optional.

HAIR turns a physical remote's IR presses into Home Assistant `event` entities. Each
button that it learned has two, on the device of its HAIR remote:

- "<name> - Signal" fires as soon as a press is heard, once per press.
- "<name> - Button" (since HAIR 1.6.0) says whether the press was short or held, so it can
  only fire for a short one when the button is let go.

So the Signal is the press, and the Button adds the repeating while it is held. Only when
holding is to do something else, the Button is the press too: the Signal also fires at the
start of a hold.
"""

from __future__ import annotations

from typing import Any

from ..const import HAIR_DOMAIN, HOLD, PRESS
from ..trigger_import import Choice, SourceButton, SourceRemote

SIGNAL_SUFFIX = " - Signal"
# The Button's unique id is the Signal's with this after it. Names can be changed by the user.
BUTTON_ID_SUFFIX = "_button"
REPEAT_INTERVAL_MS = 50


def button_name(entity_name: str, device_name: str = "") -> str | None:
    """The HAIR button's name in an entity's name, or None if it is not a Signal entity.

    "Play - Signal" and "Onkyo Ctrl Remote Play - Signal" both give "Play".
    """
    name = (entity_name or "").strip()
    if not name.endswith(SIGNAL_SUFFIX):
        return None
    name = name[: -len(SIGNAL_SUFFIX)].strip()
    if device_name and name.startswith(device_name + " "):
        name = name[len(device_name) :].strip()
    return name or None


def source_button(name: str, signal: str, button: str | None) -> SourceButton:
    """A HAIR button, from the entity ids of its Signal and of its Button, if it has one."""
    heard = {"trigger": "state", "entity_id": signal}
    sets = {Choice.PRESS: {PRESS: [heard]}}
    if button is not None:
        target = {"target": {"entity_id": button}}
        held = {"trigger": "button.held", **target}
        repeating = {**held, "options": {"interval": {"milliseconds": REPEAT_INTERVAL_MS}}}
        sets[Choice.REPEAT] = {PRESS: [heard], HOLD: [repeating]}
        # HA's trigger editor adds these default options when it opens a trigger without them, and
        # the button would then show as unsaved.
        pressed = {"trigger": "button.pressed", **target, "options": {"press_count": "1"}}
        sets[Choice.HOLD] = {PRESS: [pressed], HOLD: [{**held, "options": {}}]}
    return SourceButton(signal, name, sets)


class HaHair:
    """Qlick's TriggerSource for HAIR. Nothing here calls HAIR's own code."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    def source_remotes(self) -> list[SourceRemote]:
        """HAIR's remotes. Empty when HAIR is not installed or has learned no buttons."""
        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er

        entities = [
            e
            for e in er.async_get(self._hass).entities.values()
            if e.platform == HAIR_DOMAIN and e.domain == "event" and e.disabled_by is None
        ]
        by_unique_id = {e.unique_id: e.entity_id for e in entities}
        devices = dr.async_get(self._hass)
        found: dict[str, tuple[str, list[SourceButton]]] = {}
        for entity in entities:
            device = devices.async_get(entity.device_id) if entity.device_id else None
            if device is None:
                continue
            device_name = device.name_by_user or device.name or ""
            raw = entity.name or entity.original_name
            if not raw:
                state = self._hass.states.get(entity.entity_id)
                raw = (state.attributes.get("friendly_name") if state else "") or ""
            name = button_name(raw, device_name)
            if name is None:
                continue
            held = by_unique_id.get(f"{entity.unique_id}{BUTTON_ID_SUFFIX}")
            _, buttons = found.setdefault(device.id, (device_name, []))
            buttons.append(source_button(name, entity.entity_id, held))
        return sorted(
            (
                SourceRemote(id_, name, tuple(sorted(buttons, key=lambda b: b.name.casefold())))
                for id_, (name, buttons) in found.items()
            ),
            key=lambda r: r.name.casefold(),
        )
