"""Switch buttons: they switch to an activity or to Off, whatever the current activity."""

import pytest
from fakes import run
from test_activities import remote_with
from test_model import tiny
from test_runtime import GOOD, build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.mapping import CURRENT
from qlick.qlick_remote import QlickRemote


def test_a_switch_does_the_same_in_every_state():
    adapter, _s, _p, _e, coordinator, *_ = build()
    remote = remote_with("TV", "Music")
    remote.set_switch("a", "tv")
    for current in (None, "tv", "music"):
        remote.activate(current)
        assert run(coordinator.press(remote, "a")) == {"mapped": True}
        assert remote.current_activity.id == "tv"
    assert adapter.scripts == []


def test_a_switch_to_off_ends_only_its_own_remotes_activity():
    *_, coordinator, _l, _c = build()
    one, two = remote_with("TV"), remote_with("TV")
    one.set_switch("a", None)
    for remote in (one, two):
        remote.activate("tv")
    run(coordinator.press(one, "a"))
    assert one.current_activity is None and two.current_activity.id == "tv"


def test_switching_to_off_in_off_does_nothing():
    *_, coordinator, _l, _c = build()
    remote = remote_with("TV")
    remote.set_switch("a", None)
    seen = []
    remote.subscribe(lambda: seen.append(1))
    run(coordinator.press(remote, "a"))
    assert seen == []


def test_several_buttons_can_switch_to_the_same_activity():
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    remote.set_switch("b", "tv")
    assert remote.mappings() == {"a": {"switch": "tv"}, "b": {"switch": "tv"}}


def test_a_switch_replaces_the_buttons_actions_in_every_activity():
    adapter, _s, persistence, _e, _co, _l, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    run(configurator.set_actions(remote, "a", {"press": GOOD}, "tv"))
    run(configurator.set_actions(remote, "b", {"press": GOOD}))
    run(configurator.set_switch(remote, "a", "tv"))
    assert persistence.get("r1")["mappings"] == {"a": {"switch": "tv"}, "b": {"actions": {"press": {"global": GOOD}}}}
    assert [s.unloaded for s in adapter.scripts] == [True, True, False]


def test_a_switch_also_replaces_actions_that_were_a_problem():
    *_, configurator = build()
    remote = remote_with(config={"mappings": {"a": {"actions": {"press": {"global": [{"action": "bad.x"}]}}}}})
    run(configurator.activate(remote))
    assert configurator.problems("r1")
    run(configurator.set_switch(remote, "a", None))
    assert configurator.problems("r1") == []


def test_a_switch_button_takes_no_actions_until_the_switch_is_cleared():
    adapter, store, *_, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_switch(remote, "a", "tv"))
    saved = len(store.delayed)
    for actions in (GOOD, []):
        with pytest.raises(ConfigError, match="switches activity"):
            run(configurator.set_actions(remote, "a", {"press": actions}))
    assert remote.mappings() == {"a": {"switch": "tv"}}
    assert adapter.scripts == [] and len(store.delayed) == saved
    run(configurator.clear_switch(remote, "a"))
    assert remote.mappings() == {}
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    assert remote.mappings() == {"a": {"actions": {"press": {"global": GOOD}}}}


def test_clearing_a_switch_never_touches_actions():
    *_, configurator = build()
    remote = remote_with("TV")
    remote.set_actions("a", {"press": GOOD})
    run(configurator.clear_switch(remote, "a"))
    run(configurator.clear_switch(remote, "b"))
    assert remote.mappings() == {"a": {"actions": {"press": {"global": GOOD}}}}


def test_a_switch_needs_a_real_activity_and_button():
    *_, configurator = build()
    remote = remote_with("TV")
    for args in (("a", "nope"), ("a", ""), ("a", 5), ("zzz", "tv")):
        with pytest.raises(ConfigError):
            run(configurator.set_switch(remote, *args))
    with pytest.raises(ConfigError):
        remote.clear_switch("zzz")
    assert remote.mappings() == {}


def test_switches_round_trip():
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    remote.set_switch("b", None)
    assert QlickRemote("r1", tiny(), remote.to_saved()).to_saved() == remote.to_saved()


def test_help_is_a_switch_that_no_activity_owns():
    *_, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    run(configurator.set_switch(remote, "a", CURRENT))
    assert remote.mappings() == {"a": {"switch": "@current"}}
    assert QlickRemote("r1", tiny(), remote.to_saved()).to_saved() == remote.to_saved()
    run(configurator.copy_activity(remote, "tv", "Films"))
    run(configurator.delete_activity(remote, "tv"))
    assert remote.mappings() == {"a": {"switch": "@current"}}
    with pytest.raises(ConfigError):
        remote.add_activity("Help")


def test_starting_with_a_saved_switch_builds_nothing_and_reports_nothing():
    adapter, *_, configurator = build()
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    run(configurator.activate(remote))
    assert adapter.scripts == [] and configurator.problems("r1") == []


def test_the_commands_set_and_clear_a_switch():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()

    def send(command, **msg):
        run(command(hass, conn, {"id": 1, "remote_id": "r1", **msg}))

    send(websocket_api.ws_switch_set, button="a", target="tv")
    send(websocket_api.ws_switch_set, button="b", target=None)
    assert conn.results[-1][1]["mappings"] == {"a": {"switch": "tv"}, "b": {"switch": None}}
    send(websocket_api.ws_switch_clear, button="a")
    assert conn.results[-1][1]["mappings"] == {"b": {"switch": None}}
    send(websocket_api.ws_switch_set, button="a", target="nope")
    assert conn.errors[-1][1] == "invalid_config"
