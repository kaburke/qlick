"""Persistence: saves and loads the remotes' configuration.

One file (Home Assistant's `Store`, kept in `.storage/`) holds a section per
remote, keyed by the remote's id (its config entry id). Home Assistant never
touches this file, so removing a remote must delete its section here.

The store is passed in, so this class needs no Home Assistant code to be tested.
Anything with `async_load`, `async_delay_save` and `async_save` works.

    {"version": 2, "remotes": {"<remote id>": <that remote's configuration>}}
"""

from __future__ import annotations

import copy
import logging
from typing import Any, Protocol

from .const import SAVE_DELAY, STORAGE_VERSION
from .errors import ConfigError

_LOGGER = logging.getLogger(__name__)


class StoreLike(Protocol):
    async def async_load(self) -> Any: ...
    def async_delay_save(self, data_func: Any, delay: float = 0) -> None: ...
    async def async_save(self, data: Any) -> None: ...


def migrate(old_version: int, data: dict[str, Any]) -> dict[str, Any]:
    """Bring stored data from an older version up to the current one.

    Each change to the stored shape adds a step here and a test that loads a sample.

    Version 1: bindings, and mappings with only the global scope.
    Version 2: each remote also has a list of activities.
    """
    if old_version > STORAGE_VERSION:
        raise ConfigError(
            f"The saved Qlick data is version {old_version}, but this Qlick only "
            f"understands up to version {STORAGE_VERSION}. Update Qlick."
        )
    if old_version < 2:
        remotes = data.get("remotes")
        for remote in remotes.values() if isinstance(remotes, dict) else ():
            if isinstance(remote, dict):
                remote.setdefault("activities", [])
                remote["version"] = 2
        data["version"] = 2
    return data


class Persistence:
    def __init__(self, store: StoreLike) -> None:
        self._store = store
        self._remotes: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        remotes = stored.get("remotes") if isinstance(stored, dict) else None
        if not isinstance(remotes, dict):
            remotes = {}
        self._remotes = {
            str(k): v for k, v in (remotes or {}).items() if isinstance(v, dict)
        }

    def remote_ids(self) -> list[str]:
        return list(self._remotes)

    def get(self, remote_id: str) -> dict[str, Any] | None:
        """A copy of one remote's saved configuration, or None."""
        found = self._remotes.get(remote_id)
        return copy.deepcopy(found) if found is not None else None

    def save(self, remote_id: str, config: dict[str, Any]) -> None:
        """Keep one remote's configuration and schedule a write."""
        self._remotes[remote_id] = copy.deepcopy(config)
        self._store.async_delay_save(self._snapshot, SAVE_DELAY)

    async def async_delete(self, remote_id: str) -> None:
        """Forget one remote's configuration and write straight away."""
        if self._remotes.pop(remote_id, None) is not None:
            await self._store.async_save(self._snapshot())

    async def async_flush(self) -> None:
        await self._store.async_save(self._snapshot())

    def _snapshot(self) -> dict[str, Any]:
        return {"version": STORAGE_VERSION, "remotes": copy.deepcopy(self._remotes)}
