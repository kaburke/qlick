"""Suggested actions: the matching rules, the ActionSuggester, the registries and the commands."""

import sys
from types import SimpleNamespace

import pytest
from fakes import FakeAdapter, FakeStore, qlick_from, run
from test_runtime import GOOD
from test_trigger_import import HARMONY
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.definition import Button
from qlick.errors import ConfigError
from qlick.ha.commands import commands_of
from qlick.ha.offers import HaOffers
from qlick.mapping import CURRENT
from qlick.persistence import Persistence
from qlick.suggestions import Offer, Player, Press, choices, suggest

PAUSE, SET, MUTE, PREVIOUS, NEXT, STEP, STOP, PLAY = 1, 4, 8, 16, 32, 1024, 4096, 16384


def offer(device="d1", name="Shield", players=(), presses=(), others=(), commands=()):
    ids = [p.entity_id for p in (*players, *presses)]
    return Offer(device, name, frozenset([*ids, *others]), tuple(players), tuple(presses), commands=tuple(commands))


def presses(*names, prefix="shield"):
    return [Press(f"button.{prefix}_{i}", name) for i, name in enumerate(names)]


AMP = offer("amp", "Onkyo", [Player("media_player.onkyo", "Onkyo HT-RC370", STEP | MUTE)], others=["switch.onkyo"])
SHIELD = offer("shield", "NVIDIA Shield", presses=presses("Up", "OK", "Back", "Play-Pause", "Next", "Volume Up", "5"))


# -- the matching rules ------------------------------------------------------------------------


def test_a_media_player_offers_what_it_supports():
    everything = offer(players=[Player("media_player.x", "X", PAUSE | SET | MUTE | PREVIOUS | NEXT | STOP | PLAY)])
    assert suggest(HARMONY.buttons, everything) == {
        "vol_up": "media_player.x/volume_up", "vol_down": "media_player.x/volume_down", "mute": "media_player.x/volume_mute",
        "play": "media_player.x/media_play", "pause": "media_player.x/media_pause", "stop": "media_player.x/media_stop",
        "skip_forward": "media_player.x/media_next_track", "skip_back": "media_player.x/media_previous_track",
    }
    found = {c.id: c for c in choices(everything)}
    assert len(found) == 8 and all(c.under == "X" for c in found.values())
    for choice, c in found.items():
        assert c.action["action"] == "media_player." + choice.partition("/")[2]
        assert c.action["target"] == {"entity_id": "media_player.x"}
    mute = found["media_player.x/volume_mute"]
    assert mute.label == "Mute or unmute"
    assert mute.action["data"] == {"is_volume_muted": "{{ not is_state_attr('media_player.x', 'is_volume_muted', true) }}"}
    assert set(suggest(HARMONY.buttons, AMP)) == {"vol_up", "vol_down", "mute"} and len(choices(AMP)) == 3
    nothing = offer(players=[Player("media_player.x", "X", 0)])
    assert suggest(HARMONY.buttons, nothing) == {} and choices(nothing) == []


def test_a_button_entity_is_matched_by_name():
    assert suggest(HARMONY.buttons, SHIELD) == {
        "up": "button.shield_0", "ok": "button.shield_1", "back": "button.shield_2", "play": "button.shield_3",
        "pause": "button.shield_3", "skip_forward": "button.shield_4", "vol_up": "button.shield_5", "num_5": "button.shield_6",
    }


def test_every_button_entity_is_a_choice_also_one_that_matches_nothing():
    mixed = offer(players=[Player("media_player.x", "X", PLAY)], presses=presses("Up", "ambient mode", "Up", ""))
    assert [(c.id, c.label, c.under) for c in choices(mixed)] == [
        ("button.shield_3", "button.shield_3", "Buttons"),  # it has no name of its own
        ("button.shield_1", "ambient mode", "Buttons"), ("button.shield_0", "Up", "Buttons"), ("button.shield_2", "Up", "Buttons"),
        ("media_player.x/media_play", "Play", "X"),
    ]
    assert choices(mixed)[1].action == {"action": "button.press", "target": {"entity_id": "button.shield_1"}}


def test_the_same_name_goes_first_then_the_media_player_then_another_name():
    both = offer(players=[Player("media_player.x", "X", PLAY | STEP)], presses=presses("Volume up", "Play-Pause"))
    found = suggest(HARMONY.buttons, both)
    assert found["vol_up"] == "button.shield_0"
    assert found["play"] == "media_player.x/media_play"
    assert found["pause"] == "button.shield_1"


