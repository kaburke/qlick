"""QlickRemote: one remote's buttons, trigger bindings, activities and mappings.

An object: it encapsulates a data structure (its configuration) together with the
methods that change it, and it owns that data's invariants. It does no I/O. It
does not register triggers, run actions or save anything; other objects do that.

It also owns the remote's state: the current activity, and the last one used. That is
not part of the configuration. The `remote` entity shows it and restores it.

Stored configuration (one per remote):

    {
      "version": 2,
      "activities": [{"id": "watch_tv", "name": "Watch TV"}, ...],
      "bindings": {"vol_up": [<trigger in the editor's format>, ...]},
      "mappings": {"global": {"vol_up": [<action>, ...],
                              "tv": {"switch": "watch_tv"}}}
    }

A mapping is either an action list or a switch, to an activity or, with
{"switch": null}, to Off: the state in which no activity is running. Its scope is "global" or the id of one of the remote's activities.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any, NamedTuple

from .activity import Activity, clean_name, new_id, parse_activities
from .const import GLOBAL, STORAGE_VERSION
from .definition import RemoteDefinition
from .errors import ConfigError

# The panel lists these beside the activities, so no activity may be called the same.
RESERVED_NAMES = ("off", "global")

CONFIG_VERSION = STORAGE_VERSION


class Resolved(NamedTuple):
    """What a press resolves to: the scope it came from and its action list."""

    scope: str
    actions: list[dict[str, Any]]


class ResolvedSwitch(NamedTuple):
    """What a press resolves to: the scope it came from and what to switch to."""

    scope: str
    target: str | None  # an activity id, or None for Off


# A mapping as it is stored: an action list, or {"switch": <activity id, or None for Off>}.
Mapping = list[dict[str, Any]] | dict[str, str | None]


def is_switch(mapping: Any) -> bool:
    """Whether a mapping is a switch, and not an action list."""
    if not isinstance(mapping, dict) or "switch" not in mapping:
        return False
    target = mapping["switch"]
    return target is None or (isinstance(target, str) and target != "")


def empty_config() -> dict[str, Any]:
    return {"version": CONFIG_VERSION, "activities": [], "bindings": {}, "mappings": {}}


def _is_step_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


def normalise_config(data: Any) -> dict[str, Any]:
    """Fill in anything missing from stored data, keeping everything usable in it."""
    cfg = empty_config()
    if not isinstance(data, dict):
        return cfg
    cfg["activities"] = [a.to_dict() for a in parse_activities(data.get("activities"))]
    scopes = {GLOBAL, *(a["id"] for a in cfg["activities"])}
    bindings = data.get("bindings")
    if isinstance(bindings, dict):
        cfg["bindings"] = {
            str(k): copy.deepcopy(v) for k, v in bindings.items() if _is_step_list(v) and v
        }
    mappings = data.get("mappings")
    if isinstance(mappings, dict):
        for scope, buttons in mappings.items():
            if scope not in scopes or not isinstance(buttons, dict):
                continue
            kept = {
                str(b): copy.deepcopy(a)
                for b, a in buttons.items()
                if (_is_step_list(a) and a) or is_switch(a)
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
        self._activities: list[Activity] = parse_activities(cfg["activities"])
        self._bindings: dict[str, list[dict[str, Any]]] = cfg["bindings"]
        self._mappings: dict[str, dict[str, Mapping]] = cfg["mappings"]
        self._current: str | None = None
        self._last: str | None = None
        self._observers: list[Callable[[], None]] = []

    # -- what it is ---------------------------------------------------------------

    @property
    def id(self) -> str:
        return self._id

    @property
    def definition(self) -> RemoteDefinition:
        return self._definition

    def has_button(self, button: str) -> bool:
        return button in self._definition.button_ids

    def activities(self) -> tuple[Activity, ...]:
        """The remote's activities, in order."""
        return tuple(self._activities)

    def activity(self, activity_id: Any) -> Activity | None:
        """The activity with this id, or None."""
        return next((a for a in self._activities if a.id == activity_id), None)

    def bindings(self) -> dict[str, list[dict[str, Any]]]:
        """A copy of the trigger bindings, keyed by button id."""
        return copy.deepcopy(self._bindings)

    def mappings(self) -> dict[str, dict[str, Mapping]]:
        """A copy of the mappings, keyed by scope and then button id."""
        return copy.deepcopy(self._mappings)

    def to_config(self) -> dict[str, Any]:
        """The configuration to save."""
        return {
            "version": CONFIG_VERSION,
            "activities": [a.to_dict() for a in self._activities],
            "bindings": self.bindings(),
            "mappings": self.mappings(),
        }

    # -- the current activity --------------------------------------------------------

    @property
    def current_activity(self) -> Activity | None:
        """The current activity. None means Off."""
        return self.activity(self._current)

    @property
    def last_activity(self) -> Activity | None:
        """The activity used most recently, which is the current one while on."""
        return self.activity(self._last)

    @property
    def default_activity(self) -> Activity | None:
        """What to start when no activity is named: the last used, else the first."""
        return self.last_activity or next(iter(self._activities), None)

    def find_activity(self, name_or_id: str) -> Activity | None:
        """The activity with this id or, if there is none, with this name."""
        return self.activity(name_or_id) or next(
            (a for a in self._activities if a.name == name_or_id), None
        )

    def activate(self, activity_id: str | None) -> None:
        """Make an activity current, or none, which is Off.

        The only way the current activity changes. The Coordinator calls it at the
        end of a switch.
        """
        if activity_id is not None:
            self._last = self._check_activity(activity_id).id
        self._current = activity_id
        self._changed()

    def restore(self, current: str | None, last: str | None) -> None:
        """Bring back the state from before a restart.

        An activity that is gone is ignored, and so is everything if the remote has
        already been switched on.
        """
        if self._current is not None:
            return
        if self.activity(last) is not None:
            self._last = last
        if self.activity(current) is not None:
            self.activate(current)

    def subscribe(self, observer: Callable[[], None]) -> Callable[[], None]:
        """Call `observer` when the current activity or the list of activities changes.

        Returns a function that ends the subscription.
        """
        self._observers.append(observer)
        return lambda: self._observers.remove(observer)

    def _changed(self) -> None:
        for observer in list(self._observers):
            observer()

    # -- resolving a press -----------------------------------------------------

    def resolve(self, button: str) -> Resolved | ResolvedSwitch | None:
        """Return the action list or the switch a press of this button means, or None.

        The current activity's mapping comes first, then the global one. A remote
        in Off runs no action lists: only a global switch works.
        """
        for scope in (self._current, GLOBAL):
            mapping = self._mappings.get(scope, {}).get(button) if scope else None
            if not mapping:
                continue
            if is_switch(mapping):
                return ResolvedSwitch(scope, mapping["switch"])
            if self._current is None:
                return None
            return Resolved(scope, copy.deepcopy(mapping))
        return None

    # -- changing the configuration ---------------------------------------------
    #
    # Each change has a check_ method that raises ConfigError and changes nothing,
    # and a set_ method that checks again and then commits. Callers that must do
    # something else first (attach triggers, build a script) call check_, do it,
    # and then call set_, which cannot fail.

    def _check_activity(self, activity_id: Any) -> Activity:
        activity = self.activity(activity_id)
        if activity is None:
            raise ConfigError("That activity does not exist.", str(activity_id))
        return activity

    def _check_activity_name(self, name: Any, renaming: str | None = None) -> str:
        """A usable name. It may not match another activity's name or id, because
        an activity can be asked for by either."""
        cleaned = clean_name(name)
        if not cleaned:
            raise ConfigError("An activity needs a name.")
        if cleaned.casefold() in RESERVED_NAMES:
            raise ConfigError(f"{cleaned} has its own meaning in Qlick. Choose another name.")
        for other in self._activities:
            if other.id != renaming and cleaned.casefold() in (other.name.casefold(), other.id):
                raise ConfigError(f"There is already an activity called {cleaned}.")
        return cleaned

    def check_add_activity(self, name: Any) -> Activity:
        """The activity that adding this name would create."""
        cleaned = self._check_activity_name(name)
        taken = [t for a in self._activities for t in (a.id, a.name)]
        return Activity(new_id(cleaned, taken), cleaned)

    def add_activity(self, name: Any) -> Activity:
        activity = self.check_add_activity(name)
        self._activities.append(activity)
        self._changed()
        return activity

    def check_rename_activity(self, activity_id: Any, name: Any) -> Activity:
        """The activity as it would be after the rename. Its id stays the same."""
        activity = self._check_activity(activity_id)
        return Activity(activity.id, self._check_activity_name(name, renaming=activity.id))

    def rename_activity(self, activity_id: Any, name: Any) -> None:
        renamed = self.check_rename_activity(activity_id, name)
        self._activities = [renamed if a.id == renamed.id else a for a in self._activities]
        self._changed()

    def check_delete_activity(self, activity_id: Any) -> Activity:
        """The current activity is refused: the remote has to switch to Off first."""
        activity = self._check_activity(activity_id)
        if activity.id == self._current:
            raise ConfigError("That activity is running. Switch to Off first.")
        return activity

    def delete_activity(self, activity_id: Any) -> None:
        """Delete an activity and its own mappings.

        A switch to it, from another scope, stays and is reported as a problem.
        """
        activity = self.check_delete_activity(activity_id)
        self._activities = [a for a in self._activities if a.id != activity.id]
        self._mappings.pop(activity.id, None)
        self._changed()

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

    def _check_scope(self, scope: Any) -> None:
        if scope != GLOBAL:
            self._check_activity(scope)

    def check_switch(self, button: Any, activity_id: Any, scope: str = GLOBAL) -> Mapping:
        """The mapping that makes a button switch to an activity, or to Off (None)."""
        self._check_button(button)
        self._check_scope(scope)
        if activity_id is not None:
            self._check_activity(activity_id)
        return {"switch": activity_id}

    def set_switch(self, button: Any, activity_id: Any, scope: str = GLOBAL) -> None:
        """Make a button switch to an activity, or to Off. Replaces any action list."""
        mapping = self.check_switch(button, activity_id, scope)
        self._mappings.setdefault(scope, {})[button] = mapping

    def check_mapping(
        self, button: Any, actions: Any, scope: str = GLOBAL
    ) -> list[dict[str, Any]]:
        button = self._check_button(button)
        path = f"mappings.{scope}.{button}"
        self._check_scope(scope)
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
