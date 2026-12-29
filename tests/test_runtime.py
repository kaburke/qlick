"""Executor, Coordinator, Listener, Configurator and Qlick, with a fake adapter."""

import pytest
from fakes import FakeAdapter, FakeStore, drawn, on, qlick_from, run

from qlick.websocket_api import payload
from qlick.configurator import Configurator
from qlick.coordinator import Coordinator
from qlick.definition import parse_definition
from qlick.errors import ConfigError
from qlick.executor import Executor, owner_for
from qlick.listener import Listener
from qlick.persistence import Persistence
from qlick.qlick_remote import QlickRemote
from qlick.tracker import DeviceTracker

DEFINITION = parse_definition(drawn(
    {
        "id": "tiny",
        "name": "Tiny remote",
        "groups": [{"id": "g", "label": "Group"}],
        "buttons": [{"id": b, "label": b.upper(), "group": "g"} for b in ("a", "b", "c")],
    }
))

GOOD = [{"action": "light.turn_on"}]


def build():
    adapter = FakeAdapter()
    store = FakeStore()
    persistence = Persistence(store)
    run(persistence.async_load())
    executor = Executor(adapter)
    coordinator = Coordinator(executor, DeviceTracker(adapter), persistence)
    listener = Listener(adapter, coordinator)
    configurator = Configurator(listener, executor, persistence)
    return adapter, store, persistence, executor, coordinator, listener, configurator


# -- Executor ----------------------------------------------------------------------------


def test_running_builds_once_and_reuses_the_script():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    run(ex.run("r/global/a", GOOD, {"v": 1}, "ctx"))
    run(ex.run("r/global/a", GOOD, {"v": 2}, None))
    assert len(adapter.scripts) == 1
    assert [r[0] for r in adapter.scripts[0].runs] == [{"v": 1}, {"v": 2}]
    assert adapter.scripts[0].runs[0][1] == "ctx"


def test_a_changed_list_rebuilds_and_unloads_the_old_script():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    run(ex.validate("o", GOOD))
    run(ex.validate("o", [{"action": "light.turn_off"}]))
    assert len(adapter.scripts) == 2
    assert adapter.scripts[0].unloaded and not adapter.scripts[1].unloaded


def test_an_invalid_list_is_refused_and_the_old_script_stays():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    run(ex.validate("o", GOOD))
    with pytest.raises(ConfigError):
        run(ex.validate("o", [{"action": "bad.thing"}]))
    assert not adapter.scripts[0].unloaded
    run(ex.run("o", GOOD, {}))
    assert len(adapter.scripts) == 1


def test_different_owners_do_not_share_scripts():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    run(ex.run("r1/global/a", GOOD, {}))
    run(ex.run("r2/global/a", GOOD, {}))
    assert len(adapter.scripts) == 2


def test_discard_remote_drops_only_that_remotes_scripts():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    for owner in ("r1/global/a", "r1/global/b", "r2/global/a"):
        run(ex.validate(owner, GOOD))
    run(ex.discard_remote("r1"))
    unloaded = [s.name for s in adapter.scripts if s.unloaded]
    assert sorted(unloaded) == ["Qlick r1/global/a", "Qlick r1/global/b"]


def test_close_drops_everything():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    run(ex.validate("o1", GOOD))
    run(ex.validate("o2", GOOD))
    run(ex.close())
    assert all(s.unloaded for s in adapter.scripts)


# -- Coordinator ---------------------------------------------------------------------------


def test_an_unmapped_press_does_nothing():
    adapter, *_, coordinator, _l, _c = build()
    result = run(coordinator.press(QlickRemote("r1", DEFINITION), "a"))
    assert result == {"mapped": False}
    assert adapter.scripts == []


def test_a_mapped_press_runs_the_action_with_variables_and_context():
    adapter, _s, _p, _e, coordinator, _l, _c = build()
    remote = QlickRemote("r1", DEFINITION)
    remote.set_actions("a", {"press": GOOD})
    result = run(coordinator.press(on(remote), "a", "trigger", {"trigger": {"x": 1}}, "ctx"))
    assert result == {"mapped": True, "scope": "global"}
    variables, context = adapter.scripts[0].runs[0]
    assert variables == {
        "trigger": {"x": 1},
        "qlick_remote": "r1",
        "qlick_button": "a",
        "qlick_source": "trigger",
    }
    assert context == "ctx"


