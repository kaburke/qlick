"""Importing triggers from a trigger source, and HAIR as one."""

import sys
from types import SimpleNamespace

from fakes import FakeAdapter, FakeStore, qlick_from, run

from qlick import names, trigger_import, websocket_api
from qlick.definition import load_definition
from qlick.ha.hair import HaHair, button_name
from qlick.persistence import Persistence
from qlick.trigger_import import Choice, SourceButton, SourceRemote
from qlick.trigger_importer import Pick

from pathlib import Path

HARMONY = load_definition(
    Path(__file__).resolve().parent.parent / "custom_components" / "qlick" / "remotes" / "harmony_one.json"
)


def src(name, id=None, choices=tuple(Choice)):
    """A source button. Its triggers are not HAIR's: the importer must not care."""
    id = id or "x_" + name.lower().replace(" ", "_")
    t = lambda kind: [{"trigger": kind, "of": id}]
    sets = {
        Choice.PRESS: {"press": t("heard")},
        Choice.REPEAT: {"press": t("heard"), "hold": t("again")},
        Choice.HOLD: {"press": t("short"), "hold": t("long")},
    }
    return SourceButton(id, name, {c: sets[c] for c in choices})


# -- the rules ---------------------------------------------------------------------------


def test_hair_names_come_out_of_signal_entity_names():
    assert button_name("Play - Signal") == "Play"
    assert button_name("Onkyo Ctrl Remote Play - Signal", "Onkyo Ctrl Remote") == "Play"
    assert button_name("Play - Button") is None
    assert button_name("Last pressed") is None
    assert button_name(" - Signal") is None


def test_names_are_compared_loosely():
    n = names.normalise
    assert n("Volume up") == n("volume_up") == n("VOLUME  UP")
    assert n("Five") == n("5")
    assert n("Page-Down") == n("page down")


def test_buttons_match_by_label_or_id_and_digit_words():
    offered = [src("Play"), src("Five"), src("vol_up"), src("Mute"), src("OK"), src("Banana")]
    assert trigger_import.propose(HARMONY.buttons, offered) == {
        "play": "x_play", "num_5": "x_five", "vol_up": "x_vol_up", "mute": "x_mute", "ok": "x_ok",
    }


def test_a_name_that_fits_two_source_buttons_is_not_guessed():
    assert trigger_import.propose(HARMONY.buttons, [src("Play", "a"), src("play", "b")]) == {}


def test_a_name_that_fits_two_buttons_is_not_guessed():
    twins = [names.Button("a", "Play", "g"), names.Button("play", "B", "g"), names.Button("c", "Stop", "g")]
    assert trigger_import.propose(twins, [src("Play"), src("Stop")]) == {"c": "x_stop"}


# -- reading HAIR's remotes from the registries --------------------------------------------------


def entity(entity_id, name, device_id="d1", platform="hair", disabled=None, domain="event", original=None, unique=None):
    return SimpleNamespace(
        unique_id=unique or entity_id,
        entity_id=entity_id, name=name, original_name=original, device_id=device_id,
        platform=platform, disabled_by=disabled, domain=domain,
    )


def read(entities, devices):
    sys.modules["homeassistant.helpers.entity_registry"].known = entities
    sys.modules["homeassistant.helpers.device_registry"].known = devices
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda eid: None))
    return HaHair(hass).source_remotes()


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
    assert [r.name for r in got] == ["HAIR Triggers", "Onkyo Ctrl Remote"]
    onkyo = got[1]
    assert onkyo.id == "d1"
    assert [b.name for b in onkyo.buttons] == ["1", "Play"]


def hair_button(*entities):
    devices = {"d1": SimpleNamespace(id="d1", name="Onkyo", name_by_user=None)}
    ((only,),) = [r.buttons for r in read(list(entities), devices)]
    return only


SIGNAL = entity("event.vol_signal", "Volume up - Signal", unique="hair_trigger_1")
PRESSED = {"trigger": "state", "entity_id": "event.vol_signal"}


