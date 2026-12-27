"""Suggested actions: the matching rules, the ActionSuggester, the registries and the commands."""

import sys
from types import SimpleNamespace

import pytest
from fakes import FakeAdapter, FakeStore, qlick_from, run
from test_hair import HARMONY
from test_runtime import GOOD
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.definition import Button
from qlick.errors import ConfigError
from qlick.ha.offers import HaOffers
from qlick.mapping import CURRENT
from qlick.persistence import Persistence
from qlick.suggestions import Offer, Player, Press, suggest

PAUSE, SET, MUTE, PREVIOUS, NEXT, STEP, STOP, PLAY = 1, 4, 8, 16, 32, 1024, 4096, 16384


def offer(device="d1", name="Shield", players=(), presses=(), others=()):
    ids = [p.entity_id for p in (*players, *presses)]
    return Offer(device, name, frozenset([*ids, *others]), tuple(players), tuple(presses))


def presses(*names, prefix="shield"):
    return [Press(f"button.{prefix}_{i}", name) for i, name in enumerate(names)]


AMP = offer("amp", "Onkyo", [Player("media_player.onkyo", "Onkyo HT-RC370", STEP | MUTE)], others=["switch.onkyo"])
SHIELD = offer("shield", "NVIDIA Shield", presses=presses("Up", "OK", "Back", "Play-Pause", "Next", "Volume Up", "5"))


def texts(found):
    return {button: s.text for button, s in found.items()}


# -- the matching rules ------------------------------------------------------------------------


def test_a_media_player_offers_what_it_supports():
    everything = PAUSE | SET | MUTE | PREVIOUS | NEXT | STOP | PLAY
    found = suggest(HARMONY.buttons, offer(players=[Player("media_player.x", "X", everything)]))
    assert {b: s.action["action"].partition(".")[2] for b, s in found.items()} == {
        "vol_up": "volume_up", "vol_down": "volume_down", "mute": "volume_mute", "play": "media_play", "pause": "media_pause",
        "stop": "media_stop", "skip_forward": "media_next_track", "skip_back": "media_previous_track",
    }
    assert all(s.action["target"] == {"entity_id": "media_player.x"} for s in found.values())
    assert found["mute"].action["data"] == {"is_volume_muted": "{{ not is_state_attr('media_player.x', 'is_volume_muted', true) }}"}
    assert set(suggest(HARMONY.buttons, AMP)) == {"vol_up", "vol_down", "mute"}
    assert suggest(HARMONY.buttons, offer(players=[Player("media_player.x", "X", 0)])) == {}


def test_a_button_entity_is_matched_by_name():
    found = suggest(HARMONY.buttons, SHIELD)
    assert texts(found) == {
        "up": "press Up on NVIDIA Shield", "ok": "press OK on NVIDIA Shield", "back": "press Back on NVIDIA Shield",
        "vol_up": "press Volume Up on NVIDIA Shield", "play": "press Play-Pause on NVIDIA Shield",
        "pause": "press Play-Pause on NVIDIA Shield", "skip_forward": "press Next on NVIDIA Shield", "num_5": "press 5 on NVIDIA Shield",
    }
    assert found["up"].action == {"action": "button.press", "target": {"entity_id": "button.shield_0"}}


def test_the_same_name_goes_first_then_the_media_player_then_another_name():
    both = offer(players=[Player("media_player.x", "X", PLAY | STEP)], presses=presses("Volume up", "Play-Pause"))
    found = suggest(HARMONY.buttons, both)
    assert found["vol_up"].action["action"] == "button.press"
    assert found["play"].action["action"] == "media_player.media_play"
    assert found["pause"].action["action"] == "button.press"


def test_what_is_not_clear_is_not_guessed():
    assert suggest(HARMONY.buttons, offer(presses=presses("Up", "up"))) == {}
    assert suggest(HARMONY.buttons, offer(presses=presses("Input Menu", "Power", "Restart"))) == {}
    own = [Button("netflix", "Netflix", "added")]
    assert set(suggest(own, offer(presses=presses("Netflix")))) == {"netflix"}


def test_of_several_media_players_the_activitys_own_goes_first():
    zones = offer(players=[Player("media_player.a", "Zone 2", STEP), Player("media_player.b", "Main", STEP)])
    assert suggest(HARMONY.buttons, zones)["vol_up"].text.endswith("Zone 2")
    assert suggest(HARMONY.buttons, zones, ["media_player.b"])["vol_up"].text.endswith("Main")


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
    groups = {g["id"]: g for g in q.action_suggester.propose(remote, "watch")}
    names = {g: [d["name"] for d in groups[g]["devices"]] for g in groups}
    assert names == {"power": [], "nav": ["NVIDIA Shield"], "volch": ["NVIDIA Shield", "Onkyo"],
                     "transport": ["NVIDIA Shield"], "keypad": ["NVIDIA Shield"]}
    assert groups["volch"]["label"] == "Volume and channel"
    remote.set_activity_devices("watch", [{"entity_id": "switch.onkyo"}])  # any entity of the device counts
    groups = {g["id"]: g for g in q.action_suggester.propose(remote, "watch")}
    assert [d["id"] for d in groups["volch"]["devices"]] == ["amp", "shield"]
    assert groups["volch"]["devices"][0]["suggestions"]["vol_up"] == "turn up the volume of Onkyo HT-RC370"


