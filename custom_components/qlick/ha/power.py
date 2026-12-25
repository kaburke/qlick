"""Reading whether a device is on."""

from __future__ import annotations

from typing import Any

_UNKNOWN = ("unavailable", "unknown")
_OFF = ("off", "standby")


class HaPower:
    """The DeviceTracker's PowerAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    def is_on(self, device: str) -> bool | None:
        """Whether an entity is on. None if it does not know.

        An entity with `assumed_state` only guesses. Some infrared ones always say "on".
        """
        state = self._hass.states.get(device)
        if state is None or state.state in _UNKNOWN or state.attributes.get("assumed_state"):
            return None
        return state.state not in _OFF
