"""An activity's devices and its own actions: the model, storage, the Configurator, the commands."""

import pytest
from fakes import run
from test_activities import needs, remote_with
from test_model import tiny
from test_runtime import GOOD, build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.persistence import migrate
from qlick.qlick_remote import FIRST_ICONS, QlickRemote

TV, AMP = "media_player.tv", "switch.amp"


def test_devices_keep_their_order_without_doubles_and_survive_a_rename_and_a_restart():
    remote = remote_with("TV", "Music")
    assert remote.activity("tv").devices == ()
    remote.set_activity_devices("tv", needs(TV, AMP, TV))
    remote.rename_activity("tv", "Telly")
    assert remote.activity("tv").device_ids == (TV, AMP) and remote.activity("music").devices == ()
    again = QlickRemote("r1", tiny(), remote.to_saved())
    assert again.activities() == remote.activities()
    remote.set_activity_devices("tv", [])
    assert remote.activity("tv").devices == ()


def test_only_entity_ids_of_an_existing_activity_are_accepted():
    remote = remote_with("TV")
    remote.set_activity_devices("tv", needs(TV))
    for args in (("nope", needs(TV)), ("tv", TV), ("tv", None), ("tv", [TV]), ("tv", needs("tv")),
                 ("tv", needs(5)), ("tv", needs("a.b\n"))):
        with pytest.raises(ConfigError):
            remote.set_activity_devices(*args)
    assert remote.activity("tv").device_ids == (TV,)


def test_saved_devices_that_cannot_be_used_are_left_out():
    junk = [5, {}, {"entity_id": "tv"}, {"entity_id": TV}, {"entity_id": TV}, {"entity_id": ["x"]}]
    for devices, expected in ((junk, (TV,)), (None, ()), ("x", ())):
        saved = {"activities": [{"id": "tv", "name": "TV", "devices": devices}]}
        assert remote_with(config=saved).activity("tv").device_ids == expected


def test_version_3_activities_gain_an_empty_list_of_devices():
    activities = [{"id": "tv", "name": "TV"}, 5]
    data = migrate(3, {"version": 3, "remotes": {"r1": {"version": 3, "activities": activities, "bindings": {}}}})
    assert data == {"version": 8, "remotes": {"r1": {
        "version": 8, "icons": FIRST_ICONS, "activities": [{"id": "tv", "name": "TV", "icon": None, "devices": [], "startup": [], "shutdown": []}, 5], "bindings": {}}}}


def test_version_5_activities_gain_no_icon_and_keep_the_rest():
    tv = {"id": "tv", "name": "TV", "devices": [{"entity_id": TV, "ready": 40000}], "startup": [{"action": "a.b"}], "shutdown": []}
    data = migrate(5, {"version": 5, "remotes": {"r1": {"version": 5, "activities": [dict(tv)], "bindings": {}}}})
    assert data == {"version": 8, "remotes": {"r1": {"version": 8, "icons": FIRST_ICONS, "activities": [{**tv, "icon": None}], "bindings": {}}}}
    assert remote_with(config=data["remotes"]["r1"]).to_saved()["activities"] == [{**tv, "icon": None}]


def test_a_change_is_saved_and_a_refused_one_is_not():
    _a, store, persistence, *_, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_activity_devices(remote, "tv", needs(TV)))
    assert persistence.get("r1")["activities"][0]["devices"] == [{"entity_id": TV, "ready": "at_once"}]
    with pytest.raises(ConfigError):
        run(configurator.set_activity_devices(remote, "tv", needs("tv")))
    assert len(store.delayed) == 1


def test_the_command_sets_the_devices():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()
    msg = {"id": 1, "remote_id": "r1", "activity_id": "tv", "devices": needs(TV)}
    run(websocket_api.ws_devices_set(hass, conn, msg))
    assert conn.results[-1][1]["activities"][0]["devices"] == [{"entity_id": TV, "ready": "at_once"}]
    run(websocket_api.ws_devices_set(hass, conn, {**msg, "devices": needs("x")}))
    assert conn.errors[-1][1] == "invalid_config"


# -- when a device is ready ---------------------------------------------------------------------


def ready(remote, activity="tv"):
    return {d.entity_id: d.ready for d in remote.activity(activity).devices}


