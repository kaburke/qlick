"""The version, the sidebar icon script and the panel's registration."""

import sys
import types
from types import SimpleNamespace

import pytest
from fakes import FakeStore, run
from test_wiring import DEFINITION, Entries

import qlick as pkg
from qlick.ha import frontend, storage


@pytest.fixture
def panels():
    registered = sys.modules["homeassistant.components.panel_custom"].panels
    registered.clear()
    return registered


def stub(monkeypatch, name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)
    return module


# -- the version -------------------------------------------------------------------


def test_the_version_comes_from_what_home_assistant_read_from_the_manifest(monkeypatch):
    async def get(hass, domain):
        assert domain == "qlick"
        return SimpleNamespace(version="0.2.8")

    stub(monkeypatch, "homeassistant.loader", async_get_integration=get)
    assert run(frontend.integration_version(object())) == "0.2.8"


def test_no_version_is_a_warning_and_not_a_failure(monkeypatch, caplog):
    async def get(hass, domain):
        raise RuntimeError("unknown integration")

    stub(monkeypatch, "homeassistant.loader", async_get_integration=get)
    assert run(frontend.integration_version(object())) is None
    assert "Could not read Qlick's version" in caplog.text


def test_an_integration_without_a_version_gives_none(monkeypatch):
    async def get(hass, domain):
        return SimpleNamespace(version=None)

    stub(monkeypatch, "homeassistant.loader", async_get_integration=get)
    assert run(frontend.integration_version(object())) is None


def test_the_address_carries_the_version_only_when_there_is_one():
    assert frontend.static_url("qlick-panel.js", "0.2.8") == "/qlick_static/qlick-panel.js?v=0.2.8"
    assert frontend.static_url("qlick-panel.js", None) == "/qlick_static/qlick-panel.js"


# -- the icon script ---------------------------------------------------------------


def test_the_icon_script_is_added_to_every_page_with_the_version(monkeypatch):
    added = []
    stub(monkeypatch, "homeassistant.components.frontend", add_extra_js_url=lambda hass, url: added.append(url))
    assert frontend.register_icon(object(), "0.2.8") is True
    assert added == ["/qlick_static/qlick-icon.js?v=0.2.8"]


def test_a_refused_icon_script_returns_false_and_logs(monkeypatch, caplog):
    def refuse(hass, url):
        raise KeyError("frontend_extra_module_url")

    stub(monkeypatch, "homeassistant.components.frontend", add_extra_js_url=refuse)
    assert frontend.register_icon(object(), "0.2.8") is False
    assert "using the stock icon" in caplog.text


def test_a_missing_helper_returns_false(monkeypatch):
    stub(monkeypatch, "homeassistant.components.frontend")  # no add_extra_js_url at all
    assert frontend.register_icon(object(), None) is False


# -- the panel ---------------------------------------------------------------------


def test_the_panel_uses_the_custom_icon_when_it_was_registered(panels):
    run(frontend.register_panel(SimpleNamespace(data={}), "0.2.8", True))
    assert panels[-1]["sidebar_icon"] == "qlick:remote"
    assert panels[-1]["module_url"] == "/qlick_static/qlick-panel.js?v=0.2.8"
    assert panels[-1]["require_admin"] is True


def test_the_panel_keeps_the_stock_icon_when_it_was_not(panels):
    run(frontend.register_panel(SimpleNamespace(data={}), None, False))
    assert panels[-1]["sidebar_icon"] == "mdi:remote"
    assert panels[-1]["module_url"] == "/qlick_static/qlick-panel.js"


def test_an_existing_panel_is_left_alone(panels):
    hass = SimpleNamespace(data={"frontend_panels": {"qlick": object()}})
    run(frontend.register_panel(hass, "0.2.8", True))
    assert panels == []


# -- setup ties them together ------------------------------------------------------


def test_setup_registers_the_icon_before_the_panel_and_passes_the_result_on(monkeypatch):
    calls = []

    async def executor(fn, *args):
        return fn(*args)

    async def serve_static(hass, directory):
        calls.append("static")

    async def version(hass):
        calls.append("version")
        return "0.2.8"

    def icon(hass, v):
        calls.append(("icon", v))
        return False

    async def panel(hass, v, icon_registered):
        calls.append(("panel", v, icon_registered))

    monkeypatch.setattr(pkg, "load_definitions", lambda directory: {"tiny": DEFINITION})
    monkeypatch.setattr(storage, "make_store", lambda hass: FakeStore())
    monkeypatch.setattr(frontend, "serve_static", serve_static)
    monkeypatch.setattr(frontend, "integration_version", version)
    monkeypatch.setattr(frontend, "register_icon", icon)
    monkeypatch.setattr(frontend, "register_panel", panel)

    hass = SimpleNamespace(data={}, async_add_executor_job=executor, config_entries=Entries([]),
                           services=SimpleNamespace(async_register=lambda *a, **k: calls.append(a[:2])))
    assert run(pkg.async_setup(hass, {})) is True
    assert calls == [("qlick", "select_input"), "static", "version", ("icon", "0.2.8"), ("panel", "0.2.8", False)]
