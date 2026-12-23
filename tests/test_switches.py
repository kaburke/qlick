"""Mappings that switch to an activity instead of running an action list."""

import pytest
from fakes import run
from test_activities import remote_with
from test_model import tiny
from test_runtime import GOOD, build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.qlick_remote import QlickRemote


def test_a_global_switch_turns_the_remote_on():
    adapter, _s, _p, _e, coordinator, *_ = build()
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    assert run(coordinator.press(remote, "a")) == {"mapped": True, "scope": "global"}
    assert remote.current_activity.id == "tv"
    assert adapter.scripts == []


def test_a_switch_in_an_activity_works_only_there():
    *_, coordinator, _l, _c = build()
    remote = remote_with("TV", "Music")
    remote.set_mapping("a", GOOD)
    remote.set_switch("a", "music", "tv")
    run(coordinator.press(remote, "a"))
    assert remote.current_activity is None
    remote.activate("tv")
    run(coordinator.press(remote, "a"))
    assert remote.current_activity.id == "music"
    assert remote.resolve("a").actions == GOOD


def test_a_mapping_is_one_or_the_other():
    adapter, _s, persistence, _e, _co, _l, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_mapping(remote, "a", GOOD))
    run(configurator.set_switch(remote, "a", "tv"))
    assert persistence.get("r1")["mappings"] == {"global": {"a": {"switch": "tv"}}}
    assert adapter.scripts[0].unloaded
    run(configurator.set_mapping(remote, "a", GOOD))
    assert remote.mappings() == {"global": {"a": GOOD}}
    run(configurator.set_switch(remote, "a", "tv"))
    run(configurator.set_mapping(remote, "a", []))
    assert remote.mappings() == {}


def test_a_switch_needs_a_real_activity_button_and_scope():
    remote = remote_with("TV")
    for args in (("a", "nope"), ("a", None), ("zzz", "tv"), ("a", "tv", "nope")):
        with pytest.raises(ConfigError):
            remote.set_switch(*args)
    assert remote.mappings() == {}


def test_a_switch_round_trips_and_a_malformed_one_is_left_out():
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    assert QlickRemote("r1", tiny(), remote.to_config()).to_config() == remote.to_config()
    junk = {"mappings": {"global": {"a": {"switch": 5}, "b": {}}}}
    assert remote_with(config=junk).mappings() == {}


def test_a_switch_to_a_deleted_activity_stays_does_nothing_and_is_a_problem():
    q, adapter, store = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    for name in ("TV", "Music"):
        run(q.configurator.add_activity(remote, name))
    run(q.configurator.set_switch(remote, "a", "tv"))
    assert q.payload("r1", "x")["problems"] == []
    run(q.configurator.delete_activity(remote, "tv"))
    remote.activate("music")
    assert run(q.coordinator.press(remote, "a"))["error"] is True
    assert remote.current_activity.id == "music"
    assert [(p["where"], p["category"]) for p in q.payload("r1", "x")["problems"]] == [
        ("mappings.global.a", "missing_activity")
    ]


def test_starting_with_a_saved_switch_builds_nothing_and_reports_nothing():
    adapter, *_, configurator = build()
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    run(configurator.activate(remote))
    assert adapter.scripts == [] and configurator.problems("r1") == []


def test_the_command_saves_a_switch():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    conn = Connection()
    msg = {"id": 1, "remote_id": "r1", "button": "a", "activity_id": "tv", "scope": "global"}
    run(websocket_api.ws_mapping_switch(hass_with(entry("r1"), qlick=q), conn, msg))
    assert conn.results[0][1]["mappings"] == {"global": {"a": {"switch": "tv"}}}