def test_each_device_says_when_it_is_ready_in_each_activity():
    remote = remote_with("TV", "Music")
    remote.set_activity_devices("tv", [{"entity_id": TV, "ready": 40_000}, {"entity_id": AMP}])
    assert ready(remote) == {TV: 40_000, AMP: "at_once"}
    remote.set_activity_devices("music", needs(TV))  # starts with a copy
    assert ready(remote, "music") == {TV: 40_000}
    remote.set_activity_devices("music", [{"entity_id": TV, "ready": 5000}])  # not linked
    remote.set_activity_devices("tv", needs(AMP, TV))  # another order keeps them
    assert ready(remote) == {AMP: "at_once", TV: 40_000}
    assert ready(remote, "music") == {TV: 5000}
    assert QlickRemote("r1", tiny(), remote.to_saved()).activities() == remote.activities()


@pytest.mark.parametrize("bad", [0, -1, 300_001, 1.5, True, None, "when_on", [1]])
def test_a_ready_rule_that_cannot_be_used_is_refused_and_not_loaded(bad):
    remote = remote_with("TV")
    with pytest.raises(ConfigError):
        remote.set_activity_devices("tv", [{"entity_id": TV, "ready": bad}])
    saved = {"activities": [{"id": "tv", "name": "TV", "devices": [{"entity_id": TV, "ready": bad}]}]}
    assert ready(remote_with(config=saved)) == {TV: "at_once"}


# -- what runs when it starts and ends --------------------------------------------------------------


def test_startup_and_shutdown_actions_are_kept_apart_and_copied():
    remote = remote_with("TV")
    actions = [{"action": "x.y", "data": {"n": 1}}]
    remote.set_activity_actions("tv", "startup", actions)
    actions[0]["data"]["n"] = 2
    remote.activity("tv").action_lists()["startup"][0]["data"]["n"] = 3
    assert remote.activity("tv").action_lists() == {"startup": [{"action": "x.y", "data": {"n": 1}}]}
    assert QlickRemote("r1", tiny(), remote.to_saved()).activities() == remote.activities()
    for args in (("nope", "startup", []), ("tv", "global", []), ("tv", ["x"], []), ("tv", "startup", [5]), ("tv", "startup", None)):
        with pytest.raises(ConfigError):
            remote.set_activity_actions(*args)


def test_saved_actions_that_cannot_be_used_are_left_out():
    saved = {"activities": [{"id": "tv", "name": "TV", "startup": "x", "shutdown": [5]}]}
    assert remote_with(config=saved).activity("tv").action_lists() == {}


def test_changing_the_actions_builds_saves_and_discards_the_script():
    adapter, store, persistence, *_, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_activity_actions(remote, "tv", "startup", GOOD))
    assert persistence.get("r1")["activities"][0]["startup"] == GOOD
    with pytest.raises(ConfigError):
        run(configurator.set_activity_actions(remote, "tv", "startup", [{"action": "bad.x"}]))
    assert len(store.delayed) == 1 and not adapter.scripts[0].unloaded
    run(configurator.set_activity_actions(remote, "tv", "startup", []))
    assert adapter.scripts[0].unloaded and remote.activity("tv").startup == []


def test_actions_refused_at_the_start_are_reported_until_fixed_or_deleted():
    bad = [{"action": "bad.x"}]
    config = {"activities": [{"id": "tv", "name": "TV", "startup": bad, "shutdown": bad}]}
    *_, configurator = build()
    remote = remote_with(config=config)
    run(configurator.activate(remote))
    found = configurator.problems("r1")
    assert [(p["where"], p["kind"], p["scope"], p["button"], p["text"]) for p in found] == [
        ("activities.tv.startup", "startup", "tv", None, "bad action"),
        ("activities.tv.shutdown", "shutdown", "tv", None, "bad action"),
    ]
    run(configurator.set_activity_actions(remote, "tv", "startup", GOOD))
    assert [p["kind"] for p in configurator.problems("r1")] == ["shutdown"]
    run(configurator.delete_activity(remote, "tv"))
    assert configurator.problems("r1") == []


def test_the_command_sets_the_actions_and_missing_things_are_reported():
    q, adapter, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    adapter.missing_in_script = lambda _script: ["missing_entity"]
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()
    msg = {"id": 1, "remote_id": "r1", "activity_id": "tv", "phase": "shutdown", "actions": GOOD}
    run(websocket_api.ws_activity_actions_set(hass, conn, msg))
    assert conn.results[-1][1]["activities"][0]["shutdown"] == GOOD
    assert [p["where"] for p in conn.results[-1][1]["problems"]] == ["activities.tv.shutdown"]
    run(websocket_api.ws_activity_actions_set(hass, conn, {**msg, "phase": "x"}))
    assert conn.errors[-1][1] == "invalid_config"
