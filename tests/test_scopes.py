"""What a press does in each activity, and the off rule."""

from fakes import on, run
from test_activities import remote_with
from test_runtime import GOOD, build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick.websocket_api import payload
from qlick import websocket_api

SHARED, OWN = [{"action": "shared.run"}], [{"action": "own.run"}]


def two_activities():
    remote = remote_with("TV", "Music")
    remote.set_actions("a", {"press": SHARED})
    remote.set_actions("a", {"press": OWN}, "tv")
    return remote


def test_the_current_activitys_mapping_comes_before_the_global_one():
    remote = two_activities()
    remote.activate("tv")
    assert (remote.resolve("a").scope, remote.resolve("a").actions) == ("tv", OWN)
    remote.activate("music")
    assert (remote.resolve("a").scope, remote.resolve("a").actions) == ("global", SHARED)
    assert remote.resolve("b") is None


def test_while_off_no_action_list_runs_not_even_a_global_one():
    adapter, _s, _p, _e, coordinator, *_ = build()
    remote = two_activities()
    assert run(coordinator.press(remote, "a")) == {"mapped": False}
    remote.activate("tv")
    remote.activate(None)
    assert run(coordinator.press(remote, "a")) == {"mapped": False}
    assert adapter.scripts == []


def test_each_activity_runs_its_own_script():
    adapter, _s, _p, _e, coordinator, *_ = build()
    remote = two_activities()
    for activity in ("tv", "music"):
        remote.activate(activity)
        run(coordinator.press(remote, "a"))
    assert [(s.name, s.actions) for s in adapter.scripts] == [
        ("Qlick r1/tv/a/press", OWN),
        ("Qlick r1/global/a/press", SHARED),
    ]


def test_a_broken_mapping_in_an_activity_does_not_fall_back():
    adapter, _s, _p, _e, coordinator, *_ = build()
    remote = remote_with("TV")
    remote.set_actions("a", {"press": SHARED})
    remote.set_actions("a", {"press": [{"action": "bad.x"}]}, "tv")
    assert run(coordinator.press(on(remote), "a")) == {"mapped": True, "scope": "tv", "error": True}
    assert adapter.scripts == []


def test_clearing_an_activitys_mapping_brings_the_global_one_back():
    *_, configurator = build()
    remote = two_activities()
    run(configurator.set_actions(remote, "a", {"press": []}, "tv"))
    remote.activate("tv")
    assert remote.resolve("a").scope == "global"


def test_the_command_takes_a_scope_and_problems_name_it():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()
    msg = {"id": 1, "remote_id": "r1", "button": "a", "actions": {"press": GOOD}, "scope": "tv"}
    run(websocket_api.ws_actions_set(hass, conn, msg))
    assert conn.results[-1][1]["mappings"] == {"a": {"actions": {"press": {"tv": GOOD}}}}
    run(websocket_api.ws_actions_set(hass, conn, {**msg, "scope": "nope"}))
    assert conn.errors[-1][1] == "invalid_config"
    q.health_check._references = type("R", (), {"missing_in_script": lambda self, s: ["missing_entity"]})()
    problem = payload(q, q.remote("r1"), "x")["problems"][0]
    assert (problem["where"], problem["scope"]) == ("mappings.tv.a.press", "tv")
