"""Press and Hold: what each one runs, where it is kept, and the way from a trigger to it."""

import pytest
from fakes import on, run
from test_activities import remote_with
from test_runtime import build

from qlick.const import HOLD, PRESS
from qlick.errors import ConfigError
from qlick.persistence import migrate
from qlick.problems import make_problem
from qlick.qlick_remote import QlickRemote


def does(text):
    return [{"action": text}]


def ran(remote, gesture, button="a"):
    found = remote.resolve(button, gesture)
    return found and found.actions[0]["action"]


# -- what runs -----------------------------------------------------------------------------


def test_a_hold_runs_the_first_that_has_actions():
    remote = remote_with("TV")
    remote.activate("tv")
    order = [("global", PRESS), ("tv", PRESS), ("global", HOLD), ("tv", HOLD)]  # the last one wins
    for scope, gesture in order:
        remote.set_actions("a", {gesture: does(f"{scope}.{gesture}")}, scope)
        assert ran(remote, HOLD) == f"{scope}.{gesture}"
        found = remote.resolve("a", HOLD)
        assert (found.scope, found.gesture) == (scope, gesture)
    assert ran(remote, PRESS) == "tv.press"


def test_a_press_never_runs_the_actions_of_a_hold():
    remote = on(remote_with("TV"))
    remote.set_actions("a", {HOLD: does("h.h")})
    assert remote.resolve("a", PRESS) is None and ran(remote, HOLD) == "h.h"


def test_in_off_a_hold_runs_nothing_either():
    remote = remote_with("TV")
    remote.set_actions("a", {HOLD: does("h.h")})
    assert remote.resolve("a", HOLD) is None


def test_a_switch_button_switches_when_it_is_held_too():
    remote = remote_with("TV")
    remote.set_switch("a", "tv")
    assert remote.resolve("a", HOLD) == remote.resolve("a", PRESS)


def test_clearing_one_keeps_the_other():
    remote = remote_with()
    remote.set_actions("a", {"press": does("p.p")})
    remote.set_actions("a", {HOLD: does("h.h")})
    remote.set_actions("a", {"press": []})
    assert remote.mappings() == {"a": {"actions": {HOLD: {"global": does("h.h")}}}}
    remote.set_actions("a", {HOLD: []})
    assert remote.mappings() == {}


def test_an_unknown_gesture_is_refused():
    remote = remote_with()
    with pytest.raises(ConfigError):
        remote.set_actions("a", {"double": does("x.x")})
    with pytest.raises(ConfigError):
        remote.set_binding("a", {"double": [{"trigger": "t"}]})
    assert remote.mappings() == {} and remote.bindings() == {}


def test_an_activity_takes_its_holds_along_when_it_is_copied_or_deleted():
    remote = remote_with("TV")
    remote.set_actions("a", {HOLD: does("h.h")}, "tv")
    remote.copy_activity("tv", "Movies")
    assert remote.action_lists()["a"] == {HOLD: {"tv": does("h.h"), "movies": does("h.h")}}
    remote.delete_activity("tv")
    assert remote.action_lists()["a"] == {HOLD: {"movies": does("h.h")}}


# -- from a trigger to the actions -----------------------------------------------------------


def test_each_trigger_runs_its_own_gesture():
    adapter, _s, persistence, _e, _co, _l, configurator = build()
    remote = on(remote_with("TV"))
    run(configurator.set_binding(remote, "a", {PRESS: [{"trigger": "p"}], HOLD: [{"trigger": "h"}]}))
    run(configurator.set_actions(remote, "a", {PRESS: does("p.p")}))
    run(configurator.set_actions(remote, "a", {HOLD: does("h.h")}))
    live = {r.triggers[0]["trigger"]: r for r in adapter.live()}
    run(live["h"].fire())
    run(live["p"].fire())
    assert {s.name: len(s.runs) for s in adapter.scripts} == {"Qlick r1/global/a/press": 1, "Qlick r1/global/a/hold": 1}
    assert persistence.get("r1")["bindings"] == {"a": {PRESS: [{"trigger": "p"}], HOLD: [{"trigger": "h"}]}}


