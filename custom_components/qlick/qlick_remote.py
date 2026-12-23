"""QlickRemote: one remote's buttons, trigger bindings and mappings.

An object: it encapsulates a data structure (its configuration) together with the
methods that change it, and it owns that data's invariants. It does no I/O. It
does not register triggers, run actions or save anything; other objects do that.

Stored configuration (one per remote):

    {
      "version": 1,
      "bindings": {"vol_up": [<trigger in the editor's format>, ...]},
      "mappings": {"global": {"vol_up": [<action>, ...]}}
    }

Iteration 1 has only the "global" scope. Activities add more scopes later; the
stored shape already has room for them.
"""

from __future__ import annotations

import copy
from typing import Any, NamedTuple

from .const import GLOBAL
from .definition import RemoteDefinition
from .errors import ConfigError

CONFIG_VERSION = 1


class Resolved(NamedTuple):
    """What a press resolves to: the scope it came from and its action list."""

    scope: str
    actions: list[dict[str, Any]]


def empty_config() -> dict[str, Any]:
    return {"version": CONFIG_VERSION, "bindings": {}, "mappings": {}}


def _is_step_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


def normalise_config(data: Any) -> dict[str, Any]:
    """Fill in anything missing from stored data, keeping everything usable in it."""
    cfg = empty_config()
    if not isinstance(data, dict):
        return cfg
    bindings = data.get("bindings")
    if isinstance(bindings, dict):
        cfg["bindings"] = {
            str(k): copy.deepcopy(v) for k, v in bindings.items() if _is_step_list(v) and v
        }
    mappings = data.get("mappings")
    if isinstance(mappings, dict):
        for scope, buttons in mappings.items():
            if not isinstance(buttons, dict):
                continue
            kept = {
                str(b): copy.deepcopy(a)
                for b, a in buttons.items()
                if _is_step_list(a) and a
            }
            if kept:
                cfg["mappings"][str(scope)] = kept
    return cfg


class QlickRemote:
    """One remote built from a RemoteDefinition."""

    def __init__(
        self,
        remote_id: str,
        definition: RemoteDefinition,
        config: dict[str, Any] | None = None,
    ) -> None:
        cfg = normalise_config(config)
        self._id = remote_id
        self._definition = definition
        self._bindings: dict[str, list[dict[str, Any]]] = cfg["bindings"]
        self._mappings: dict[str, dict[str, list[dict[str, Any]]]] = cfg["mappings"]

    # -- what it is ---------------------------------------------------------------

    @property
    def id(self) -> str:
        return self._id

    @property
    def definition(self) -> RemoteDefinition:
        return self._definition

    def has_button(self, button: str) -> bool:
        return button in self._definition.button_ids

    def bindings(self) -> dict[str, list[dict[str, Any]]]:
        """A copy of the trigger bindings, keyed by button id."""
        return copy.deepcopy(self._bindings)

    def mappings(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        """A copy of the mappings, keyed by scope and then button id."""
        return copy.deepcopy(self._mappings)

    def to_config(self) -> dict[str, Any]:
        """The configuration to save."""
        return {
            "version": CONFIG_VERSION,
            "bindings": self.bindings(),
            "mappings": self.mappings(),
        }

    # -- resolving a press -----------------------------------------------------

    def resolve(self, button: str) -> Resolved | None:
        """Return the action list a press of this button runs, or None.

        Iteration 1 looks only at the global mapping.
        """
        actions = self._mappings.get(GLOBAL, {}).get(button)
        if actions:
            return Resolved(GLOBAL, copy.deepcopy(actions))
        return None

    # -- changing the configuration ---------------------------------------------
    #
    # Each change has a check_ method that raises ConfigError and changes nothing,
    # and a set_ method that checks again and then commits. Callers that must do
    # something else first (attach triggers, build a script) call check_, do it,
    # and then call set_, which cannot fail.

    def _check_button(self, button: Any) -> str:
        if not isinstance(button, str) or not self.has_button(button):
            raise ConfigError("That button is not on this remote.", str(button))
        return button

    def check_binding(self, button: Any, triggers: Any) -> list[dict[str, Any]]:
        button = self._check_button(button)
        path = f"bindings.{button}"
        if not _is_step_list(triggers):
            raise ConfigError("Triggers must be a list of triggers.", path)
        return copy.deepcopy(triggers)

    def set_binding(self, button: Any, triggers: Any) -> None:
        """Store the triggers for a button. An empty list removes the binding."""
        triggers = self.check_binding(button, triggers)
        if triggers:
            self._bindings[button] = triggers
        else:
            self._bindings.pop(button, None)

    def check_mapping(
        self, button: Any, actions: Any, scope: str = GLOBAL
    ) -> list[dict[str, Any]]:
        button = self._check_button(button)
        path = f"mappings.{scope}.{button}"
        if scope != GLOBAL:
            raise ConfigError("That activity does not exist.", scope)
        if not _is_step_list(actions):
            raise ConfigError("Actions must be a list of steps.", path)
        return copy.deepcopy(actions)

    def set_mapping(self, button: Any, actions: Any, scope: str = GLOBAL) -> None:
        """Store the actions for a button. An empty list clears the mapping."""
        actions = self.check_mapping(button, actions, scope)
        scoped = self._mappings.setdefault(scope, {})
        if actions:
            scoped[button] = actions
        else:
            scoped.pop(button, None)
            if not scoped:
                self._mappings.pop(scope, None)
