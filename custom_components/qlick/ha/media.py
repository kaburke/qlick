"""Reading and selecting the input of a media player."""

from __future__ import annotations

from typing import Any

from ..const import NOT_ON_STATES


class HaMedia:
    """The InputSelector's MediaAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    def current_input(self, player: str) -> str | None:
        """The input a media player reports. None if it is not known, or only assumed.

        One that is off cannot be on any input, whatever it still shows.
        """
        state = self._hass.states.get(player)
        if state is None or state.state in NOT_ON_STATES or state.attributes.get("assumed_state"):
            return None
        return state.attributes.get("source")

    async def select_input(self, player: str, name: str, context: Any) -> None:
        await self._hass.services.async_call(
            "media_player",
            "select_source",
            {"entity_id": player, "source": name},
            blocking=True,
            context=context,
        )