def test_what_is_not_clear_is_not_guessed():
    assert suggest(HARMONY.buttons, offer(presses=presses("Up", "up"))) == {}
    assert suggest(HARMONY.buttons, offer(presses=presses("Input Menu", "Power", "Restart"))) == {}
    own = [Button("netflix", "Netflix", "added")]
    assert set(suggest(own, offer(presses=presses("Netflix")))) == {"netflix"}


def test_a_button_entity_with_two_names_fits_if_both_are_for_that_button():
    for name in ("Select/OK", "ok / Select", "Select/"):
        assert suggest(HARMONY.buttons, offer(presses=presses(name))) == {"ok": "button.shield_0"}
    for names in (["Back/Exit"], ["Channel Up/Down"], ["/"], ["Select/OK", "OK/Select"]):
        assert suggest(HARMONY.buttons, offer(presses=presses(*names))) == {}
    assert suggest(HARMONY.buttons, offer(presses=presses("Select/OK", "Select"))) == {"ok": "button.shield_1"}


def test_of_several_media_players_the_activitys_own_goes_first():
    zones = offer(players=[Player("media_player.a", "Zone 2", STEP), Player("media_player.b", "Main", STEP)])
    assert suggest(HARMONY.buttons, zones)["vol_up"] == "media_player.a/volume_up"
    assert suggest(HARMONY.buttons, zones, ["media_player.b"])["vol_up"] == "media_player.b/volume_up"


ANDROID = commands_of("androidtv_remote", "remote.shield")


def test_a_command_is_matched_by_name_like_a_button_entity():
    found = suggest(HARMONY.buttons, offer(commands=ANDROID))
    assert {button: choice.partition("/")[2] for button, choice in found.items()} == {
        "up": "DPAD_UP", "down": "DPAD_DOWN", "left": "DPAD_LEFT", "right": "DPAD_RIGHT", "ok": "DPAD_CENTER",
        "back": "BACK", "menu": "MENU", "info": "INFO", "guide": "GUIDE", "page_up": "PAGE_UP", "page_down": "PAGE_DOWN",
        "vol_up": "VOLUME_UP", "vol_down": "VOLUME_DOWN", "mute": "VOLUME_MUTE", "ch_up": "CHANNEL_UP", "ch_down": "CHANNEL_DOWN",
        "play": "MEDIA_PLAY", "pause": "MEDIA_PAUSE", "stop": "MEDIA_STOP", "record": "MEDIA_RECORD",
        "rewind": "MEDIA_REWIND", "fast_forward": "MEDIA_FAST_FORWARD", "skip_back": "MEDIA_PREVIOUS", "skip_forward": "MEDIA_NEXT",
        **{f"num_{n}": str(n) for n in range(10)}, "enter": "ENTER",
    }
    right = next(c for c in choices(offer(commands=ANDROID)) if c.label == "Right")
    assert (right.id, right.under) == ("remote.shield/DPAD_RIGHT", "Commands")
    # without the 0, Home Assistant waits after each one, and a repeating button runs on
    assert right.action == {"action": "remote.send_command", "target": {"entity_id": "remote.shield"}, "data": {"command": "DPAD_RIGHT", "delay_secs": 0}}


def test_a_command_takes_the_place_of_a_button_entity_in_the_order():
    both = offer(players=[Player("media_player.x", "X", PLAY | STEP | NEXT)], commands=ANDROID)
    found = suggest(HARMONY.buttons, both)
    assert found["vol_up"] == "remote.shield/VOLUME_UP"
    assert found["skip_forward"] == "media_player.x/media_next_track"  # "Next" is another name for it
    assert [c.under for c in choices(both)] == ["Commands"] * len(ANDROID) + ["X"] * 4
    # the same name twice is not guessed, whatever has it
    assert "up" not in suggest(HARMONY.buttons, offer(presses=presses("Up"), commands=ANDROID))
    assert commands_of("broadlink", "remote.x") == ()


# -- the ActionSuggester ------------------------------------------------------------------------


def remote_and(*offers):
    adapter, store = FakeAdapter(), FakeStore()
    adapter.offered = list(offers)
    q = qlick_from(adapter, Persistence(store), {"harmony_one": HARMONY})
    remote = run(q.async_add_remote("r1", "harmony_one"))
    for name in ("Watch", "Music"):
        remote.add_activity(name)
    return q, remote, adapter