def test_a_hair_button_offers_its_signal_and_what_its_button_adds():
    # the Button is found by its id, so it can have any name
    got = hair_button(SIGNAL, entity("event.held", "Louder", unique="hair_trigger_1_button"))
    held = {"trigger": "button.held", "target": {"entity_id": "event.held"}}
    assert got.sets == {
        "press": {"press": [PRESSED]},
        "repeat": {"press": [PRESSED], "hold": [{**held, "options": {"interval": {"milliseconds": 50}}}]},
        # the Signal would also fire at the start of a hold; the options are what HA's editor would add
        "hold": {
            "press": [{"trigger": "button.pressed", "target": {"entity_id": "event.held"}, "options": {"press_count": "1"}}],
            "hold": [{**held, "options": {}}],
        },
    }


def test_a_hair_button_without_a_usable_button_entity_can_only_be_pressed():
    disabled = entity("event.held", "Volume up - Button", unique="hair_trigger_1_button", disabled="user")
    other = entity("event.other", "Mute - Button", unique="hair_trigger_2_button")
    for more in ([], [disabled], [other]):
        got = hair_button(SIGNAL, *more)
        assert got.sets == {"press": {"press": [PRESSED]}}


def test_no_hair_means_no_remotes():
    assert read([], {}) == []


def test_a_renamed_device_uses_the_users_name():
    devices = {"d1": SimpleNamespace(id="d1", name="Onkyo Ctrl Remote", name_by_user="Lounge")}
    got = read([entity("event.a_signal", "Lounge Play - Signal")], devices)
    assert got[0].name == "Lounge"
    assert got[0].buttons[0].name == "Play"


# -- the import itself -------------------------------------------------------------------------------


def make():
    adapter = FakeAdapter()
    adapter.sources = [SourceRemote("h1", "Onkyo Ctrl Remote", (
        src("Play", "p"), src("Five", "f", [Choice.PRESS]), src("Banana", "b", [Choice.REPEAT]), src("bad one", "bad")))]
    q = qlick_from(adapter, Persistence(FakeStore()), {"harmony_one": HARMONY})
    run(q.async_load())
    run(q.async_add_remote("r1", "harmony_one"))
    return q, adapter


def test_the_proposal_is_by_name():
    q, _ = make()
    assert q.trigger_importer.propose(q.remote("r1"), "h1") == {"play": "p", "num_5": "f"}


def test_importing_none_removes_the_triggers_of_a_button():
    q, _ = make()
    run(q.trigger_importer.apply(q.remote("r1"), "h1", {"play": Pick("p"), "num_5": Pick("f")}))
    assert run(q.trigger_importer.apply(q.remote("r1"), "h1", {"play": None})) == {}
    assert set(q.remote("r1").bindings()) == {"num_5"}


def test_importing_saves_ordinary_bindings_and_attaches_them():
    q, adapter = make()
    failed = run(q.trigger_importer.apply(q.remote("r1"), "h1", {"play": Pick("p"), "num_5": Pick("f")}))
    assert failed == {}
    assert q.remote("r1").bindings() == {
        "play": {"press": [{"trigger": "heard", "of": "p"}]},
        "num_5": {"press": [{"trigger": "heard", "of": "f"}]},
    }
    assert len(adapter.live()) == 2
    assert q.persistence.get("r1")["bindings"].keys() == {"play", "num_5"}


def test_a_button_gets_the_set_of_triggers_for_the_choice_in_place_of_all_it_had():
    q, _ = make()
    r = q.remote("r1")
    for choice, kinds in (
        ("repeat", {"press": "heard", "hold": "again"}), ("hold", {"press": "short", "hold": "long"}), ("press", {"press": "heard"})):
        assert run(q.trigger_importer.apply(r, "h1", {"play": Pick("p", choice)})) == {}
        assert {gesture: t["trigger"] for gesture, (t,) in r.bindings()["play"].items()} == kinds


