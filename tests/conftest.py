"""Test setup.

Qlick's objects are plain Python and are tested directly, with fake adapters. The
files that talk to Home Assistant (`__init__`, `config_flow`, `websocket_api`, the
`ha` package) are tested against small stand-ins for the Home Assistant modules
they import. That checks our own logic and wiring. It cannot check Home
Assistant's real behavior, which the spike proved for scripts and triggers and
which iteration 1 checks on a real system for the rest.
"""

import sys
import types
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "custom_components"))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def _mod(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module
    parent, _, child = name.rpartition(".")
    if parent and parent in sys.modules:
        setattr(sys.modules[parent], child, module)
    return module


def _install_stubs():
    # voluptuous
    class Schema:
        def __init__(self, schema):
            self.schema = schema

    class Required:
        def __init__(self, key, default=None):
            self.key = key
            self.default = default

    _mod("voluptuous", Schema=Schema, Required=Required)

    _mod("homeassistant")
    _mod("homeassistant.components")

    # websocket api: decorators record what they were given
    def websocket_command(schema):
        def deco(fn):
            fn._schema = schema
            return fn

        return deco

    def require_admin(fn):
        fn._admin = True
        return fn

    registered = []
    _mod(
        "homeassistant.components.websocket_api",
        websocket_command=websocket_command,
        require_admin=require_admin,
        async_response=lambda fn: fn,
        async_register_command=lambda hass, fn: registered.append(fn),
    )
    sys.modules["homeassistant.components.websocket_api"].registered = registered

    class StaticPathConfig:
        def __init__(self, url, path, cache):
            self.args = (url, path, cache)

    _mod("homeassistant.components.http", StaticPathConfig=StaticPathConfig)

    panels = []

    async def async_register_panel(hass, **kwargs):
        panels.append(kwargs)

    _mod("homeassistant.components.panel_custom", async_register_panel=async_register_panel)
    sys.modules["homeassistant.components.panel_custom"].panels = panels

    # config entries
    class ConfigEntry:
        pass

    class ConfigFlow:
        def __init_subclass__(cls, domain=None, **kwargs):
            cls.domain = domain

        def async_abort(self, reason):
            return {"type": "abort", "reason": reason}

        def async_create_entry(self, title, data):
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(self, step_id, data_schema=None, errors=None):
            return {"type": "form", "step_id": step_id, "errors": errors or {}, "schema": data_schema}

    _mod("homeassistant.config_entries", ConfigEntry=ConfigEntry, ConfigFlow=ConfigFlow, ConfigFlowResult=dict)
    _mod("homeassistant.core", HomeAssistant=object)

    class ConfigEntryError(Exception):
        pass

    _mod("homeassistant.exceptions", ConfigEntryError=ConfigEntryError)
    _mod("homeassistant.helpers")
    _mod(
        "homeassistant.helpers.config_validation",
        config_entry_only_config_schema=lambda domain: ("schema", domain),
    )
    _mod("homeassistant.helpers.typing", ConfigType=dict)

    class SelectOptionDict(dict):
        def __init__(self, value, label):
            super().__init__(value=value, label=label)

    class SelectSelectorMode:
        DROPDOWN = "dropdown"

    _mod(
        "homeassistant.helpers.selector",
        SelectSelector=lambda config: ("select", config),
        SelectSelectorConfig=lambda **kw: kw,
        SelectOptionDict=SelectOptionDict,
        SelectSelectorMode=SelectSelectorMode,
        TextSelector=lambda: ("text",),
    )

    # storage
    class Store:
        def __init__(self, hass, version, key):
            self.version = version
            self.key = key

    _mod("homeassistant.helpers.storage", Store=Store)

    # device registry
    devices = []

    class Registry:
        def async_get_or_create(self, **kwargs):
            devices.append(kwargs)

        def async_get(self, device_id):
            return getattr(sys.modules["homeassistant.helpers.device_registry"], "known", {}).get(device_id)

    _mod("homeassistant.helpers.device_registry", async_get=lambda hass: Registry(), devices=devices)

    class EntityRegistry:
        @property
        def entities(self):
            return SimpleNamespace(values=lambda: list(getattr(sys.modules["homeassistant.helpers.entity_registry"], "known", [])))

    _mod("homeassistant.helpers.entity_registry", async_get=lambda hass: EntityRegistry())


_install_stubs()
