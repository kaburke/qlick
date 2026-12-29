"""The current activity, switching, and the `remote` entity that shows and changes it."""

from types import SimpleNamespace

import pytest
from fakes import run
from homeassistant.exceptions import ServiceValidationError
from test_activities import remote_with
from test_runtime import GOOD, build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick import remote as platform
from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.qlick_remote import QlickRemote


def make_entity(*activities):
    adapter, _s, _p, _e, coordinator, *_ = build()
    remote = remote_with(*activities)
    return platform.QlickRemoteEntity(remote, coordinator), remote, adapter


# -- the current activity ----------------------------------------------------------------


def test_a_remote_starts_off_and_activate_changes_that():
    remote = remote_with("TV", "Music")
    assert remote.current_activity is None and remote.last_activity is None
    remote.activate("music")
    assert remote.current_activity.name == "Music"
    remote.activate(None)
    assert remote.current_activity is None and remote.last_activity.id == "music"
    with pytest.raises(ConfigError):
        remote.activate("nope")


def test_the_default_is_the_last_used_then_the_first():
    remote = remote_with()
    assert remote.default_activity is None
    remote.add_activity("TV")
    remote.add_activity("Music")
    assert remote.default_activity.id == "tv"
    remote.activate("music")
    remote.activate(None)
    assert remote.default_activity.id == "music"
    remote.delete_activity("music")
    assert remote.default_activity.id == "tv"


def test_an_activity_is_found_by_id_or_name():
    remote = remote_with("Watch TV")
    remote.rename_activity("watch_tv", "Telly")
    assert remote.find_activity("watch_tv") == remote.find_activity("Telly")
    assert remote.find_activity("Watch TV") is None


def test_the_current_activity_cannot_be_deleted_under_the_remote():
    remote = remote_with("TV")
    remote.activate("tv")
    with pytest.raises(ConfigError):
        remote.delete_activity("tv")
    assert remote.current_activity.id == "tv"


def rebuilt(remote, **state):
    """A QlickRemote built from what this one saves, as after a restart."""
    saved = remote.to_saved()
    saved["state"].update(state)
    return QlickRemote(remote.id, remote.definition, saved)


def test_the_current_and_last_activity_survive_a_restart():
    remote = remote_with("TV", "Music")
    remote.activate("music")
    remote.rename_activity("music", "Radio")
    assert rebuilt(remote).current_activity.name == "Radio"
    remote.activate(None)
    assert rebuilt(remote).current_activity is None
    assert rebuilt(remote).last_activity.id == "music"


def test_a_saved_activity_that_is_gone_means_off():
    remote = remote_with("TV", "Music")
    for junk in ("gone", 5, ["x"], None):
        found = rebuilt(remote, current_activity=junk, last_activity=junk)
        assert found.current_activity is None and found.last_activity is None
    remote.activate("music")
    remote.activate("tv")
    remote.delete_activity("music")
    assert rebuilt(remote, last_activity="music").last_activity.id == "tv"


def test_a_failing_subscriber_does_not_stop_the_others_or_the_change(caplog):
    remote, seen = remote_with("TV"), []

    def fails():
        raise RuntimeError("broken subscriber")

    remote.subscribe(fails)
    remote.subscribe(lambda: seen.append(1))
    remote.activate("tv")
    assert remote.current_activity.id == "tv" and seen == [1]
    assert "broken subscriber" in caplog.text


# -- switching -----------------------------------------------------------------------------


def test_the_current_activity_starts_again_but_off_in_off_has_nothing_to_do():
    *_, coordinator, _l, _c = build()
    remote = remote_with("TV")
    seen = []
    remote.subscribe(lambda: remote.switching or seen.append(remote.current_activity))
    for target in (None, "tv", "tv", None, None):
        run(coordinator.switch(remote, target))
    assert [a and a.id for a in seen] == ["tv", "tv", None]
    with pytest.raises(ConfigError):
        run(coordinator.switch(remote, "nope"))


def test_a_switch_saves_the_current_activity_beside_the_configuration():
    _a, store, persistence, _e, coordinator, *_ = build()
    remote = remote_with("TV")
    run(coordinator.switch(remote, "tv"))
    assert persistence.get("r1") == remote.to_saved()
    assert persistence.get("r1")["state"] == {"current_activity": "tv", "last_activity": "tv"}
    run(coordinator.switch(remote, "tv"))  # starting it again changes nothing that is saved
    assert store.delayed[-1] == store.delayed[0]


def test_reloading_a_remote_keeps_its_current_activity():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    run(q.coordinator.switch(remote, "tv"))
    assert run(q.async_add_remote("r1", "tiny")).current_activity.id == "tv"