def test_each_group_lists_the_devices_that_fit_with_the_activitys_own_first():
    q, remote, _ = remote_and(SHIELD, AMP, offer("other", "Lamp", presses=presses("Identify")))
    proposed = q.action_suggester.propose(remote, "watch")
    groups = {g["id"]: g for g in proposed["groups"]}
    assert {g: [d["id"] for d in groups[g]["devices"]] for g in groups} == {
        "power": [], "nav": ["shield"], "volch": ["shield", "amp"], "transport": ["shield"], "keypad": ["shield"]}
    assert groups["volch"]["label"] == "Volume and channel"
    assert set(proposed["devices"]) == {"shield", "amp"}  # the lamp fits nothing
    assert proposed["devices"]["amp"] == {"name": "Onkyo", "integration": "", "choices": [
        {"id": "media_player.onkyo/volume_up", "label": "Turn up the volume", "under": "Onkyo HT-RC370"},
        {"id": "media_player.onkyo/volume_down", "label": "Turn down the volume", "under": "Onkyo HT-RC370"},
        {"id": "media_player.onkyo/volume_mute", "label": "Mute or unmute", "under": "Onkyo HT-RC370"},
    ]}
    remote.set_activity_devices("watch", [{"entity_id": "switch.onkyo"}])  # any entity of the device counts
    groups = {g["id"]: g for g in q.action_suggester.propose(remote, "watch")["groups"]}
    assert [d["id"] for d in groups["volch"]["devices"]] == ["amp", "shield"]
    assert groups["volch"]["devices"][0]["matches"]["vol_up"] == "media_player.onkyo/volume_up"


def test_every_button_is_included_except_switch_buttons():
    q, remote, _ = remote_and(SHIELD)
    remote.set_switch("off", None)
    remote.set_switch("up", CURRENT)
    remote.set_actions("ok", {"press": GOOD})
    remote.set_actions("back", {"press": GOOD}, "watch")
    found = q.action_suggester.propose(remote, "watch")["groups"]
    matched = {b for g in found for d in g["devices"] for b in d["matches"]}
    assert matched == {"ok", "back", "vol_up", "play", "pause", "skip_forward", "num_5"}
    assert "power" not in [g["id"] for g in found]  # it has only a switch button


def test_the_chosen_ones_become_ordinary_actions_of_that_activity():
    q, remote, adapter = remote_and(SHIELD, AMP)
    picks = {"up": "button.shield_0", "vol_up": "media_player.onkyo/volume_up"}
    assert run(q.action_suggester.apply(remote, "watch", picks)) == {}
    assert remote.mappings() == {
        "up": {"actions": {"press": {"watch": [{"action": "button.press", "target": {"entity_id": "button.shield_0"}}]}}},
        "vol_up": {"actions": {"press": {"watch": [{"action": "media_player.volume_up", "target": {"entity_id": "media_player.onkyo"}}]}}},
    }
    assert {s.name for s in adapter.scripts} == {"Qlick r1/watch/up/press", "Qlick r1/watch/vol_up/press"}
    assert q.persistence.get("r1")["mappings"] == remote.mappings()


def test_a_choice_replaces_the_activitys_own_action_and_leaves_the_global_one():
    q, remote, _ = remote_and(SHIELD)
    remote.set_actions("ok", {"press": GOOD})
    remote.set_actions("ok", {"press": GOOD}, "watch")
    remote.set_actions("ok", {"press": GOOD}, "music")
    assert run(q.action_suggester.apply(remote, "watch", {"ok": "button.shield_2"})) == {}
    assert remote.mappings()["ok"]["actions"]["press"] == {
        "global": GOOD, "music": GOOD, "watch": [{"action": "button.press", "target": {"entity_id": "button.shield_2"}}]}


def test_none_removes_the_activitys_own_action():
    q, remote, _ = remote_and(SHIELD)
    remote.set_actions("ok", {"press": GOOD})
    remote.set_actions("ok", {"press": GOOD}, "watch")
    remote.set_actions("up", {"press": GOOD}, "watch")
    assert run(q.action_suggester.apply(remote, "watch", {"ok": None, "up": None})) == {}
    assert remote.mappings() == {"ok": {"actions": {"press": {"global": GOOD}}}}
    assert q.persistence.get("r1")["mappings"] == remote.mappings()


def test_one_that_is_refused_does_not_stop_the_others():
    q, remote, _ = remote_and(SHIELD, offer("bad", "Bad", presses=[Press("button.bad", "Down")]))
    picks = {"down": "button.bad", "nope": "button.shield_0", "back": "button.gone", "up": "button.shield_0"}
    failed = run(q.action_suggester.apply(remote, "watch", picks))
    assert set(failed) == {"down", "nope", "back"} and failed["down"] == "not a valid action"
    assert failed["back"] == "Home Assistant no longer offers this."
    assert set(remote.mappings()) == {"up"}


def test_it_needs_an_activity():
    q, remote, _ = remote_and(SHIELD)
    for activity in ("nope", "global", None):
        with pytest.raises(ConfigError):
            q.action_suggester.propose(remote, activity)
        with pytest.raises(ConfigError):
            run(q.action_suggester.apply(remote, activity, {"up": "button.shield_0"}))
    assert remote.mappings() == {}