def test_if_one_of_two_is_refused_both_stay_as_they_were():
    adapter, _s, _p, _e, _co, _l, configurator = build()
    remote = remote_with()
    before = {PRESS: [{"trigger": "p"}], HOLD: [{"trigger": "h"}]}
    run(configurator.set_binding(remote, "a", before))
    with pytest.raises(ConfigError) as err:
        run(configurator.set_binding(remote, "a", {PRESS: [{"trigger": "new"}], HOLD: [{"trigger": "bad"}]}))
    assert err.value.part == HOLD
    assert remote.bindings() == {"a": before}
    assert sorted(r.triggers[0]["trigger"] for r in adapter.live()) == ["h", "p"]


def test_the_same_goes_for_two_action_lists():
    adapter, store, _p, executor, _co, _l, configurator = build()
    remote = on(remote_with("TV"))
    before = {PRESS: does("p.p"), HOLD: does("h.h")}
    run(configurator.set_actions(remote, "a", before))
    saved = len(store.delayed)
    for refused, change in ((HOLD, {PRESS: does("new.p"), HOLD: does("bad.h")}), (PRESS, {PRESS: does("bad.p"), HOLD: does("new.h")})):
        with pytest.raises(ConfigError) as err:
            run(configurator.set_actions(remote, "a", change))
        assert err.value.part == refused
    assert remote.action_lists()["a"] == {PRESS: {"global": does("p.p")}, HOLD: {"global": does("h.h")}}
    assert len(store.delayed) == saved
    assert [(s.actions, s.unloaded) for s in adapter.scripts] == [(does("p.p"), False), (does("h.h"), False), (does("new.p"), True)]
    run(configurator.set_actions(remote, "a", {PRESS: does("new.p"), HOLD: []}))
    assert remote.action_lists()["a"] == {PRESS: {"global": does("new.p")}}
    assert [s.actions for s in adapter.scripts if not s.unloaded] == [does("new.p")]


def test_setting_one_leaves_the_other_alone():
    adapter, _s, _p, _e, _co, _l, configurator = build()
    remote = remote_with()
    run(configurator.set_binding(remote, "a", {PRESS: [{"trigger": "p"}]}))
    run(configurator.set_binding(remote, "a", {HOLD: [{"trigger": "h"}]}))
    run(configurator.set_binding(remote, "a", {PRESS: []}))
    assert remote.bindings() == {"a": {HOLD: [{"trigger": "h"}]}}
    assert [r.triggers for r in adapter.live()] == [[{"trigger": "h"}]]


# -- saved data ------------------------------------------------------------------------------


def test_version_7_data_becomes_what_a_press_does():
    section = {
        "version": 7,
        "activities": [{"id": "tv", "name": "TV"}],
        "bindings": {"a": [{"trigger": "t"}]},
        "mappings": {"a": {"actions": {"global": does("g.g"), "tv": does("t.t")}}, "b": {"switch": "tv"}},
    }
    data = migrate(7, {"version": 7, "remotes": {"r1": section}})["remotes"]["r1"]
    assert data["version"] == 8
    assert data["bindings"] == {"a": {PRESS: [{"trigger": "t"}]}}
    assert data["mappings"] == {
        "a": {"actions": {PRESS: {"global": does("g.g"), "tv": does("t.t")}}}, "b": {"switch": "tv"}}
    remote = remote_with(config=data)
    assert remote.bindings() == data["bindings"] and remote.mappings() == data["mappings"]


def test_both_are_there_after_a_restart_and_what_is_unknown_is_left_out():
    remote = remote_with("TV")
    remote.set_binding("a", {PRESS: [{"trigger": "p"}], HOLD: [{"trigger": "h"}]})
    remote.set_actions("a", {HOLD: does("h.h")}, "tv")
    saved = remote.to_saved()
    assert QlickRemote("r1", remote.definition, saved).to_saved() == saved
    saved["bindings"]["a"]["double"] = [{"trigger": "d"}]
    saved["mappings"]["a"]["actions"]["double"] = {"tv": does("d.d")}
    again = QlickRemote("r1", remote.definition, saved)
    assert again.bindings() == remote.bindings() and again.mappings() == remote.mappings()


# -- problems --------------------------------------------------------------------------------


def test_a_problem_says_so_if_it_is_about_a_hold():
    texts = {where: make_problem(where, "bad")["text"] for where in (
        "bindings.a.press", "bindings.a.hold", "mappings.tv.a.press", "mappings.global.a.hold")}
    assert list(texts.values()) == ["bad trigger", "bad Hold trigger", "bad action", "bad Hold action"]
    assert make_problem("mappings.tv.a.hold", "bad")["gesture"] == HOLD