def test_only_buttons_that_do_nothing_in_the_activity_are_included():
    q, remote, _ = remote_and(SHIELD)
    remote.set_switch("off", None)
    remote.set_switch("up", CURRENT)
    remote.set_actions("ok", GOOD)
    remote.set_actions("back", GOOD, "watch")
    remote.set_actions("play", GOOD, "music")

    def offered(activity):
        found = q.action_suggester.propose(remote, activity)
        return {b for g in found for d in g["devices"] for b in d["suggestions"]}, [g["id"] for g in found]

    buttons, groups = offered("watch")
    assert buttons == {"vol_up", "play", "pause", "skip_forward", "num_5"}
    assert "power" not in groups  # nothing is left in it
    assert offered("music")[0] == {"back", "vol_up", "pause", "skip_forward", "num_5"}


def test_the_chosen_ones_become_ordinary_actions_of_that_activity():
    q, remote, adapter = remote_and(SHIELD, AMP)
    assert run(q.action_suggester.apply(remote, "watch", {"up": "shield", "vol_up": "amp"})) == {}
    assert remote.mappings() == {
        "up": {"actions": {"watch": [{"action": "button.press", "target": {"entity_id": "button.shield_0"}}]}},
        "vol_up": {"actions": {"watch": [{"action": "media_player.volume_up", "target": {"entity_id": "media_player.onkyo"}}]}},
    }
    assert {s.name for s in adapter.scripts} == {"Qlick r1/watch/up", "Qlick r1/watch/vol_up"}
    assert q.persistence.get("r1")["mappings"] == remote.mappings()


def test_one_that_is_refused_does_not_stop_the_others():
    bad = offer("bad", "Bad", presses=[Press("button.bad", "Down")])
    q, remote, _ = remote_and(SHIELD, bad)
    remote.set_actions("ok", GOOD)  # somebody else did that meanwhile
    picks = {"down": "bad", "ok": "shield", "nope": "shield", "left": "shield", "back": "gone", "up": "shield"}
    failed = run(q.action_suggester.apply(remote, "watch", picks))
    assert set(failed) == {"down", "ok", "nope", "left", "back"} and failed["down"] == "not a valid action"
    assert set(remote.mappings()) == {"ok", "up"} and remote.mappings()["ok"] == {"actions": {"global": GOOD}}


def test_it_needs_an_activity():
    q, remote, _ = remote_and(SHIELD)
    for activity in ("nope", "global", None):
        with pytest.raises(ConfigError):
            q.action_suggester.propose(remote, activity)
        with pytest.raises(ConfigError):
            run(q.action_suggester.apply(remote, activity, {"up": "shield"}))
    assert remote.mappings() == {}


# -- reading the registries ------------------------------------------------------------------------


def test_the_registries_give_each_device_with_its_media_players_and_buttons(monkeypatch):
    def entity(entity_id, name="", device="d1", disabled=None, category=None, features=0):
        return SimpleNamespace(
            entity_id=entity_id, domain=entity_id.partition(".")[0], entity_name=name, device_id=device,
            disabled_by=disabled, entity_category=category, supported_features=features)

    known = [
        entity("media_player.tv", features=STEP), entity("switch.tv"),
        entity("button.up", "Up"), entity("button.restart", "Restart", category="config"),
        entity("button.off", "Down", disabled="user"),
        entity("media_player.new", device="d2", features=MUTE),
        entity("sensor.x", device="d3"), entity("button.lost", "Up", device=None), entity("button.gone", "Up", device="d9"),
    ]
    devices = {
        "d1": SimpleNamespace(id="d1", name="TV", name_by_user="My TV"),
        "d2": SimpleNamespace(id="d2", name="New", name_by_user=None),
        "d3": SimpleNamespace(id="d3", name="Sensor", name_by_user=None),
    }
    monkeypatch.setattr(sys.modules["homeassistant.helpers.entity_registry"], "known", known, raising=False)
    monkeypatch.setattr(sys.modules["homeassistant.helpers.device_registry"], "known", devices, raising=False)
    states = {
        "media_player.tv": SimpleNamespace(entity_id="media_player.tv", attributes={"friendly_name": "The TV", "supported_features": PLAY}),
        "media_player.template": SimpleNamespace(entity_id="media_player.template", attributes={"friendly_name": "Projector", "supported_features": STEP}),
    }
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get, async_all=lambda domain: list(states.values())))
    tv, new, template = HaOffers(hass).offers()
    assert tv == Offer("d1", "My TV", frozenset({"media_player.tv", "switch.tv", "button.up", "button.restart"}),
                       (Player("media_player.tv", "The TV", PLAY),), (Press("button.up", "Up"),))
    assert new.players == (Player("media_player.new", "media_player.new", MUTE),)  # no state yet
    assert template == Offer("media_player.template", "Projector", frozenset({"media_player.template"}),
                             (Player("media_player.template", "Projector", STEP),), ())


# -- the panel's commands --------------------------------------------------------------------------------


def test_the_commands_propose_and_apply():
    q, remote, _ = remote_and(SHIELD)
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()

    def send(command, **msg):
        run(command(hass, conn, {"id": 1, "remote_id": "r1", **msg}))

    send(websocket_api.ws_suggestions_propose, activity_id="watch")
    assert [g["id"] for g in conn.results[-1][1]["groups"]] == ["power", "nav", "volch", "transport", "keypad"]
    send(websocket_api.ws_suggestions_apply, activity_id="watch", picks={"up": "shield", "left": "shield"})
    reply = conn.results[-1][1]
    assert set(reply["mappings"]) == {"up"} and set(reply["failed"]) == {"left"}
    for command, more in ((websocket_api.ws_suggestions_propose, {}), (websocket_api.ws_suggestions_apply, {"picks": {}})):
        send(command, activity_id="nope", **more)
        assert conn.errors[-1][1] == "invalid_config"