# -- reading the registries ------------------------------------------------------------------------


def test_the_registries_give_each_device_with_its_media_players_and_buttons(monkeypatch):
    def entity(entity_id, name="", device="d1", disabled=None, category=None, features=0, platform="onkyo"):
        return SimpleNamespace(
            entity_id=entity_id, domain=entity_id.partition(".")[0], entity_name=name, device_id=device,
            disabled_by=disabled, entity_category=category, supported_features=features, platform=platform)

    known = [
        entity("media_player.tv", features=STEP), entity("switch.tv"),
        entity("button.up", "Up"), entity("button.restart", "Restart", category="config"),
        entity("button.off", "Down", disabled="user"),
        entity("media_player.new", device="d2", features=MUTE, platform="not_loaded"), entity("media_player.template", device=None, platform="template"),
        entity("remote.shield", device="d4", platform="androidtv_remote"), entity("remote.off", device="d5", platform="androidtv_remote", disabled="user"),
        entity("remote.other", device="d5", platform="broadlink"),
        entity("sensor.x", device="d3"), entity("button.lost", "Up", device=None), entity("button.gone", "Up", device="d9"),
    ]
    devices = {
        "d1": SimpleNamespace(id="d1", name="TV", name_by_user="My TV"),
        "d2": SimpleNamespace(id="d2", name="New", name_by_user=None),
        "d3": SimpleNamespace(id="d3", name="Sensor", name_by_user=None),
        "d4": SimpleNamespace(id="d4", name="Shield", name_by_user=None),
        "d5": SimpleNamespace(id="d5", name="Blaster", name_by_user=None),
    }
    monkeypatch.setattr(sys.modules["homeassistant.helpers.entity_registry"], "known", known, raising=False)
    monkeypatch.setattr(sys.modules["homeassistant.helpers.device_registry"], "known", devices, raising=False)
    states = {
        "media_player.tv": SimpleNamespace(entity_id="media_player.tv", attributes={"friendly_name": "The TV", "supported_features": PLAY}),
        "media_player.template": SimpleNamespace(entity_id="media_player.template", attributes={"friendly_name": "Projector", "supported_features": STEP}),
    }
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get, async_all=lambda domain: list(states.values())))

    class IntegrationNotLoaded(Exception):
        pass

    def loaded(_hass, domain):
        if domain not in ("onkyo", "template", "androidtv_remote"):
            raise IntegrationNotLoaded(domain)
        return SimpleNamespace(name=domain.title())

    loader = SimpleNamespace(IntegrationNotLoaded=IntegrationNotLoaded, async_get_loaded_integration=loaded)
    monkeypatch.setitem(sys.modules, "homeassistant.loader", loader)
    tv, new, shield, template = HaOffers(hass).offers()
    assert shield == Offer("d4", "Shield", frozenset({"remote.shield"}), (), (), "Androidtv_Remote", ANDROID)
    assert [o.integration for o in (tv, new, template)] == ["Onkyo", "", "Template"]
    assert tv == Offer("d1", "My TV", frozenset({"media_player.tv", "switch.tv", "button.up", "button.restart"}),
                       (Player("media_player.tv", "The TV", PLAY),), (Press("button.up", "Up"),), "Onkyo")
    assert new.players == (Player("media_player.new", "media_player.new", MUTE),)  # no state yet
    assert template == Offer("media_player.template", "Projector", frozenset({"media_player.template"}),
                             (Player("media_player.template", "Projector", STEP),), (), "Template")


# -- the panel's commands --------------------------------------------------------------------------------


def test_the_commands_propose_and_apply():
    q, remote, _ = remote_and(SHIELD)
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()

    def send(command, **msg):
        run(command(hass, conn, {"id": 1, "remote_id": "r1", **msg}))

    send(websocket_api.ws_suggestions_propose, activity_id="watch")
    assert [g["id"] for g in conn.results[-1][1]["groups"]] == ["power", "nav", "volch", "transport", "keypad"]
    assert set(conn.results[-1][1]["devices"]) == {"shield"}
    send(websocket_api.ws_suggestions_apply, activity_id="watch", picks={"up": "button.shield_0", "left": "button.gone"})
    reply = conn.results[-1][1]
    assert set(reply["mappings"]) == {"up"} and set(reply["failed"]) == {"left"}
    for command, more in ((websocket_api.ws_suggestions_propose, {}), (websocket_api.ws_suggestions_apply, {"picks": {}})):
        send(command, activity_id="nope", **more)
        assert conn.errors[-1][1] == "invalid_config"
