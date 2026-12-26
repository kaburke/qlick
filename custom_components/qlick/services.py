"""The action Qlick adds to Home Assistant: "Select input".

It works in any automation or script, and in the action lists of a remote.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .input_selector import InputSelector

SELECT_INPUT = "select_input"
SELECT_INPUT_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_domain("media_player"),
        vol.Required("input"): cv.string,
    }
)


def async_register(hass: HomeAssistant, input_selector: InputSelector) -> None:
    async def select_input(call: ServiceCall) -> None:
        await input_selector.select(call.data["entity_id"], call.data["input"], call.context)

    hass.services.async_register(DOMAIN, SELECT_INPUT, select_input, schema=SELECT_INPUT_SCHEMA)
