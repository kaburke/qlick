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

    class ServiceValidationError(Exception):
        pass

    _mod(
        "homeassistant.exceptions",
        ConfigEntryError=ConfigEntryError,
        ServiceValidationError=ServiceValidationError,
    )
    _mod("homeassistant.const", Platform=SimpleNamespace(REMOTE="remote"))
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

    _mod("homeassistant.helpers.device_registry", async_get=lambda hass: Registry(), devices=devices, DeviceInfo=dict)

    class EntityRegistry:
        @property
        def entities(self):
            return SimpleNamespace(values=lambda: list(getattr(sys.modules["homeassistant.helpers.entity_registry"], "known", [])))

    _mod("homeassistant.helpers.entity_registry", async_get=lambda hass: EntityRegistry())
    _mod("homeassistant.helpers.entity_platform", AddConfigEntryEntitiesCallback=object)

    # the remote entity: only what QlickRemoteEntity uses
    class RemoteEntity:
        _context = None

        async def async_added_to_hass(self):
            pass

        def async_on_remove(self, fn):
            self.__dict__.setdefault("on_remove", []).append(fn)

        def async_write_ha_state(self):
            self.__dict__.setdefault("written", []).append(self.current_activity)

    class RestoreEntity:
        saved = None

        async def async_get_last_extra_data(self):
            return self.saved

    class RestoredExtraData:
        def __init__(self, data):
            self.data = data

        def as_dict(self):
            return self.data

    _mod(
        "homeassistant.components.remote",
        ATTR_ACTIVITY="activity",
        ATTR_DELAY_SECS="delay_secs",
        ATTR_NUM_REPEATS="num_repeats",
        DEFAULT_DELAY_SECS=0.4,
        DEFAULT_NUM_REPEATS=1,
        RemoteEntity=RemoteEntity,
        RemoteEntityFeature=SimpleNamespace(ACTIVITY=4),
    )
    _mod(
        "homeassistant.helpers.restore_state",
        RestoreEntity=RestoreEntity,
        RestoredExtraData=RestoredExtraData,
    )


_install_stubs()
