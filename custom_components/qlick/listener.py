"""Listener: registers each remote's trigger bindings with Home Assistant.

For every (remote, button) with a binding it registers the triggers through
Home Assistant's trigger helper, which does the matching. The callback it hands
over closes over (remote, button) and calls `coordinator.press`. The only thing
the Listener remembers is the handle that detaches each registration.

The adapter does the Home Assistant calls. It is passed in, so this class needs no
Home Assistant code to be tested.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol

from .coordinator import Coordinator
from .errors import ConfigError
from .qlick_remote import QlickRemote

_LOGGER = logging.getLogger(__name__)


_NOT_A_STATE = ("unavailable", "unknown")


def _state_of(value: Any) -> Any:
    """The state string of a State object (or of a dict, in tests); None if there is none."""
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get("state")
    return getattr(value, "state", None)


def not_a_press(variables: dict[str, Any]) -> bool:
    """True when a state trigger fired for something that is not a button press.

    A press is a change of an entity that exists and is working. These are not:
    the entity appearing (no previous state), becoming unavailable, coming back from
    unavailable (this is what restoring state at startup or after a reload looks
    like), or going to unknown or being removed. Other kinds of trigger pass.
    The first press ever (unknown to a timestamp) still counts.
    """
    trigger = variables.get("trigger")
    if not isinstance(trigger, dict) or trigger.get("platform") != "state":
        return False
    old, new = trigger.get("from_state"), trigger.get("to_state")
    if old is None or new is None:
        return True
    return _state_of(old) == "unavailable" or _state_of(new) in _NOT_A_STATE


class TriggerAdapter(Protocol):
    async def validate_triggers(self, triggers: list[dict[str, Any]]) -> list[Any]: ...
    async def attach_triggers(
        self, validated: list[Any], action: Callable[..., Any], name: str
    ) -> Callable[[], None]: ...


class Listener:
    def __init__(self, adapter: TriggerAdapter, coordinator: Coordinator) -> None:
        self._adapter = adapter
        self._coordinator = coordinator
        self._detach: dict[tuple[str, str], Callable[[], None]] = {}
        self._validated: dict[tuple[str, str], list[Any]] = {}

    async def register(self, remote: QlickRemote) -> dict[str, dict[str, str]]:
        """Register every binding a remote has.

        A binding that cannot be registered is skipped, so one bad trigger does
        not stop the others. Returns the skipped ones as
        {"bindings.<button>": {"category", "message"}}.
        """
        problems: dict[str, dict[str, str]] = {}
        for button, triggers in remote.bindings().items():
            where = f"bindings.{button}"
            if not remote.has_button(button):
                message = "That button is not on this remote."
                _LOGGER.warning("Skipping %s: %s", where, message)
                problems[where] = {"category": "not_on_remote", "message": message}
                continue
            try:
                await self.bind(remote, button, triggers)
            except ConfigError as err:
                _LOGGER.warning("Skipping %s: %s", where, err.message)
                problems[where] = {"category": "bad", "message": err.message}
        return problems

    def validated(self, remote_id: str, button: str) -> list[Any]:
        """The validated triggers registered for a button; [] if there are none."""
        return self._validated.get((remote_id, button), [])

    async def bind(self, remote: QlickRemote, button: str, triggers: list[dict[str, Any]]) -> None:
        """Replace the registration for one button. An empty list removes it.

        The new triggers are registered before the old ones are released, so if
        the new ones are refused (ConfigError) the old ones stay in place.
        """
        key = (remote.id, button)
        new, validated = await self._attach(remote, button, triggers) if triggers else (None, [])
        old = self._detach.pop(key, None)
        self._validated.pop(key, None)
        if new is not None:
            self._detach[key] = new
            self._validated[key] = validated
        if old is not None:
            self._release(old)

    def unregister(self, remote_id: str) -> None:
        """Release every registration a remote has."""
        for key in [k for k in self._detach if k[0] == remote_id]:
            self._release(self._detach.pop(key))
            self._validated.pop(key, None)

    # -- internals ---------------------------------------------------------------

    async def _attach(
        self, remote: QlickRemote, button: str, triggers: list[dict[str, Any]]
    ) -> tuple[Callable[[], None], list[Any]]:
        validated = await self._adapter.validate_triggers(triggers)
        detach = await self._adapter.attach_triggers(
            validated, self._make_action(remote, button), f"Qlick {remote.id} {button}"
        )
        return detach, validated

    def _make_action(self, remote: QlickRemote, button: str) -> Callable[..., Any]:
        async def _action(run_variables: Any, context: Any = None, *a: Any, **k: Any) -> None:
            variables = run_variables if isinstance(run_variables, dict) else {}
            if not_a_press(variables):
                _LOGGER.debug("Ignored a state change that is not a press (%s %s)", remote.id, button)
                return
            await self._coordinator.press(remote, button, "trigger", variables, context)

        return _action

    @staticmethod
    def _release(detach: Callable[[], None]) -> None:
        try:
            detach()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Detaching a trigger failed")
