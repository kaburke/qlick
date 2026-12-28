"""Qlick: the integration instance, and the composition root.

It builds the objects, wires them together and owns their lifecycle. It is built
once, when Home Assistant sets the integration up, and each config entry (one per
remote) then registers its QlickRemote with it and removes it again on unload.

Plain Python: nothing here imports Home Assistant. The Home Assistant side
(config entries, the device, the sidebar panel, the websocket commands) lives in
`__init__.py`, `config_flow.py`, `websocket_api.py` and the `ha` package.
"""

from __future__ import annotations

from .action_suggester import ActionSuggester, OfferAdapter
from .configurator import Configurator
from .coordinator import Coordinator
from .definition import RemoteDefinition
from .errors import ConfigError
from .executor import ActionAdapter, Executor
from .health_check import QlickRemoteHealthCheck, ReferenceAdapter
from .input_selector import InputSelector, MediaAdapter
from .listener import Listener, TriggerAdapter
from .persistence import Persistence
from .qlick_remote import QlickRemote
from .tracker import DeviceTracker, PowerAdapter
from .trigger_importer import TriggerImporter, TriggerSource


class Qlick:
    def __init__(
        self,
        *,
        actions: ActionAdapter,
        triggers: TriggerAdapter,
        references: ReferenceAdapter,
        trigger_source: TriggerSource,
        offers: OfferAdapter,
        power: PowerAdapter,
        media: MediaAdapter,
        persistence: Persistence,
        definitions: dict[str, RemoteDefinition],
    ) -> None:
        self.definitions = definitions
        self.persistence = persistence
        self.executor = Executor(actions)
        self.devices = DeviceTracker(power)
        self.coordinator = Coordinator(self.executor, self.devices, persistence)
        self.listener = Listener(triggers, self.coordinator)
        self.configurator = Configurator(self.listener, self.executor, persistence)
        self.trigger_importer = TriggerImporter(trigger_source, self.configurator)
        self.action_suggester = ActionSuggester(offers, self.configurator)
        self.health_check = QlickRemoteHealthCheck(
            references, self.listener, self.executor, self.configurator
        )
        self.input_selector = InputSelector(media)
        self._remotes: dict[str, QlickRemote] = {}

    async def async_load(self) -> None:
        """Read what was saved."""
        await self.persistence.async_load()

    # -- remotes come and go with their config entries ------------------------------

    async def async_add_remote(self, remote_id: str, model: str) -> QlickRemote:
        """Build a QlickRemote from its model and saved configuration, and make it live."""
        definition = self.definitions.get(model)
        if definition is None:
            raise ConfigError(f"Qlick has no remote model called {model}.")
        if remote_id in self._remotes:
            await self.async_remove_remote(remote_id)
        remote = QlickRemote(remote_id, definition, self.persistence.get(remote_id))
        self._remotes[remote_id] = remote
        if (current := remote.current_activity) is not None:
            self.devices.restore(remote_id, current.device_ids)
        await self.configurator.activate(remote)
        return remote

    async def async_remove_remote(self, remote_id: str) -> None:
        """Stop a remote, and any switch in progress. Its saved configuration stays."""
        remote = self._remotes.pop(remote_id, None)
        self.listener.unregister(remote_id)  # first, so no press starts another switch
        if remote is not None:
            await self.coordinator.cancel(remote)
        await self.configurator.deactivate(remote_id)
        self.devices.release(remote_id)

    async def async_delete_remote_data(self, remote_id: str) -> None:
        """Delete a remote's saved configuration, once its entry is gone."""
        await self.persistence.async_delete(remote_id)

    def remote(self, remote_id: str) -> QlickRemote | None:
        return self._remotes.get(remote_id)

    def remote_ids(self) -> list[str]:
        return list(self._remotes)

    async def async_stop(self) -> None:
        for remote_id in list(self._remotes):
            await self.async_remove_remote(remote_id)
        await self.executor.close()
        await self.persistence.async_flush()
