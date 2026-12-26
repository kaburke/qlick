"""QlickRemoteHealthCheck: what in a QlickRemote's saved configuration isn't working.

A query service. It is read-only and holds no state: it reports, and never changes or
refuses anything. Checking a change before it is saved is the Configurator's job.

It merges two sources: what the Configurator could not make live at startup, and what
the live triggers and scripts refer to that is not there any more.
"""

from __future__ import annotations

from typing import Any, Protocol

from .configurator import Configurator
from .executor import Executor, owner_for, phase_owner_for
from .listener import Listener
from .problems import make_problem
from .qlick_remote import QlickRemote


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
        ]

    def _missing(self, remote: QlickRemote) -> list[dict[str, Any]]:
        """Problems that can appear after saving, such as a trigger on a deleted entity.

        Each saved trigger and action is asked, through Home Assistant's own extraction,
        what it refers to, and each of those is looked up.
        """
        found: list[dict[str, Any]] = []
        for button in remote.bindings():
            validated = self._listener.validated(remote.id, button)
            if validated:
                for category in self._references.missing_in_triggers(validated):
                    found.append(make_problem(f"bindings.{button}", category))
        owners = {
            f"mappings.{scope}.{button}": owner_for(remote.id, scope, button)
            for button, lists in remote.action_lists().items()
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
