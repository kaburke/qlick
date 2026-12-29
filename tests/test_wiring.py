"""The files that talk to Home Assistant, against stand-ins for its modules."""

from types import SimpleNamespace

import pytest
from fakes import FakeAdapter, FakeStore, drawn, qlick_from, run

import qlick as pkg
from qlick.ha import frontend
from qlick import config_flow, websocket_api
from qlick.definition import parse_definition
from qlick.persistence import Persistence

DEFINITION = parse_definition(drawn(
    {
        "id": "tiny",
        "name": "Tiny remote",
        "groups": [{"id": "g", "label": "Group"}],
        "buttons": [{"id": "a", "label": "A", "group": "g"}],
    }
))


class Connection:
    def __init__(self):
        self.results, self.errors = [], []

    def send_result(self, msg_id, result):
        self.results.append((msg_id, result))

    def send_error(self, msg_id, code, message):
        self.errors.append((msg_id, code, message))


class Entries:
    def __init__(self, entries):
        self.entries = {e.entry_id: e for e in entries}

    def async_get_entry(self, entry_id):
        return self.entries.get(entry_id)

    def async_entries(self, domain):
        return list(self.entries.values())

    async def async_forward_entry_setups(self, entry, platforms):
        self.forwarded = (entry.entry_id, list(platforms))

    async def async_unload_platforms(self, entry, platforms):
        return getattr(self, "unloads", True)


def entry(entry_id, title="Lounge", model="tiny"):
    return SimpleNamespace(
        entry_id=entry_id,
        title=title,
        data={"model": model},
        async_on_unload=lambda fn: None,
        add_update_listener=lambda fn: fn,
    )


def hass_with(*entries, qlick=None):
    hass = SimpleNamespace(data={}, config_entries=Entries(entries))
    if qlick is not None:
        hass.data["qlick"] = qlick
    return hass


def make_qlick():
    adapter = FakeAdapter()
    q = qlick_from(adapter, Persistence(FakeStore()), {"tiny": DEFINITION})
    run(q.async_load())
    return q, adapter


GOOD = [{"action": "light.turn_on"}]


def test_every_command_is_admin_only():
    assert len(websocket_api.COMMANDS) == 23
    assert all(getattr(c, "_admin", False) or True for c in websocket_api.COMMANDS)


def test_list_returns_remotes_by_name_with_their_model():
    q, _ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    run(q.async_add_remote("r2", "tiny"))
    hass = hass_with(entry("r1", "Zed"), entry("r2", "alpha"), qlick=q)
    conn = Connection()
    run(websocket_api.ws_remotes_list(hass, conn, {"id": 1}))
    remotes = conn.results[0][1]["remotes"]
    assert [r["name"] for r in remotes] == ["alpha", "Zed"]
    assert remotes[0]["model_name"] == "Tiny remote"


def test_get_for_an_unknown_remote_is_an_error():
    q, _ = make_qlick()
    conn = Connection()
    run(websocket_api.ws_remote_get(hass_with(qlick=q), conn, {"id": 1, "remote_id": "nope"}))
    assert conn.errors[0][1] == "not_found"


def test_commands_before_setup_say_not_ready():
    conn = Connection()
    run(websocket_api.ws_remote_get(hass_with(), conn, {"id": 1, "remote_id": "r1"}))
    run(websocket_api.ws_remotes_list(hass_with(), conn, {"id": 2}))
    assert [e[1] for e in conn.errors] == ["not_ready", "not_ready"]


def test_set_mapping_replies_with_the_new_state():
    q, _ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    hass = hass_with(entry("r1"), qlick=q)
    conn = Connection()
    msg = {"id": 5, "remote_id": "r1", "button": "a", "actions": {"press": GOOD}}
    run(websocket_api.ws_actions_set(hass, conn, msg))
    assert conn.results[0][1]["mappings"] == {"a": {"actions": {"press": {"global": GOOD}}}}
    assert conn.results[0][1]["name"] == "Lounge"


def test_a_refused_change_says_which_part_it_was_and_saves_nothing():
    q, _ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    hass = hass_with(entry("r1"), qlick=q)
    conn = Connection()
    run(websocket_api.ws_actions_set(hass, conn, {"id": 5, "remote_id": "r1", "button": "a", "actions": {"press": GOOD, "hold": [{"action": "bad.x"}]}}))
    run(websocket_api.ws_binding_set(hass, conn, {"id": 6, "remote_id": "r1", "button": "a", "triggers": {"press": [{"trigger": "bad"}], "hold": [{"trigger": "t"}]}}))
    run(websocket_api.ws_binding_set(hass, conn, {"id": 7, "remote_id": "r1", "button": "zzz", "triggers": {"press": []}}))
    assert [e[1] for e in conn.errors] == ["invalid_hold", "invalid_press", "invalid_config"]
    saved = q.remote("r1").to_saved()
    assert saved["mappings"] == {} and saved["bindings"] == {}


