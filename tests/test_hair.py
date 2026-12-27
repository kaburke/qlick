"""Importing triggers from a HAIR remote."""

import sys
from types import SimpleNamespace

from fakes import FakeAdapter, FakeStore, qlick_from, run

from qlick import hair_import, websocket_api
from qlick.definition import load_definition
from qlick.ha.hair import HaHair
from qlick.persistence import Persistence

from pathlib import Path

HARMONY = load_definition(
    Path(__file__).resolve().parent.parent / "custom_components" / "qlick" / "remotes" / "harmony_one.json"
)


def trig(name, entity=None):
    return {"name": name, "entity_id": entity or "event.x_" + name.lower().replace(" ", "_") + "_signal"}


# -- the rules ---------------------------------------------------------------------------


def test_trigger_names_come_out_of_signal_entity_names():
    assert hair_import.trigger_name("Play - Signal") == "Play"
    assert hair_import.trigger_name("Onkyo Ctrl Remote Play - Signal", "Onkyo Ctrl Remote") == "Play"
    assert hair_import.trigger_name("Play - Button") is None
    assert hair_import.trigger_name("Last pressed") is None
    assert hair_import.trigger_name(" - Signal") is None


def test_names_are_compared_loosely():
    n = hair_import.normalise
    assert n("Volume up") == n("volume_up") == n("VOLUME  UP")
    assert n("Five") == n("5")
    assert n("Page-Down") == n("page down")


def test_buttons_match_by_label_or_id_and_digit_words():
    triggers = [trig("Play"), trig("Five"), trig("vol_up"), trig("Mute"), trig("OK"), trig("Banana")]
    got = hair_import.propose(HARMONY.buttons, triggers)
    assert got["play"] == triggers[0]["entity_id"]
    assert got["num_5"] == triggers[1]["entity_id"]
    assert got["vol_up"] == triggers[2]["entity_id"]
    assert got["mute"] == triggers[3]["entity_id"]
    assert got["ok"] == triggers[4]["entity_id"]
    assert len(got) == 5  # Banana matches nothing


def test_a_name_that_fits_two_triggers_is_not_guessed():
    got = hair_import.propose(HARMONY.buttons, [trig("Play", "event.a"), trig("play", "event.b")])
    assert "play" not in got


def test_the_trigger_is_a_plain_state_trigger_on_the_entity():
    assert hair_import.trigger_config("event.x") == {"trigger": "state", "entity_id": "event.x"}


# -- reading HAIR's remotes from the registries --------------------------------------------------


def entity(entity_id, name, device_id="d1", platform="hair", disabled=None, domain="event", original=None):
    return SimpleNamespace(
        entity_id=entity_id, name=name, original_name=original, device_id=device_id,
        platform=platform, disabled_by=disabled, domain=domain,
    )


def read(entities, devices):
    sys.modules["homeassistant.helpers.entity_registry"].known = entities
    sys.modules["homeassistant.helpers.device_registry"].known = devices
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda eid: None))
    return HaHair(hass).hair_remotes()


def test_hair_remotes_are_found_from_the_signal_entities():
    devices = {
        "d1": SimpleNamespace(id="d1", name="Onkyo Ctrl Remote", name_by_user=None),
        "d2": SimpleNamespace(id="d2", name="HAIR Triggers", name_by_user=None),
    }
    entities = [
        entity("event.o_play_signal", "Play - Signal"),
        entity("event.o_play_button", "Play - Button"),
        entity("event.o_last_pressed", "Last pressed"),
        entity("event.o_1_signal", None, original="1 - Signal"),
        entity("event.t_tv_power_signal", "TV Power - Signal", device_id="d2"),
        entity("event.other_signal", "Play - Signal", platform="something_else"),
        entity("event.off_signal", "Off - Signal", disabled="user"),
        entity("sensor.o_x_signal", "X - Signal", domain="sensor"),
        entity("event.nodevice_signal", "Y - Signal", device_id=None),
    ]
    got = read(entities, devices)
    assert [r["name"] for r in got] == ["HAIR Triggers", "Onkyo Ctrl Remote"]
    onkyo = got[1]
    assert onkyo["id"] == "d1"
    assert [t["name"] for t in onkyo["triggers"]] == ["1", "Play"]
    assert onkyo["triggers"][1]["entity_id"] == "event.o_play_signal"


def test_no_hair_means_no_remotes():
    assert read([], {}) == []


def test_a_renamed_device_uses_the_users_name():
    devices = {"d1": SimpleNamespace(id="d1", name="Onkyo Ctrl Remote", name_by_user="Lounge")}
    got = read([entity("event.a_signal", "Lounge Play - Signal")], devices)
    assert got[0]["name"] == "Lounge"
    assert got[0]["triggers"][0]["name"] == "Play"


# -- the import itself -------------------------------------------------------------------------------


