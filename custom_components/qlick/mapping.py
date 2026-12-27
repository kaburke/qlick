"""Mapping: what one button of a remote does.

An interface with two implementations. A SwitchMapping switches to an activity or to
Off, whatever the current activity, or starts the current one again, which is Help. An ActionMapping runs an action list, one per
activity and a global one, and does nothing in Off. A button has one mapping or none.

A mapping belongs to its QlickRemote, which is the only one that uses this interface.
A mapping never changes: a method that alters it returns the mapping to use instead,
or None when nothing is left of it. So the QlickRemote can check a change without
making it. Whether a button or an activity exists is for the QlickRemote to check.

Saved form: {"switch": <activity id, null for Off, or "@current" for Help>} or
{"actions": {<"global" or activity id>: [<action>, ...]}}.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, NamedTuple

from .const import GLOBAL
from .errors import ConfigError

ActionList = list[dict[str, Any]]

# The target of a Help button: whatever the remote is in when it is pressed. No activity id
# has an "@".
CURRENT = "@current"


class ResolvedActions(NamedTuple):
    """A press that runs an action list: the scope it came from and the list."""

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
    def resolve(self, current: str | None) -> Resolved | None:
        """What a press does while `current` is the current activity (None is Off)."""

    @abstractmethod
    def with_actions(self, scope: str, actions: ActionList) -> Mapping | None:
        """This mapping with another action list in one scope. An empty list clears it."""

    @abstractmethod
    def without_switch(self) -> Mapping | None:
        """What is left when the button stops being a switch button."""

    @abstractmethod
    def without_activity(self, activity_id: str) -> Mapping | None:
        """What is left when an activity is deleted."""

    @abstractmethod
    def action_lists(self) -> dict[str, ActionList]:
        """A copy of the action lists it runs, by scope."""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """The saved form, which the setup panel also receives."""


@dataclass(frozen=True)
class SwitchMapping(Mapping):
    target: str | None

    def resolve(self, current: str | None) -> Resolved | None:
        return ResolvedSwitch(self.target)

    def with_actions(self, scope: str, actions: ActionList) -> Mapping | None:
        raise ConfigError(
            "That button switches activity, so it runs no actions. "
            "Remove it in the Activities tab first."
        )

    def without_switch(self) -> Mapping | None:
        return None

    def without_activity(self, activity_id: str) -> Mapping | None:
        return None if self.target == activity_id else self

    def action_lists(self) -> dict[str, ActionList]:
        return {}

    def to_dict(self) -> dict[str, Any]:
        return {"switch": self.target}


@dataclass(frozen=True)
class ActionMapping(Mapping):
    actions: dict[str, ActionList]

    def resolve(self, current: str | None) -> Resolved | None:
        if current is None:
            return None
        for scope in (current, GLOBAL):
            if found := self.actions.get(scope):
                return ResolvedActions(scope, copy.deepcopy(found))
        return None

    def with_actions(self, scope: str, actions: ActionList) -> Mapping | None:
        changed = {**self.actions, scope: copy.deepcopy(actions)}
        kept = {s: a for s, a in changed.items() if a}
        return ActionMapping(kept) if kept else None

    def without_switch(self) -> Mapping | None:
        return self

    def without_activity(self, activity_id: str) -> Mapping | None:
        return self.with_actions(activity_id, [])

    def action_lists(self) -> dict[str, ActionList]:
        return copy.deepcopy(self.actions)

    def to_dict(self) -> dict[str, Any]:
        return {"actions": self.action_lists()}


def parse_mapping(data: Any, activity_ids: Collection[str]) -> Mapping | None:
    """Read a saved mapping, keeping what can be used. None if nothing can."""
    if not isinstance(data, dict):
        return None
    if "switch" in data:
        target = data["switch"]
        known = target in (None, CURRENT) or (isinstance(target, str) and target in activity_ids)
        return SwitchMapping(target) if known else None
    lists = data.get("actions")
    if not isinstance(lists, dict):
        return None
    kept = {
        scope: copy.deepcopy(actions)
        for scope, actions in lists.items()
        if (scope == GLOBAL or scope in activity_ids) and actions and is_step_list(actions)
    }
    return ActionMapping(kept) if kept else None
