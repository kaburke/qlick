"""Validating action lists: both of Home Assistant's passes run, in order."""

import sys
import types

import pytest
from fakes import run

from qlick.errors import ConfigError
from qlick.ha.scripts import HaScripts


@pytest.fixture
def validators(monkeypatch):
    def schema(actions):
        if "bad" in str(actions):
            raise ValueError("bad step")
        return [{**a, "templates": "built"} for a in actions]

    async def second_pass(hass, actions):
        return [{**a, "checked": True} for a in actions]

    cv = sys.modules["homeassistant.helpers.config_validation"]
    monkeypatch.setattr(cv, "SCRIPT_SCHEMA", schema, raising=False)
    script = types.ModuleType("homeassistant.helpers.script")
    script.async_validate_actions_config = second_pass
    monkeypatch.setitem(sys.modules, "homeassistant.helpers.script", script)


def test_the_schema_runs_first_and_its_result_is_what_gets_built(validators):
    actions = [{"action": "x.y"}]
    validated = run(HaScripts(None).validate_actions(actions))
    assert validated == [{"action": "x.y", "templates": "built", "checked": True}]
    assert actions == [{"action": "x.y"}]


def test_a_step_the_schema_refuses_is_a_config_error(validators):
    with pytest.raises(ConfigError, match="bad step"):
        run(HaScripts(None).validate_actions([{"action": "bad"}]))


def test_running_hands_the_variables_and_context_to_the_script():
    runs = []

    class Script:
        async def async_run(self, variables, context):
            runs.append((variables, context))

    run(HaScripts(None).run_script(Script(), {"v": 1}, "ctx"))
    assert runs == [({"v": 1}, "ctx")]
