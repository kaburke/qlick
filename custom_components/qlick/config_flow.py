"""Config flow for Qlick: adding a remote.

Each remote is its own config entry. Adding one asks for its model and a name.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector

from .const import DOMAIN
from .definition import load_definitions
from pathlib import Path

REMOTES_DIR = Path(__file__).parent / "remotes"


class QlickConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle adding a remote."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        # Home Assistant can start this flow before async_setup has run (for the
        # first remote there is no entry yet), so read the model files directly.
        qlick = self.hass.data.get(DOMAIN)
        if qlick is not None:
            found = qlick.definitions
        else:
            found = await self.hass.async_add_executor_job(load_definitions, REMOTES_DIR)
        definitions = list(found.values())
        if not definitions:
            return self.async_abort(reason="no_models")

        errors: dict[str, str] = {}
        if user_input is not None:
            name = " ".join(str(user_input.get("name", "")).split())
            if not name:
                errors["name"] = "name_required"
            else:
                return self.async_create_entry(
                    title=name, data={"model": user_input["model"]}
                )

        chosen = (user_input or {}).get("model", definitions[0].id)
        schema = vol.Schema(
            {
                vol.Required("model", default=chosen): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=d.id, label=d.name)
                            for d in definitions
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    "name", default=(user_input or {}).get("name", "")
                ): selector.TextSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