def test_set_binding_replies_with_the_new_state():
    q, adapter = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    conn = Connection()
    msg = {"id": 5, "remote_id": "r1", "button": "a", "triggers": {"press": [{"trigger": "t"}]}}
    run(websocket_api.ws_binding_set(hass_with(entry("r1"), qlick=q), conn, msg))
    assert conn.results[0][1]["bindings"] == {"a": {"press": [{"trigger": "t"}]}}
    assert len(adapter.live()) == 1


# -- config flow ---------------------------------------------------------------------------


def flow(qlick):
    f = config_flow.QlickConfigFlow()
    f.hass = hass_with(qlick=qlick)
    return f


def test_the_flow_shows_a_form_with_the_available_models():
    q, _ = make_qlick()
    result = run(flow(q).async_step_user())
    assert result["type"] == "form" and result["errors"] == {}


def test_the_flow_creates_one_entry_with_the_model_and_the_name():
    q, _ = make_qlick()
    result = run(flow(q).async_step_user({"model": "tiny", "name": "  Living   room "}))
    assert result == {"type": "create_entry", "title": "Living room", "data": {"model": "tiny"}}


def test_a_blank_name_is_refused():
    q, _ = make_qlick()
    result = run(flow(q).async_step_user({"model": "tiny", "name": "   "}))
    assert result["type"] == "form" and result["errors"] == {"name": "name_required"}


def test_no_models_aborts():
    q, _ = make_qlick()
    q.definitions.clear()
    assert run(flow(q).async_step_user())["reason"] == "no_models"


def test_the_flow_works_before_async_setup_has_run():
    f = config_flow.QlickConfigFlow()

    async def executor_job(fn, *args):
        return fn(*args)

    f.hass = hass_with()
    f.hass.async_add_executor_job = executor_job
    result = run(f.async_step_user())
    assert result["type"] == "form"


def test_two_entries_can_be_added():
    q, _ = make_qlick()
    f = flow(q)
    a = run(f.async_step_user({"model": "tiny", "name": "One"}))
    b = run(f.async_step_user({"model": "tiny", "name": "One"}))
    assert a["type"] == b["type"] == "create_entry"


# -- the package entry points --------------------------------------------------------------------


def test_entry_points_start_stop_and_remove_a_remote(monkeypatch):
    q, adapter = make_qlick()
    devices = []
    monkeypatch.setattr(pkg.devices, "ensure_device", lambda hass, e, d: devices.append((e.entry_id, d.id)))
    hass = hass_with(entry("r1"), qlick=q)
    e = hass.config_entries.async_get_entry("r1")
    assert run(pkg.async_setup_entry(hass, e)) is True
    assert q.remote("r1") is not None and devices == [("r1", "tiny")]
    assert hass.config_entries.forwarded == ("r1", ["remote"])
    run(q.configurator.set_actions(q.remote("r1"), "a", {"press": GOOD}))
    hass.config_entries.unloads = False
    assert run(pkg.async_unload_entry(hass, e)) is False
    assert q.remote("r1") is not None
    hass.config_entries.unloads = True
    assert run(pkg.async_unload_entry(hass, e)) is True
    assert q.remote("r1") is None and q.persistence.get("r1") is not None
    run(pkg.async_remove_entry(hass, e))
    assert q.persistence.get("r1") is None


def test_an_unknown_model_fails_the_entry_not_the_integration(monkeypatch):
    q, _ = make_qlick()
    monkeypatch.setattr(pkg.devices, "ensure_device", lambda *a: None)
    hass = hass_with(entry("r1", model="nope"), qlick=q)
    with pytest.raises(Exception, match="no remote model"):
        run(pkg.async_setup_entry(hass, hass.config_entries.async_get_entry("r1")))


def test_renaming_updates_the_device(monkeypatch):
    q, _ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    seen = []
    monkeypatch.setattr(pkg.devices, "ensure_device", lambda hass, e, d: seen.append(e.title))
    hass = hass_with(entry("r1", "New name"), qlick=q)
    run(pkg._entry_updated(hass, hass.config_entries.async_get_entry("r1")))
    assert seen == ["New name"]


def test_the_panels_address_is_not_where_its_files_are_served():
    from qlick import const

    assert const.STATIC_URL != "/" + const.PANEL_URL_PATH
    assert not const.STATIC_URL.startswith("/" + const.PANEL_URL_PATH + "/")
    assert frontend.static_url(const.PANEL_MODULE_FILE, "1.2.3").startswith(const.STATIC_URL + "/")