def test_a_press_never_raises_when_the_action_fails():
    adapter, _s, _p, _e, coordinator, _l, _c = build()
    remote = QlickRemote("r1", DEFINITION)
    remote.set_actions("a", {"press": [{"action": "boom.now"}]})
    assert run(coordinator.press(on(remote), "a"))["error"] is True


def test_a_mapping_that_cannot_be_built_does_nothing_and_does_not_fall_back():
    adapter, _s, _p, _e, coordinator, _l, _c = build()
    remote = QlickRemote("r1", DEFINITION, {"mappings": {"a": {"actions": {"press": {"global": [{"action": "bad.thing"}]}}}}})
    result = run(coordinator.press(on(remote), "a"))
    assert result["error"] is True
    assert adapter.scripts == []


def test_two_remotes_press_independently():
    adapter, _s, _p, _e, coordinator, _l, _c = build()
    one, two = QlickRemote("r1", DEFINITION), QlickRemote("r2", DEFINITION)
    one.set_actions("a", {"press": [{"action": "one.run"}]})
    two.set_actions("a", {"press": [{"action": "two.run"}]})
    run(coordinator.press(on(one), "a"))
    assert [s.actions for s in adapter.scripts] == [[{"action": "one.run"}]]
    run(coordinator.press(on(two), "a"))
    assert len(adapter.scripts) == 2


# -- Listener ---------------------------------------------------------------------------------


def test_register_attaches_each_binding_and_a_trigger_runs_the_mapping():
    adapter, _s, _p, _e, coordinator, listener, _c = build()
    remote = QlickRemote(
        "r1",
        DEFINITION,
        {"bindings": {"a": {"press": [{"trigger": "t"}]}}, "mappings": {"a": {"actions": {"press": {"global": GOOD}}}}},
    )
    assert run(listener.register(remote)) == {}
    assert len(adapter.live()) == 1
    on(remote)
    run(adapter.live()[0].fire({"trigger": {"id": 7}}, "ctx"))
    assert adapter.scripts[0].runs[0][0]["trigger"] == {"id": 7}
    assert adapter.scripts[0].runs[0][0]["qlick_remote"] == "r1"
    assert adapter.scripts[0].runs[0][1] == "ctx"


def test_one_bad_binding_does_not_stop_the_others():
    adapter, *_, listener, _c = build()
    remote = QlickRemote(
        "r1",
        DEFINITION,
        {"bindings": {"a": {"press": [{"trigger": "bad"}]}, "b": {"press": [{"trigger": "t"}]}, "gone": {"press": [{"trigger": "t"}]}}},
    )
    problems = run(listener.register(remote))
    assert set(problems) == {"bindings.a.press", "bindings.gone.press"}
    assert len(adapter.live()) == 1


def test_rebinding_attaches_the_new_before_releasing_the_old():
    adapter, *_, listener, _c = build()
    remote = QlickRemote("r1", DEFINITION)
    run(listener.bind(remote, "a", {"press": [{"trigger": "one"}]}))
    run(listener.bind(remote, "a", {"press": [{"trigger": "two"}]}))
    kinds = [entry[0] for entry in adapter.log]
    assert kinds == ["attach", "attach", "detach"]
    assert len(adapter.live()) == 1
    assert adapter.live()[0].triggers == [{"trigger": "two"}]


def test_refused_new_triggers_leave_the_old_ones_in_place():
    adapter, *_, listener, _c = build()
    remote = QlickRemote("r1", DEFINITION)
    run(listener.bind(remote, "a", {"press": [{"trigger": "one"}]}))
    with pytest.raises(ConfigError):
        run(listener.bind(remote, "a", {"press": [{"trigger": "bad"}]}))
    assert len(adapter.live()) == 1
    assert adapter.live()[0].triggers == [{"trigger": "one"}]


def test_an_empty_list_removes_the_registration():
    adapter, *_, listener, _c = build()
    remote = QlickRemote("r1", DEFINITION)
    run(listener.bind(remote, "a", {"press": [{"trigger": "one"}]}))
    run(listener.bind(remote, "a", {"press": []}))
    assert adapter.live() == []


def test_unregister_releases_only_that_remote():
    adapter, *_, listener, _c = build()
    one, two = QlickRemote("r1", DEFINITION), QlickRemote("r2", DEFINITION)
    run(listener.bind(one, "a", {"press": [{"trigger": "t"}]}))
    run(listener.bind(one, "b", {"press": [{"trigger": "t"}]}))
    run(listener.bind(two, "a", {"press": [{"trigger": "t"}]}))
    listener.unregister("r1")
    assert [r.name for r in adapter.live()] == ["Qlick r2 a press"]


