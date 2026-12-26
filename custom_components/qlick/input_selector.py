"""InputSelector: selects an input on a media player, unless it is already selected.

What Qlick's "Select input" action does. Some equipment blanks the picture or shows a
menu when it is told to select the input it is already on, so the command is only sent
when it is needed, or when nobody can tell.

It keeps nothing: the media player is asked each time.
"""

from __future__ import annotations

from typing import Any, Protocol


class MediaAdapter(Protocol):
    def current_input(self, player: str) -> str | None:
        """The input a media player reports. None if it is not known, or only assumed."""

    async def select_input(self, player: str, name: str, context: Any) -> None:
        """Tell a media player to select an input."""


class InputSelector:
    def __init__(self, media: MediaAdapter) -> None:
        self._media = media

    async def select(self, player: str, name: str, context: Any = None) -> None:
        if self._media.current_input(player) != name:
            await self._media.select_input(player, name, context)
