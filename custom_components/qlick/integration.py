"""Qlick: the integration instance, and the composition root.

It builds the objects, wires them together and owns their lifecycle. It is built
once, when Home Assistant sets the integration up, and each config entry (one per
remote) then registers its Remote with it and removes it again on unload.

Plain Python: nothing here imports Home Assistant. The Home Assistant side
(config entries, the device, the sidebar panel, the websocket commands) lives in
`__init__.py`, `config_flow.py`, `ha_adapter.py` and `websocket_api.py`.
"""

from __future__ import annotations

import logging
from typing import Any

from .configurator import Configurator
from .coordinator import Coordinator
from .definition import RemoteDefinition
from .errors import ConfigError
from . import hair_import
from .executor import ActionAdapter, Executor, owner_for
from .problems import make_problem
from .listener import Listener, TriggerAdapter
from .persistence import Persistence
from .remote import Remote

_LOGGER = logging.getLogger(__name__)


class Qlick:
    def __init__(
        self,
        adapter: ActionAdapter | TriggerAdapter | Any,
        persistence: Persistence,
        definitions: dict[str, RemoteDefinition],
    ) -> None:
        self._adapter = adapter
        self.definitions = definitions
        self.persistence = persistence
        self.executor = Executor(adapter)
        self.coordinator = Coordinator(self.executor)
        self.listener = Listener(adapter, self.coordinator)
        self.configurator = Configurator(self.listener, self.executor, persistence)
        self._remotes: dict[str, Remote] = {}

    async def async_load(self) -> None:
        """Read the saved configuration."""
        await self.persistence.async_load()

    # -- remotes come and go with their config entries ------------------------------

    async def async_add_remote(self, remote_id: str, model: str) -> Remote:
        """Build a Remote from its model and saved configuration, and make it live."""
        definition = self.definitions.get(model)
        if definition is None:
            raise ConfigError(f"Qlick has no remote model called {model}.")
        if remote_id in self._remotes:
            await self.async_remove_remote(remote_id)
        remote = Remote(remote_id, definition, self.persistence.get(remote_id))
        self._remotes[remote_id] = remote
        await self.configurator.activate(remote)
        return remote

    async def async_remove_remote(self, remote_id: str) -> None:
        """Stop a remote. Its saved configuration stays."""
        self._remotes.pop(remote_id, None)
        await self.configurator.deactivate(remote_id)

    async def async_delete_remote_data(self, remote_id: str) -> None:
        """Delete a remote's saved configuration, once its entry is gone."""
        await self.persistence.async_delete(remote_id)

    def remote(self, remote_id: str) -> Remote | None:
        return self._remotes.get(remote_id)

    def remote_ids(self) -> list[str]:
        return list(self._remotes)

    async def async_stop(self) -> None:
        for remote_id in list(self._remotes):
            await self.async_remove_remote(remote_id)
        await self.executor.close()
        await self.persistence.async_flush()

    # -- importing triggers from HAIR -------------------------------------------------

    def hair_remotes(self) -> list[dict[str, Any]]:
        """HAIR's remotes with their triggers, or [] when HAIR is not there."""
        finder = getattr(self._adapter, "hair_remotes", None)
        return finder() if finder is not None else []

    def _hair_remote(self, hair_id: str) -> dict[str, Any]:
        for found in self.hair_remotes():
            if found["id"] == hair_id:
                return found
        raise ConfigError("HAIR has no such remote.")

    def hair_proposal(self, remote_id: str, hair_id: str) -> dict[str, str]:
        """Which HAIR trigger (entity id) goes with which button, by name."""
        remote = self._remotes[remote_id]
        return hair_import.propose(
            remote.definition, self._hair_remote(hair_id)["triggers"]
        )

    async def async_hair_import(
        self, remote_id: str, hair_id: str, picks: dict[str, str]
    ) -> dict[str, str]:
        """Bind each picked button to its HAIR trigger. Returns {button: error}.

        Each button is applied on its own, so one refused trigger does not stop
        the others.
        """
        remote = self._remotes[remote_id]
        allowed = {t["entity_id"] for t in self._hair_remote(hair_id)["triggers"]}
        failed: dict[str, str] = {}
        for button, entity_id in picks.items():
            if not entity_id:
                continue
            try:
                if entity_id not in allowed:
                    raise ConfigError("That is not a trigger of this HAIR remote.")
                await self.configurator.set_binding(
                    remote, button, [hair_import.trigger_config(entity_id)]
                )
            except ConfigError as err:
                failed[button] = err.message
        return failed

    # -- what the setup panel shows ---------------------------------------------------

    def _live_problems(self, remote: Remote) -> list[dict[str, Any]]:
        """Problems that can appear after saving, such as a trigger on a deleted entity.

        Each saved trigger and action is asked, through Home Assistant's own extraction,
        what it refers to, and each of those is looked up.
        """
        found: list[dict[str, Any]] = []
        triggers_check = getattr(self._adapter, "missing_in_triggers", None)
        script_check = getattr(self._adapter, "missing_in_script", None)
        if triggers_check is not None:
            for button in remote.bindings():
                validated = self.listener.validated(remote.id, button)
                for category in (triggers_check(validated) if validated else []):
                    found.append(make_problem(f"bindings.{button}", category))
        if script_check is not None:
            for scope, buttons in remote.mappings().items():
                for button in buttons:
                    script = self.executor.script(owner_for(remote.id, scope, button))
                    for category in (script_check(script) if script is not None else []):
                        found.append(make_problem(f"mappings.{scope}.{button}", category))
        return found

    def payload(self, remote_id: str, name: str) -> dict[str, Any]:
        remote = self._remotes[remote_id]
        problems = self.configurator.problems(remote_id)
        known = {(p["where"], p["category"]) for p in problems}
        problems += [
            p for p in self._live_problems(remote) if (p["where"], p["category"]) not in known
        ]
        return {
            "id": remote.id,
            "name": name,
            "remote": remote.definition.to_payload(),
            "bindings": remote.bindings(),
            "mappings": remote.mappings(),
            "problems": problems,
        }