def test_what_the_source_does_not_support_is_refused():
    q, _ = make()
    failed = run(q.trigger_importer.apply(q.remote("r1"), "h1", {"num_5": Pick("f", "hold"), "mute": Pick("b"), "play": Pick("p", "zzz")}))
    assert list(failed) == ["num_5", "mute", "play"] and "doesn't support" in failed["num_5"]
    assert q.remote("r1").bindings() == {}


def test_a_refused_trigger_fails_only_that_button():
    q, _ = make()
    failed = run(q.trigger_importer.apply(q.remote("r1"), "h1", {"play": Pick("p"), "mute": Pick("bad")}))
    assert list(failed) == ["mute"]
    assert list(q.remote("r1").bindings()) == ["play"]


def test_a_button_of_another_remote_is_refused():
    q, _ = make()
    failed = run(q.trigger_importer.apply(q.remote("r1"), "h1", {"play": Pick("light.kitchen")}))
    assert "not a button" in failed["play"]
    assert q.remote("r1").bindings() == {}


def test_an_unknown_source_remote_is_an_error():
    q, _ = make()
    import pytest
    from qlick.errors import ConfigError
    with pytest.raises(ConfigError):
        q.trigger_importer.propose(q.remote("r1"), "nope")


def test_a_button_not_on_the_remote_fails_on_its_own():
    q, _ = make()
    failed = run(q.trigger_importer.apply(q.remote("r1"), "h1", {"nope": Pick("p"), "play": Pick("p")}))
    assert list(failed) == ["nope"]
    assert "play" in q.remote("r1").bindings()


def test_without_a_source_the_list_is_empty():
    q, adapter = make()
    adapter.sources = []
    assert q.trigger_importer.source_remotes() == []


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
    run(websocket_api.ws_import_remotes(hass, conn, {"id": 1}))
    assert conn.results[0]["remotes"][0]["buttons"][:2] == [
        {"id": "p", "name": "Play", "choices": ["press", "repeat", "hold"]},
        {"id": "f", "name": "Five", "choices": ["press"]},
    ]
    run(websocket_api.ws_import_propose(hass, conn, {"id": 2, "remote_id": "r1", "source_id": "h1"}))
    assert conn.results[1]["matches"] == {"play": "p", "num_5": "f"}
    run(websocket_api.ws_import_apply(hass, conn, {"id": 3, "remote_id": "r1", "source_id": "h1", "picks": {
        "play": {"source_button": "p", "choice": "hold"}, "mute": {"source_button": "zzz", "choice": "press"}, "stop": None}}))
    reply = conn.results[2]
    assert {b: list(t) for b, t in reply["bindings"].items()} == {"play": ["press", "hold"]}
    assert list(reply["failed"]) == ["mute"]
    assert reply["name"] == "Lounge"


def test_a_command_about_an_unknown_source_remote_is_an_error():
    q, _ = make()
    hass, conn = hass_for(q), Connection()
    run(websocket_api.ws_import_propose(hass, conn, {"id": 2, "remote_id": "r1", "source_id": "nope"}))
    run(websocket_api.ws_import_apply(hass, conn, {"id": 3, "remote_id": "r1", "source_id": "nope", "picks": {}}))
    assert conn.errors == ["invalid_config", "invalid_config"]


def test_a_switch_button_that_repeats_is_a_problem():
    q, _ = make()
    r, c = q.remote("r1"), q.configurator

    def problems():
        return [(p["where"], p["category"]) for p in q.health_check.problems(r)]

    held = {"trigger": "button.held", "target": {"entity_id": "event.x"}, "options": {"interval": {"milliseconds": 50}}}
    run(c.set_binding(r, "up", {"press": [{"trigger": "press"}, held]}))
    assert problems() == [] and q.health_check.repeating(r) == ["up"]
    run(c.set_switch(r, "up", None))
    assert problems() == [("bindings.up.press", "repeats")]
    for harmless in ({**held, "enabled": False}, {**held, "options": {}}, {"trigger": "press"}):
        run(c.set_binding(r, "up", {"press": [harmless]}))
        assert problems() == []