def make():
    adapter = FakeAdapter()
    adapter.hair = [
        {"id": "h1", "name": "Onkyo Ctrl Remote", "triggers": [
            trig("Play", "event.p"), trig("Five", "event.f"), trig("Banana", "event.b")]},
    ]
    q = qlick_from(adapter, Persistence(FakeStore()), {"harmony_one": HARMONY})
    run(q.async_load())
    run(q.async_add_remote("r1", "harmony_one"))
    return q, adapter


def test_the_proposal_is_by_name():
    q, _ = make()
    assert q.hair_importer.propose(q.remote("r1"), "h1") == {"play": "event.p", "num_5": "event.f"}


def test_importing_none_removes_the_triggers_of_a_button():
    q, _ = make()
    run(q.hair_importer.apply(q.remote("r1"), "h1", {"play": "event.p", "num_5": "event.f"}))
    assert run(q.hair_importer.apply(q.remote("r1"), "h1", {"play": None, "num_5": ""})) == {}
    assert set(q.remote("r1").bindings()) == {"num_5"}


def test_importing_saves_ordinary_bindings_and_attaches_them():
    q, adapter = make()
    failed = run(q.hair_importer.apply(q.remote("r1"), "h1", {"play": "event.p", "num_5": "event.f", "mute": ""}))
    assert failed == {}
    assert q.remote("r1").bindings() == {
        "play": [{"trigger": "state", "entity_id": "event.p"}],
        "num_5": [{"trigger": "state", "entity_id": "event.f"}],
    }
    assert len(adapter.live()) == 2
    assert q.persistence.get("r1")["bindings"].keys() == {"play", "num_5"}


def test_a_refused_trigger_fails_only_that_button():
    q, adapter = make()
    adapter.hair[0]["triggers"].append(trig("bad one", "event.bad"))
    failed = run(q.hair_importer.apply(q.remote("r1"), "h1", {"play": "event.p", "mute": "event.bad"}))
    assert list(failed) == ["mute"]
    assert list(q.remote("r1").bindings()) == ["play"]


def test_an_entity_from_another_remote_is_refused():
    q, _ = make()
    failed = run(q.hair_importer.apply(q.remote("r1"), "h1", {"play": "light.kitchen"}))
    assert "not a trigger" in failed["play"]
    assert q.remote("r1").bindings() == {}


def test_an_unknown_hair_remote_is_an_error():
    q, _ = make()
    import pytest
    from qlick.errors import ConfigError
    with pytest.raises(ConfigError):
        q.hair_importer.propose(q.remote("r1"), "nope")


def test_a_button_not_on_the_remote_fails_on_its_own():
    q, _ = make()
    failed = run(q.hair_importer.apply(q.remote("r1"), "h1", {"nope": "event.p", "play": "event.p"}))
    assert list(failed) == ["nope"]
    assert "play" in q.remote("r1").bindings()


def test_without_hair_the_list_is_empty():
    q, adapter = make()
    adapter.hair = []
    assert q.hair_importer.hair_remotes() == []


# -- the websocket commands ----------------------------------------------------------------------------


class Connection:
    def __init__(self):
        self.results, self.errors = [], []

    def send_result(self, msg_id, result):
        self.results.append(result)

    def send_error(self, msg_id, code, message):
        self.errors.append(code)


def hass_for(q):
    entry = SimpleNamespace(entry_id="r1", title="Lounge")
    return SimpleNamespace(
        data={"qlick": q},
        config_entries=SimpleNamespace(async_get_entry=lambda i: entry if i == "r1" else None),
    )


def test_the_commands_list_propose_and_import():
    q, _ = make()
    hass, conn = hass_for(q), Connection()
    run(websocket_api.ws_hair_remotes(hass, conn, {"id": 1}))
    assert conn.results[0]["remotes"][0]["id"] == "h1"
    run(websocket_api.ws_hair_propose(hass, conn, {"id": 2, "remote_id": "r1", "hair_id": "h1"}))
    assert conn.results[1]["matches"] == {"play": "event.p", "num_5": "event.f"}
    run(websocket_api.ws_hair_import(hass, conn, {"id": 3, "remote_id": "r1", "hair_id": "h1", "picks": {"play": "event.p", "mute": "event.zzz"}}))
    reply = conn.results[2]
    assert list(reply["bindings"]) == ["play"]
    assert list(reply["failed"]) == ["mute"]
    assert reply["name"] == "Lounge"


def test_a_command_about_an_unknown_hair_remote_is_an_error():
    q, _ = make()
    hass, conn = hass_for(q), Connection()
    run(websocket_api.ws_hair_propose(hass, conn, {"id": 2, "remote_id": "r1", "hair_id": "nope"}))
    run(websocket_api.ws_hair_import(hass, conn, {"id": 3, "remote_id": "r1", "hair_id": "nope", "picks": {}}))
    assert conn.errors == ["invalid_config", "invalid_config"]
