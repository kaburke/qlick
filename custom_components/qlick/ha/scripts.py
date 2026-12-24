"""Validating action lists, and building and running the Script for one."""

from __future__ import annotations

import inspect
import logging
from typing import Any

from ..const import DOMAIN, MAX_RUNS, SCRIPT_MODE
from ..errors import ConfigError
from .errors import message_of

_LOGGER = logging.getLogger(__name__)


class HaScripts:
    """The Executor's ActionAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    async def validate_actions(self, actions: list[dict[str, Any]]) -> list[Any]:
        """Check an action list the way Home Assistant does for a script.

        It takes two passes. The schema checks each step's fields and turns text
        into what a running script needs, such as templates and durations. The
        second pass checks what depends on the running system, such as devices.
        """
        from homeassistant.helpers import config_validation as cv
        from homeassistant.helpers.script import async_validate_actions_config

        try:
            return await async_validate_actions_config(
                self._hass, cv.SCRIPT_SCHEMA(actions)
            )
        except Exception as err:  # noqa: BLE001 - anything here means "not valid"
            raise ConfigError(message_of(err)) from err

    def build_script(self, validated: list[Any], name: str) -> Any:
        """Build a runner for an action list. It is not registered, so it is not listed."""
        from homeassistant.helpers.script import Script

        try:
            return Script(
                self._hass,
                validated,
                name,
                DOMAIN,
                script_mode=SCRIPT_MODE,
                max_runs=MAX_RUNS,
            )
        except Exception as err:  # noqa: BLE001
            raise ConfigError(message_of(err)) from err

    async def run_script(
        self, script: Any, run_variables: dict[str, Any], context: Any
    ) -> None:
        """Run a script and wait until it has finished."""
        await script.async_run(run_variables, context)

    async def unload_script(self, script: Any) -> None:
        """Discard a runner. Works whether Home Assistant makes this sync or async."""
        try:
            result = script.async_unload()
            if inspect.isawaitable(result):
                await result
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unloading a script failed")
