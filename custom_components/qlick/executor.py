"""Executor: runs action lists. The only place actions touch the outside world.

An action list is Home Assistant's own script format, so anything that works in
a script works here. The Executor never calls back into the Coordinator, which
is what keeps the call graph free of loops.

Each action list is run by a Script built from it. Building one means validating
the list with Home Assistant's own validator, which takes a moment, so the
Executor keeps the built script for each "owner" (the remote, scope and button
that the list belongs to) and rebuilds it only when the list changes. Scripts
run queued, so presses of one button run in the order tapped.

A switch is run as a list of steps instead. One that fails, or takes longer than its
time limit, does not stop the ones after it. A step that belongs to an owner, such as an
activity's startup actions, uses the script kept for it.

The adapter does the Home Assistant calls. It is passed in, so this class needs no
Home Assistant code to be tested.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

_LOGGER = logging.getLogger(__name__)


class ActionAdapter(Protocol):
    async def validate_actions(self, actions: list[dict[str, Any]]) -> list[Any]: ...
    def build_script(self, validated: list[Any], name: str) -> Any: ...
    async def run_script(
        self, script: Any, run_variables: dict[str, Any], context: Any
    ) -> None: ...
    async def unload_script(self, script: Any) -> None: ...


@dataclass(frozen=True, eq=False)
class Step:
    """One step of a switch: an action list, and how many seconds it may take.

    Two steps are never equal, so a step can be a key.
    """

    name: str
    actions: list[dict[str, Any]]
    owner: str | None = None
    time_limit: float | None = None


def owner_for(remote_id: str, scope: str, button: str) -> str:
    """The key that one mapping's built script is kept under."""
    return f"{remote_id}/{scope}/{button}"


def phase_owner_for(remote_id: str, activity_id: str, phase: str) -> str:
    """The key for an activity's startup or shutdown actions. No button id has an "@"."""
    return owner_for(remote_id, activity_id, f"@{phase}")


def _fingerprint(actions: list[dict[str, Any]]) -> str:
    return json.dumps(actions, sort_keys=True, default=str)


class Executor:
    def __init__(self, adapter: ActionAdapter) -> None:
        self._adapter = adapter
        self._scripts: dict[str, tuple[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def validate(self, owner: str, actions: list[dict[str, Any]]) -> None:
        """Check an action list and keep its script ready. Raises ConfigError.

        If the list is not valid, whatever script was kept before stays in place.
        """
        await self._ensure(owner, actions)

    async def run(
        self,
        owner: str,
        actions: list[dict[str, Any]],
        run_variables: dict[str, Any],
        context: Any = None,
    ) -> None:
        """Run an action list and wait until it has finished."""
        script = await self._ensure(owner, actions)
        await self._adapter.run_script(script, run_variables, context)

    async def run_steps(
        self, steps: Iterable[list[Step]], context: Any = None
    ) -> AsyncIterator[tuple[Step, bool]]:
        """Run steps in order, whatever happens to the others, and say which ones worked.

        The steps that are in one list run at the same time.
        """
        for together in steps:
            results = await asyncio.gather(*(self._run_step(step, context) for step in together))
            for step, worked in zip(together, results, strict=True):
                yield step, worked

    async def _run_step(self, step: Step, context: Any) -> bool:
        try:
            async with asyncio.timeout(step.time_limit):
                if step.owner is not None:
                    await self.run(step.owner, step.actions, {}, context)
                else:
                    await self._run_once(step, context)
        except TimeoutError:
            _LOGGER.warning("%s did not finish in time", step.name)
            return False
        except Exception as err:  # noqa: BLE001 - the next steps still have to run
            _LOGGER.warning("%s failed: %s", step.name, err)
            return False
        return True

    async def _run_once(self, step: Step, context: Any) -> None:
        validated = await self._adapter.validate_actions(step.actions)
        script = self._adapter.build_script(validated, f"Qlick {step.name}")
        try:
            await self._adapter.run_script(script, {}, context)
        finally:
            await self._adapter.unload_script(script)

    def script(self, owner: str) -> Any:
        """The script kept for an owner, or None."""
        entry = self._scripts.get(owner)
        return entry[1] if entry is not None else None

    async def discard(self, owner: str) -> None:
        """Drop the script kept for one owner."""
        entry = self._scripts.pop(owner, None)
        if entry is not None:
            await self._adapter.unload_script(entry[1])

    async def discard_scope(self, remote_id: str, scope: str) -> None:
        """Drop every script kept for one scope of a remote."""
        await self._discard_under(f"{remote_id}/{scope}/")

    async def discard_remote(self, remote_id: str) -> None:
        """Drop every script kept for one remote."""
        await self._discard_under(f"{remote_id}/")

    async def _discard_under(self, prefix: str) -> None:
        for owner in [o for o in self._scripts if o.startswith(prefix)]:
            await self.discard(owner)

    async def close(self) -> None:
        for owner in list(self._scripts):
            await self.discard(owner)

    async def _ensure(self, owner: str, actions: list[dict[str, Any]]) -> Any:
        fingerprint = _fingerprint(actions)
        cached = self._scripts.get(owner)
        if cached is not None and cached[0] == fingerprint:
            return cached[1]
        async with self._lock:
            cached = self._scripts.get(owner)
            if cached is not None and cached[0] == fingerprint:
                return cached[1]
            validated = await self._adapter.validate_actions(actions)
            script = self._adapter.build_script(validated, f"Qlick {owner}")
            self._scripts[owner] = (fingerprint, script)
            if cached is not None:
                await self._adapter.unload_script(cached[1])
            return script
