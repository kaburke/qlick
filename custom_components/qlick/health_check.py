"""QlickRemoteHealthCheck: what in a QlickRemote's saved configuration isn't working.

A query service. It is read-only and holds no state: it reports, and never changes or
refuses anything. Checking a change before it is saved is the Configurator's job.

It merges what the Configurator could not make live at startup, what the live triggers
and scripts refer to that is not there any more, and settings that don't go together.
"""

from __future__ import annotations

from typing import Any, Protocol

from .configurator import Configurator
from .executor import Executor, owner_for, phase_owner_for
from .listener import Listener
from .problems import make_problem
from .qlick_remote import QlickRemote


def repeats(trigger: Any) -> bool:
    """Whether a trigger is a "Button held" that repeats. No other kind says that it does."""
    return (
        isinstance(trigger, dict)
        and trigger.get("trigger") == "button.held"
        and trigger.get("enabled") is not False
        and bool((trigger.get("options") or {}).get("interval"))
    )


def _repeating(remote: QlickRemote) -> list[tuple[str, str]]:
    """Every (button, gesture) with a trigger that repeats."""
    return [
        (button, gesture)
        for button, by_gesture in remote.bindings().items()
        for gesture, triggers in by_gesture.items()
        if any(repeats(t) for t in triggers)
    ]


class ReferenceAdapter(Protocol):
    def missing_in_triggers(self, validated: list[Any]) -> list[str]: ...
    def missing_in_script(self, script: Any) -> list[str]: ...


class QlickRemoteHealthCheck:
    def __init__(
        self,
        references: ReferenceAdapter,
        listener: Listener,
        executor: Executor,
        configurator: Configurator,
    ) -> None:
        self._references = references
        self._listener = listener
        self._executor = executor
        self._configurator = configurator

    def problems(self, remote: QlickRemote) -> list[dict[str, Any]]:
        """Every problem found, each one once (see problems.py)."""
        problems = self._configurator.problems(remote.id)
        known = {(p["where"], p["category"]) for p in problems}
        return problems + [
            p for p in self._missing(remote) if (p["where"], p["category"]) not in known
        ] + self._repeating_switches(remote)

    @staticmethod
    def repeating(remote: QlickRemote) -> list[str]:
        """The buttons that repeat while they are held."""
        return list(dict.fromkeys(button for button, _ in _repeating(remote)))

    def _repeating_switches(self, remote: QlickRemote) -> list[dict[str, Any]]:
        mappings = remote.mappings()
        return [
            make_problem(f"bindings.{button}.{gesture}", "repeats")
            for button, gesture in _repeating(remote)
            if "switch" in mappings.get(button, {})
        ]

    def _missing(self, remote: QlickRemote) -> list[dict[str, Any]]:
        """Problems that can appear after saving, such as a trigger on a deleted entity.

        Each saved trigger and action is asked, through Home Assistant's own extraction,
        what it refers to, and each of those is looked up.
        """
        found: list[dict[str, Any]] = []
        for button, by_gesture in remote.bindings().items():
            for gesture in by_gesture:
                validated = self._listener.validated(remote.id, button, gesture)
                if validated:
                    for category in self._references.missing_in_triggers(validated):
                        found.append(make_problem(f"bindings.{button}.{gesture}", category))
        owners = {
            f"mappings.{scope}.{button}.{gesture}": owner_for(remote.id, scope, button, gesture)
            for button, by_gesture in remote.action_lists().items()
            for gesture, lists in by_gesture.items()
            for scope in lists
        } | {
            f"activities.{activity.id}.{phase}": phase_owner_for(remote.id, activity.id, phase)
            for activity in remote.activities()
            for phase in activity.action_lists()
        }
        for where, owner in owners.items():
            script = self._executor.script(owner)
            if script is not None:
                for category in self._references.missing_in_script(script):
                    found.append(make_problem(where, category))
        return found