def test_a_failing_detach_does_not_break_anything():
    adapter, *_, listener, _c = build()
    remote = QlickRemote("detach-fails", DEFINITION)
    run(listener.bind(remote, "a", {"press": [{"trigger": "t"}]}))
    listener.unregister("detach-fails")  # must not raise


# -- Configurator ----------------------------------------------------------------------------


def test_activate_makes_saved_config_live_and_reports_what_failed():
    adapter, _s, _p, _e, _co, listener, configurator = build()
    remote = QlickRemote(
        "r1",
        DEFINITION,
        {
            "bindings": {"a": {"press": [{"trigger": "t"}]}, "b": {"press": [{"trigger": "bad"}]}},
            "mappings": {
                "a": {"actions": {"press": {"global": GOOD}}}, "b": {"actions": {"press": {"global": [{"action": "bad.thing"}]}}},
                "gone": {"actions": {"press": {"tv": GOOD}}}, "ghost": {"switch": None},
            },
        },
    )
    run(configurator.activate(remote))
    wheres = {p["where"] for p in configurator.problems("r1")}
    assert wheres == {"bindings.b.press", "mappings.global.b.press", "mappings.global.ghost.press"}
    assert len(adapter.live()) == 1


def test_set_binding_makes_it_live_commits_and_saves():
    adapter, store, persistence, _e, _co, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION)
    run(configurator.set_binding(remote, "a", {"press": [{"trigger": "t"}]}))
    assert len(adapter.live()) == 1
    assert remote.bindings() == {"a": {"press": [{"trigger": "t"}]}}
    assert persistence.get("r1")["bindings"] == {"a": {"press": [{"trigger": "t"}]}}
    assert store.delayed


def test_a_refused_binding_changes_nothing_anywhere():
    adapter, store, persistence, _e, _co, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION)
    run(configurator.set_binding(remote, "a", {"press": [{"trigger": "t"}]}))
    saved = len(store.delayed)
    with pytest.raises(ConfigError):
        run(configurator.set_binding(remote, "a", {"press": [{"trigger": "bad"}]}))
    with pytest.raises(ConfigError):
        run(configurator.set_binding(remote, "zzz", {"press": [{"trigger": "t"}]}))
    assert remote.bindings() == {"a": {"press": [{"trigger": "t"}]}}
    assert adapter.live()[0].triggers == [{"trigger": "t"}]
    assert len(store.delayed) == saved


def test_set_mapping_validates_commits_and_saves():
    adapter, _s, persistence, _e, coordinator, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION)
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    assert on(remote).resolve("a").actions == GOOD
    assert persistence.get("r1")["mappings"] == {"a": {"actions": {"press": {"global": GOOD}}}}
    run(coordinator.press(on(remote), "a"))
    assert len(adapter.scripts) == 1  # built when saved, reused when pressed


def test_a_refused_mapping_changes_nothing_and_keeps_the_old_one_running():
    adapter, store, _p, _e, coordinator, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION)
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    saved = len(store.delayed)
    with pytest.raises(ConfigError):
        run(configurator.set_actions(remote, "a", {"press": [{"action": "bad.thing"}]}))
    assert on(remote).resolve("a").actions == GOOD
    assert len(store.delayed) == saved
    run(coordinator.press(on(remote), "a"))
    assert adapter.scripts[0].runs


def test_clearing_a_mapping_discards_its_script():
    adapter, _s, _p, _e, _co, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION)
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    run(configurator.set_actions(remote, "a", {"press": []}))
    assert adapter.scripts[0].unloaded
    assert on(remote).resolve("a") is None


def test_saving_clears_that_buttons_problem():
    adapter, _s, _p, _e, _co, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION, {"mappings": {"a": {"actions": {"press": {"global": [{"action": "bad.thing"}]}}}}})
    run(configurator.activate(remote))
    assert configurator.problems("r1")
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    assert configurator.problems("r1") == []


