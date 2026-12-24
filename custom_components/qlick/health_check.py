"""QlickRemoteHealthCheck: what in a QlickRemote's saved configuration isn't working.

A query service. It is read-only and holds no state: it reports, and never changes or
refuses anything. Checking a change before it is saved is the Configurator's job.

It merges two sources: what the Configurator could not make live at startup, and what
the live triggers and scripts refer to that is not there any more.
"""

from __future__ import annotations

from typing import Any, Protocol

from .configurator import Configurator
from .executor import Executor, owner_for
from .listener import Listener
from .problems import make_problem
from .qlick_remote import QlickRemote, is_switch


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
        for scope, buttons in remote.mappings().items():
            for button, mapping in buttons.items():
                if is_switch(mapping):
                    target = mapping["switch"]
                    if target is not None and remote.activity(target) is None:
                        found.append(
                            make_problem(f"mappings.{scope}.{button}", "missing_activity")
                        )
                    continue
                script = self._executor.script(owner_for(remote.id, scope, button))
                if script is not None:
                    for category in self._references.missing_in_script(script):
                        found.append(make_problem(f"mappings.{scope}.{button}", category))
        return found