def test_deleting_the_current_activity_turns_the_remote_off_first():
    q, *_ = make_qlick()
    remote = run(q.async_add_remote("r1", "tiny"))
    run(q.configurator.add_activity(remote, "TV"))
    run(q.coordinator.switch(remote, "tv"))
    seen = []
    remote.subscribe(
        lambda: remote.switching or seen.append((remote.current_activity, len(remote.activities())))
    )
    conn = Connection()
    msg = {"id": 1, "remote_id": "r1", "activity_id": "tv"}
    run(websocket_api.ws_activity_delete(hass_with(entry("r1"), qlick=q), conn, msg))
    assert conn.results[0][1]["activities"] == []
    assert seen == [(None, 1), (None, 0)]


# -- the entity ------------------------------------------------------------------------------


def test_the_platform_adds_one_entity_on_the_remotes_device():
    q, *_ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    added = []
    run(platform.async_setup_entry(hass_with(qlick=q), entry("r1"), added.extend))
    assert [e._attr_unique_id for e in added] == ["r1"]
    assert added[0]._attr_device_info["identifiers"] == {("qlick", "r1")}


def test_it_shows_names_and_is_on_while_an_activity_is_current():
    ent, remote, _ = make_entity("TV", "Music")
    assert (ent.is_on, ent.current_activity, ent.activity_list) == (False, None, ["TV", "Music"])
    remote.activate("music")
    assert (ent.is_on, ent.current_activity) == (True, "Music")
    assert ent.extra_state_attributes == {
        "last_activity": "Music", "switching": False, "model": "tiny", "own_buttons": [],
    }


def test_the_entity_shows_the_own_buttons_and_says_when_they_change():
    ent, remote, _ = make_entity()
    shown = lambda: [b["name"] for b in ent.extra_state_attributes["own_buttons"]]
    seen = []
    remote.subscribe(lambda: seen.append(shown()))
    remote.add_button("Netflix")
    remote.add_button("Lights")
    remote.move_button("lights", 0)
    remote.rename_button("lights", "Lamps")
    remote.delete_button("netflix")
    assert seen == [["Netflix"], ["Netflix", "Lights"], ["Lights", "Netflix"], ["Lamps", "Netflix"], ["Lamps"]]
    assert ent.extra_state_attributes["own_buttons"] == [{"id": "lights", "name": "Lamps", "icon": None}]
    remote.set_switch("lights", None)
    assert ent.extra_state_attributes["own_buttons"] == [{"id": "lights", "name": "Lamps", "icon": "mdi:power"}]


def test_turn_on_takes_a_name_an_id_or_nothing():
    ent, remote, _ = make_entity("TV", "Music")
    for kwargs, expected in (({"activity": "Music"}, "music"), ({"activity": "tv"}, "tv")):
        run(ent.async_turn_on(**kwargs))
        assert remote.current_activity.id == expected
    run(ent.async_turn_off())
    assert not ent.is_on
    run(ent.async_turn_on())
    assert remote.current_activity.id == "tv"
    with pytest.raises(ServiceValidationError):
        run(ent.async_turn_on(activity="Nope"))


def test_turn_on_without_any_activities_does_nothing():
    ent, *_ = make_entity()
    run(ent.async_turn_on())
    assert not ent.is_on


def test_any_change_writes_the_state_until_the_entity_is_removed():
    ent, remote, _ = make_entity("TV")
    run(ent.async_added_to_hass())
    remote.activate("tv")
    remote.rename_activity("tv", "Telly")
    assert ent.written == ["TV", "Telly"]
    for fn in ent.on_remove:
        fn()
    remote.activate(None)
    assert len(ent.written) == 2


def test_send_command_presses_buttons_in_order():
    ent, remote, _ = make_entity()
    pressed = []

    async def press(_remote, button, source, context=None, gesture=None):
        pressed.append((button, source, gesture))

    ent._coordinator = SimpleNamespace(press=press)
    run(ent.async_send_command(["a", "b"], num_repeats=2, delay_secs=0))
    assert pressed == [(b, "entity", "press") for b in ("a", "b", "a", "b")]


def test_send_command_with_a_hold_time_holds_the_buttons():
    ent, remote, adapter = make_entity("TV")
    remote.activate("tv")
    remote.set_actions("a", {"press": [{"action": "p.p"}]})
    remote.set_actions("a", {"hold": [{"action": "h.h"}]})
    for hold_secs in (0, 0.0, 0.1, 1):  # Home Assistant always sends it; 0 is its default
        run(ent.async_send_command(["a"], hold_secs=hold_secs))
    run(ent.async_send_command(["a"]))
    assert {s.name.split("/")[-1]: len(s.runs) for s in adapter.scripts} == {"press": 3, "hold": 2}


def test_an_unknown_button_is_refused_before_anything_is_pressed():
    ent, remote, adapter = make_entity("TV")
    remote.set_actions("a", {"press": GOOD})
    with pytest.raises(ServiceValidationError):
        run(ent.async_send_command(["a", "zzz"], delay_secs=0))
    assert adapter.scripts == []