def test_deactivate_releases_everything_a_remote_made_live():
    adapter, _s, _p, _e, _co, _l, configurator = build()
    remote = QlickRemote("r1", DEFINITION)
    run(configurator.set_binding(remote, "a", {"press": [{"trigger": "t"}]}))
    run(configurator.set_actions(remote, "a", {"press": GOOD}))
    run(configurator.deactivate("r1"))
    assert adapter.live() == []
    assert all(s.unloaded for s in adapter.scripts)
    assert configurator.problems("r1") == []


# -- Qlick (the integration instance) ------------------------------------------------------------


def make_qlick(stored=None):
    adapter = FakeAdapter()
    store = FakeStore(stored)
    qlick = qlick_from(adapter, Persistence(store), {"tiny": DEFINITION})
    run(qlick.async_load())
    return qlick, adapter, store


def test_adding_a_remote_restores_its_saved_configuration():
    saved = {
        "version": 1,
        "remotes": {
            "r1": {
                "bindings": {"a": {"press": [{"trigger": "t"}]}},
                "mappings": {"a": {"actions": {"press": {"global": GOOD}}}},
            }
        },
    }
    qlick, adapter, _ = make_qlick(saved)
    remote = run(qlick.async_add_remote("r1", "tiny"))
    assert on(remote).resolve("a").actions == GOOD
    assert len(adapter.live()) == 1
    run(adapter.live()[0].fire())
    assert adapter.scripts[0].runs


def test_an_unknown_model_is_refused():
    qlick, *_ = make_qlick()
    with pytest.raises(ConfigError, match="no remote model"):
        run(qlick.async_add_remote("r1", "nope"))


def test_remotes_are_set_up_and_stopped_one_at_a_time():
    qlick, adapter, _ = make_qlick()
    one = run(qlick.async_add_remote("r1", "tiny"))
    two = run(qlick.async_add_remote("r2", "tiny"))
    run(qlick.configurator.set_binding(one, "a", {"press": [{"trigger": "t"}]}))
    run(qlick.configurator.set_binding(two, "a", {"press": [{"trigger": "t"}]}))
    run(qlick.async_remove_remote("r1"))
    assert qlick.remote("r1") is None
    assert qlick.remote_ids() == ["r2"]
    assert [r.name for r in adapter.live()] == ["Qlick r2 a press"]


def test_stopping_a_remote_keeps_its_saved_settings_and_deleting_removes_them():
    qlick, _a, store = make_qlick()
    remote = run(qlick.async_add_remote("r1", "tiny"))
    run(qlick.configurator.set_actions(remote, "a", {"press": GOOD}))
    run(qlick.async_remove_remote("r1"))
    assert qlick.persistence.get("r1") is not None
    again = run(qlick.async_add_remote("r1", "tiny"))
    assert on(again).resolve("a").actions == GOOD
    run(qlick.async_remove_remote("r1"))
    run(qlick.async_delete_remote_data("r1"))
    assert qlick.persistence.get("r1") is None
    assert "r1" not in store.saved[-1]["remotes"]


def test_adding_the_same_remote_twice_replaces_it_cleanly():
    qlick, adapter, _ = make_qlick()
    remote = run(qlick.async_add_remote("r1", "tiny"))
    run(qlick.configurator.set_binding(remote, "a", {"press": [{"trigger": "t"}]}))
    run(qlick.async_add_remote("r1", "tiny"))
    assert len(adapter.live()) == 1


def test_stop_releases_everything_and_writes():
    qlick, adapter, store = make_qlick()
    remote = run(qlick.async_add_remote("r1", "tiny"))
    run(qlick.configurator.set_binding(remote, "a", {"press": [{"trigger": "t"}]}))
    run(qlick.configurator.set_actions(remote, "a", {"press": GOOD}))
    run(qlick.async_stop())
    assert adapter.live() == []
    assert store.saved


def test_the_payload_is_what_the_panel_reads():
    qlick, *_ = make_qlick()
    remote = run(qlick.async_add_remote("r1", "tiny"))
    run(qlick.configurator.set_actions(remote, "a", {"press": GOOD}))
    shown = payload(qlick, qlick.remote("r1"), "Lounge")
    assert shown["name"] == "Lounge"
    assert shown["remote"]["id"] == "tiny"
    assert shown["mappings"] == {"a": {"actions": {"press": {"global": GOOD}}}}
    assert shown["problems"] == []


def test_owner_keys_do_not_collide_between_remotes_or_buttons():
    keys = {owner_for(r, s, b) for r in ("r1", "r2") for s in ("global",) for b in ("a", "b")}
    assert len(keys) == 4
