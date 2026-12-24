"""QlickRemote: one remote's buttons, trigger bindings, activities and mappings.

The domain model of one remote: its activities, mappings and bindings are changed only
through it, and it enforces the rules between them. It does no I/O. It does not
register triggers, run actions or save anything; other objects do that.

It is also the only source of the current activity, and keeps the last one used. The
`remote` entity subscribes to it and shows them.

Saved form (one per remote):

    {
      "version": 3,
      "activities": [{"id": "watch_tv", "name": "Watch TV"}, ...],
      "bindings": {"vol_up": [<trigger in the editor's format>, ...]},
      "mappings": {"vol_up": {"actions": {"global": [<action>, ...]}},
                   "tv": {"switch": "watch_tv"}},
      "state": {"current_activity": "watch_tv", "last_activity": "watch_tv"}
    }

"state" is not configuration: it changes when the remote is used. A current_activity
of null is Off.

What a button does is a Mapping (see `mapping.py`), at most one per button.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from typing import Any

from .activity import Activity, clean_name, new_id, parse_activities
from .const import GLOBAL, STORAGE_VERSION
from .definition import RemoteDefinition
from .errors import ConfigError
from .mapping import (
    ActionList,
    ActionMapping,
    Mapping,
    Resolved,
    SwitchMapping,
    is_step_list,
    parse_mapping,
)

# The panel lists these beside the activities, so no activity may be called the same.
RESERVED_NAMES = ("off", "global")

_LOGGER = logging.getLogger(__name__)


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    """One part of the saved data, or {} if it is missing or malformed."""
    found = data.get(key)
    return found if isinstance(found, dict) else {}


class QlickRemote:
    """One remote built from a RemoteDefinition."""

    def __init__(
        self,
        remote_id: str,
        definition: RemoteDefinition,
        saved: dict[str, Any] | None = None,
    ) -> None:
        """Start from the saved form, leaving out whatever in it cannot be used."""
        saved = saved if isinstance(saved, dict) else {}
        self._id = remote_id
        self._definition = definition
        self._activities: list[Activity] = parse_activities(saved.get("activities"))
        self._bindings: dict[str, list[dict[str, Any]]] = {
            str(button): copy.deepcopy(triggers)
            for button, triggers in _section(saved, "bindings").items()
            if triggers and is_step_list(triggers)
        }
        ids = {a.id for a in self._activities}
        self._mappings: dict[str, Mapping] = {
            str(button): mapping
            for button, data in _section(saved, "mappings").items()
            if (mapping := parse_mapping(data, ids)) is not None
        }
        state = _section(saved, "state")
        current = self.activity(state.get("current_activity"))
        last = self.activity(state.get("last_activity"))
        self._current: str | None = current.id if current is not None else None
        self._last: str | None = last.id if last is not None else self._current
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

    def mappings(self) -> dict[str, dict[str, Any]]:
        """The saved form of each mapping, keyed by button id."""
        return {button: mapping.to_dict() for button, mapping in self._mappings.items()}

    def action_lists(self) -> dict[str, dict[str, ActionList]]:
        """A copy of every action list, keyed by button id and then scope."""
        found = {button: m.action_lists() for button, m in self._mappings.items()}
        return {button: lists for button, lists in found.items() if lists}

    def to_saved(self) -> dict[str, Any]:
        """The form to save."""
        current, last = self.current_activity, self.last_activity
        return {
            "version": STORAGE_VERSION,
            "activities": [a.to_dict() for a in self._activities],
            "bindings": self.bindings(),
            "mappings": self.mappings(),
            "state": {
                "current_activity": current.id if current is not None else None,
                "last_activity": last.id if last is not None else None,
            },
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
        self._publish()

    def subscribe(self, observer: Callable[[], None]) -> Callable[[], None]:
        """Call `observer` when the current activity or the list of activities changes.

        Returns a function that ends the subscription.
        """
        self._observers.append(observer)
        return lambda: self._observers.remove(observer)

    def _publish(self) -> None:
        """Tell every subscriber. One that fails must not undo or stop the change."""
        for observer in list(self._observers):
            try:
                observer()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("A subscriber of remote %s failed", self._id)

    # -- resolving a press -----------------------------------------------------

    def resolve(self, button: str) -> Resolved | None:
        """What a press of this button does now: run actions, switch, or None."""
        mapping = self._mappings.get(button)
        return mapping.resolve(self._current) if mapping is not None else None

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
        self._publish()
        return activity

    def check_rename_activity(self, activity_id: Any, name: Any) -> Activity:
        """The activity as it would be after the rename. Its id stays the same."""
        activity = self._check_activity(activity_id)
        return Activity(activity.id, self._check_activity_name(name, renaming=activity.id))

    def rename_activity(self, activity_id: Any, name: Any) -> None:
        renamed = self.check_rename_activity(activity_id, name)
        self._activities = [renamed if a.id == renamed.id else a for a in self._activities]
        self._publish()

    def check_delete_activity(self, activity_id: Any) -> Activity:
        """The current activity is refused: the remote has to switch to Off first."""
        activity = self._check_activity(activity_id)
        if activity.id == self._current:
            raise ConfigError("That activity is running. Switch to Off first.")
        return activity

    def delete_activity(self, activity_id: Any) -> None:
        """Delete an activity, its action lists and the switches to it."""
        activity = self.check_delete_activity(activity_id)
        self._activities = [a for a in self._activities if a.id != activity.id]
        for button, mapping in list(self._mappings.items()):
            self._replace(button, mapping.without_activity(activity.id))
        self._publish()

    def _check_button(self, button: Any) -> str:
        if not isinstance(button, str) or not self.has_button(button):
            raise ConfigError("That button is not on this remote.", str(button))
        return button

    def check_binding(self, button: Any, triggers: Any) -> list[dict[str, Any]]:
        button = self._check_button(button)
        path = f"bindings.{button}"
        if not is_step_list(triggers):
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

    def _replace(self, button: str, mapping: Mapping | None) -> None:
        if mapping is None:
            self._mappings.pop(button, None)
        else:
            self._mappings[button] = mapping

    def check_switch(self, button: Any, target: Any) -> None:
        self._check_button(button)
        if target is not None:
            self._check_activity(target)

    def set_switch(self, button: Any, target: Any) -> None:
        """Make a button switch to an activity, or to Off (None). Its actions go."""
        self.check_switch(button, target)
        self._replace(button, SwitchMapping(target))

    def clear_switch(self, button: Any) -> None:
        """Stop a button from switching. Does nothing if it is not a switch button."""
        mapping = self._mappings.get(self._check_button(button))
        if mapping is not None:
            self._replace(button, mapping.without_switch())

    def _with_actions(self, button: Any, actions: Any, scope: str) -> Mapping | None:
        button = self._check_button(button)
        self._check_scope(scope)
        if not is_step_list(actions):
            raise ConfigError("Actions must be a list of steps.", f"mappings.{scope}.{button}")
        return self._mappings.get(button, ActionMapping({})).with_actions(scope, actions)

    def check_actions(self, button: Any, actions: Any, scope: str = GLOBAL) -> None:
        """A switch button is refused too: it runs no actions."""
        self._with_actions(button, actions, scope)

    def set_actions(self, button: Any, actions: Any, scope: str = GLOBAL) -> None:
        """Set what a button runs in one scope. An empty list clears it."""
        self._replace(button, self._with_actions(button, actions, scope))
