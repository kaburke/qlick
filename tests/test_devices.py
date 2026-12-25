"""The devices of an activity: the model, storage, the Configurator and the command."""

import pytest
from fakes import run
from test_activities import remote_with
from test_model import tiny
from test_runtime import build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.persistence import migrate
from qlick.qlick_remote import QlickRemote

TV, AMP = "media_player.tv", "switch.amp"


def test_devices_keep_their_order_without_doubles_and_survive_a_rename_and_a_restart():
    remote = remote_with("TV", "Music")
    assert remote.activity("tv").devices == ()
    remote.set_activity_devices("tv", [TV, AMP, TV])
    remote.rename_activity("tv", "Telly")
    assert remote.activity("tv").devices == (TV, AMP) and remote.activity("music").devices == ()
    again = QlickRemote("r1", tiny(), remote.to_saved())
    assert again.activities() == remote.activities()
    remote.set_activity_devices("tv", [])
    assert remote.activity("tv").devices == ()


def test_only_entity_ids_of_an_existing_activity_are_accepted():
    remote = remote_with("TV")
    remote.set_activity_devices("tv", [TV])
    for args in (("nope", [TV]), ("tv", TV), ("tv", None), ("tv", ["tv"]), ("tv", [5]), ("tv", ["a.b\n"])):
        with pytest.raises(ConfigError):
            remote.set_activity_devices(*args)
    assert remote.activity("tv").devices == (TV,)


def test_saved_devices_that_cannot_be_used_are_left_out():
    junk = [5, {}, {"entity_id": "tv"}, {"entity_id": TV}, {"entity_id": TV}, {"entity_id": ["x"]}]
    for devices, expected in ((junk, (TV,)), (None, ()), ("x", ())):
        saved = {"activities": [{"id": "tv", "name": "TV", "devices": devices}]}
        assert remote_with(config=saved).activity("tv").devices == expected


def test_version_3_activities_gain_an_empty_list_of_devices():
    activities = [{"id": "tv", "name": "TV"}, 5]
    data = migrate(3, {"version": 3, "remotes": {"r1": {"version": 3, "activities": activities, "bindings": {}}}})
    assert data == {"version": 4, "remotes": {"r1": {
        "version": 4, "activities": [{"id": "tv", "name": "TV", "devices": []}, 5], "bindings": {}}}}


def test_a_change_is_saved_and_a_refused_one_is_not():
    _a, store, persistence, *_, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_activity_devices(remote, "tv", [TV]))
    assert persistence.get("r1")["activities"][0]["devices"] == [{"entity_id": TV}]
    with pytest.raises(ConfigError):
        run(configurator.set_activity_devices(remote, "tv", ["tv"]))
    assert len(store.delayed) == 1


def test_the_command_sets_the_devices():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()
    msg = {"id": 1, "remote_id": "r1", "activity_id": "tv", "devices": [TV]}
    run(websocket_api.ws_devices_set(hass, conn, msg))
    assert conn.results[-1][1]["activities"][0]["devices"] == [{"entity_id": TV}]
    run(websocket_api.ws_devices_set(hass, conn, {**msg, "devices": ["x"]}))
    assert conn.errors[-1][1] == "invalid_config"
