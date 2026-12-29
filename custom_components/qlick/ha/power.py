"""Reading whether a device is on."""

from __future__ import annotations

from typing import Any

from ..const import OFF_STATES, UNKNOWN_STATES


class HaPower:
    """The DeviceTracker's PowerAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass
        # The entities that said "off" at least once, since Home Assistant started.
        self._seen_off: set[str] = set()

    def is_on(self, device: str) -> bool | None:
        """Whether an entity is on. None if it does not know.

        An entity with `assumed_state` says that it only guesses. Most of these still keep
        track, and some even know: Android TV Remote's media player gets its state from the
        device. But some infrared ones always say "on". What tells them apart is that those
        never say "off". So "off" is believed, and "on" only from an entity that said "off"
        before.
        """
        state = self._hass.states.get(device)
        if state is None or state.state in UNKNOWN_STATES:
            return None
        if state.state in OFF_STATES:
            self._seen_off.add(device)
            return False
        if state.attributes.get("assumed_state") and device not in self._seen_off:
            return None
        return True
