"""Coordinator: the single entry point for button presses and activity switches.

It holds no state. It asks the QlickRemote what a press means and hands the result to
the Executor. Every way of pressing a button (a bound trigger, the `remote` entity)
ends up in `press`, and every way of changing the activity in `switch`, so they
cannot behave differently.
"""

from __future__ import annotations

import logging
from typing import Any

from .errors import ConfigError
from .executor import Executor, owner_for
from .mapping import ResolvedSwitch
from .persistence import Persistence
from .qlick_remote import QlickRemote

_LOGGER = logging.getLogger(__name__)


class Coordinator:
    def __init__(self, executor: Executor, persistence: Persistence) -> None:
        self._executor = executor
        self._persistence = persistence

    async def switch(self, remote: QlickRemote, target: str | None) -> None:
        """Switch a remote to an activity, or to None, which is Off.

        The last step saves the current activity. Switching to what is already current
        does nothing. Raises ConfigError if the
        activity does not exist.
        """
        current = remote.current_activity
        if target == (current.id if current is not None else None):
            return
        remote.activate(target)
        self._persistence.save(remote.id, remote.to_saved())

    async def press(
        self,
        remote: QlickRemote,
        button: str,
        source: str = "trigger",
        run_variables: dict[str, Any] | None = None,
        context: Any = None,
    ) -> dict[str, Any]:
        """Handle one press. Never raises: a failing action must not break triggers.

        Returns what happened: whether anything was mapped and whether it failed.
        """
        found = remote.resolve(button)
        if found is None:
            return {"mapped": False}
        if isinstance(found, ResolvedSwitch):
            return await self._press_switch(remote, button, found.target)
        variables = dict(run_variables or {})
        variables.update(
            qlick_remote=remote.id, qlick_button=button, qlick_source=source
        )
        owner = owner_for(remote.id, found.scope, button)
        try:
            await self._executor.run(owner, found.actions, variables, context)
        except ConfigError as err:
            # A mapping that cannot be built does nothing. It does not fall back to
            # another mapping, which could do something the person did not intend.
            _LOGGER.warning(
                "The %s action for %s could not be built, so nothing ran: %s",
                found.scope,
                button,
                err.message,
            )
            return {"mapped": True, "scope": found.scope, "error": True}
        except Exception:  # noqa: BLE001 - a bad action must not stop Qlick
            _LOGGER.exception("The %s action for %s failed", found.scope, button)
            return {"mapped": True, "scope": found.scope, "error": True}
        return {"mapped": True, "scope": found.scope}

    async def _press_switch(
        self, remote: QlickRemote, button: str, target: str | None
    ) -> dict[str, Any]:
        try:
            await self.switch(remote, target)
        except ConfigError as err:
            _LOGGER.warning("The switch for %s did nothing: %s", button, err)
            return {"mapped": True, "error": True}
        return {"mapped": True}
