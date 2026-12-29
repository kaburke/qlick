"""Mapping: what one button of a remote does.

An interface with two implementations. A SwitchMapping switches to an activity or to
Off, whatever the current activity, or starts the current one again, which is Help, however the
button is used. An ActionMapping has action lists for each gesture (see GESTURES in const.py),
one per activity and a global one, and does nothing in Off. A button has one mapping or none.

A mapping belongs to its QlickRemote, which is the only one that uses this interface.
A mapping never changes: a method that alters it returns the mapping to use instead,
or None when nothing is left of it. So the QlickRemote can check a change without
making it. Whether a button or an activity exists is for the QlickRemote to check.

Saved form: {"switch": <activity id, null for Off, or "@current" for Help>} or
{"actions": {<gesture>: {<"global" or activity id>: [<action>, ...]}}}.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, NamedTuple

from .const import GESTURES, GLOBAL, PRESS
from .errors import ConfigError

ActionList = list[dict[str, Any]]
ActionLists = dict[str, dict[str, ActionList]]  # by gesture, and then by scope

# The target of a Help button: whatever the remote is in when it is pressed. No activity id
# has an "@".
CURRENT = "@current"


class ResolvedActions(NamedTuple):
    """A press that runs an action list: where it came from and the list. The gesture is not
    the one that was used if that one has no actions."""

    gesture: str
    scope: str
    actions: ActionList


class ResolvedSwitch(NamedTuple):
    """A press that switches to an activity, to None, which is Off, or to CURRENT."""

    target: str | None


Resolved = ResolvedActions | ResolvedSwitch


def is_step_list(value: Any) -> bool:
    """Whether a value has the shape of an action list or a trigger list."""
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


class Mapping(ABC):
    @abstractmethod
    def resolve(self, current: str | None, gesture: str = PRESS) -> Resolved | None:
        """What a gesture does while `current` is the current activity (None is Off)."""

    @abstractmethod
    def with_actions(self, scope: str, actions: dict[str, ActionList]) -> Mapping | None:
        """This mapping with other action lists in one scope, for the gestures that are given.
        An empty list clears one."""

    @abstractmethod
    def without_switch(self) -> Mapping | None:
        """What is left when the button stops being a switch button."""

    @abstractmethod
    def without_activity(self, activity_id: str) -> Mapping | None:
        """What is left when an activity is deleted."""

    @abstractmethod
    def action_lists(self) -> ActionLists:
        """A copy of the action lists it runs, by gesture and scope."""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """The saved form, which the setup panel also receives."""


@dataclass(frozen=True)
class SwitchMapping(Mapping):
    target: str | None

    def resolve(self, current: str | None, gesture: str = PRESS) -> Resolved | None:
        return ResolvedSwitch(self.target)

    def with_actions(self, scope: str, actions: dict[str, ActionList]) -> Mapping | None:
        raise ConfigError(
            "That button switches activity, so it runs no actions. "
            "Remove it in the Activities tab first."
        )

    def without_switch(self) -> Mapping | None:
        return None

    def without_activity(self, activity_id: str) -> Mapping | None:
        return None if self.target == activity_id else self

    def action_lists(self) -> ActionLists:
        return {}

    def to_dict(self) -> dict[str, Any]:
        return {"switch": self.target}


@dataclass(frozen=True)
class ActionMapping(Mapping):
    actions: ActionLists

    def resolve(self, current: str | None, gesture: str = PRESS) -> Resolved | None:
        """The gesture's own actions come first, in the activity and then the global ones. So
        a global hold also works in an activity that has actions of its own for a press."""
        if current is None:
            return None
        wanted: str | None = gesture
        while wanted is not None:
            lists = self.actions.get(wanted, {})
            for scope in (current, GLOBAL):
                if found := lists.get(scope):
                    return ResolvedActions(wanted, scope, copy.deepcopy(found))
            wanted = GESTURES[wanted]
        return None

    def with_actions(self, scope: str, actions: dict[str, ActionList]) -> Mapping | None:
        changed = {
            gesture: {**self.actions.get(gesture, {}), scope: copy.deepcopy(wanted)}
            for gesture, wanted in actions.items()
        }
        return _action_mapping({**self.actions, **changed})

    def without_switch(self) -> Mapping | None:
        return self

    def without_activity(self, activity_id: str) -> Mapping | None:
        return _action_mapping(
            {
                gesture: {scope: a for scope, a in lists.items() if scope != activity_id}
                for gesture, lists in self.actions.items()
            }
        )

    def action_lists(self) -> ActionLists:
        return copy.deepcopy(self.actions)

    def to_dict(self) -> dict[str, Any]:
        return {"actions": self.action_lists()}


def _action_mapping(actions: ActionLists) -> ActionMapping | None:
    """A mapping without what is empty. None if nothing is left."""
    kept = {gesture: {s: a for s, a in lists.items() if a} for gesture, lists in actions.items()}
    kept = {gesture: lists for gesture, lists in kept.items() if lists}
    return ActionMapping(kept) if kept else None


def parse_mapping(data: Any, activity_ids: Collection[str]) -> Mapping | None:
    """Read a saved mapping, keeping what can be used. None if nothing can."""
    if not isinstance(data, dict):
        return None
    if "switch" in data:
        target = data["switch"]
        known = target in (None, CURRENT) or (isinstance(target, str) and target in activity_ids)
        return SwitchMapping(target) if known else None
    saved = data.get("actions")
    if not isinstance(saved, dict):
        return None
    return _action_mapping(
        {
            gesture: {
                scope: copy.deepcopy(actions)
                for scope, actions in lists.items()
                if (scope == GLOBAL or scope in activity_ids) and is_step_list(actions)
            }
            for gesture, lists in saved.items()
            if gesture in GESTURES and isinstance(lists, dict)
        }
    )
