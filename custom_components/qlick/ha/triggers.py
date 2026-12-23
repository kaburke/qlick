"""Validating triggers and attaching them."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from ..const import DOMAIN
from ..errors import ConfigError
from .errors import message_of

_LOGGER = logging.getLogger(__name__)


def normalise_triggers(triggers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn editor output into the form the trigger helper validates.

    The editor writes the user-facing form (`trigger: ...`). Automations pass it
    through cv.TRIGGER_SCHEMA first, and the helper then reads the internal
    `platform` key. We do the same. If the schema is missing, fall back to
    renaming the key by hand and let the helper judge.
    """
    from homeassistant.helpers import config_validation as cv

    schema = getattr(cv, "TRIGGER_SCHEMA", None)
    if schema is not None:
        try:
            return schema(triggers)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("cv.TRIGGER_SCHEMA rejected the triggers: %s", err)
            raise ConfigError(message_of(err)) from err
    fixed = []
    for item in triggers:
        item = dict(item)
        if "platform" not in item and "trigger" in item:
            item["platform"] = item.pop("trigger")
        fixed.append(item)
    return fixed


def _trigger_log(level: int, message: str, **kwargs: Any) -> None:
    """Receive log lines from Home Assistant's trigger machinery."""
    _LOGGER.log(level, "trigger: %s", message)


class HaTriggers:
    """The Listener's TriggerAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    async def validate_triggers(self, triggers: list[dict[str, Any]]) -> list[Any]:
        """Normalise and validate triggers. Raises ConfigError if they are not valid."""
        from homeassistant.helpers import trigger as trigger_helper

        normalised = normalise_triggers(triggers)
        try:
            return await trigger_helper.async_validate_trigger_config(
                self._hass, normalised
            )
        except ConfigError:
            raise
        except Exception as err:  # noqa: BLE001
            raise ConfigError(message_of(err)) from err

    async def attach_triggers(
        self, validated: list[Any], action: Callable[..., Any], name: str
    ) -> Callable[[], None]:
        """Attach validated triggers. Returns the function that detaches them."""
        from homeassistant.helpers import trigger as trigger_helper

        try:
            detach = await trigger_helper.async_initialize_triggers(
                self._hass, validated, action, DOMAIN, name, _trigger_log
            )
        except Exception as err:  # noqa: BLE001
            raise ConfigError(message_of(err)) from err
        if detach is None:
            raise ConfigError("Home Assistant did not attach the trigger.")
        return detach
