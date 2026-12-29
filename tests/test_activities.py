"""Activities: the model, storage, the Configurator and the panel's commands."""

import pytest
from fakes import run
from test_model import tiny
from test_runtime import GOOD, build, make_qlick
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.mapping import CURRENT
from qlick.names import new_id
from qlick.persistence import migrate
from qlick.qlick_remote import QlickRemote


def remote_with(*names, config=None):
    remote = QlickRemote("r1", tiny(), config)
    for name in names:
        remote.add_activity(name)
    return remote


def needs(*entity_ids):
    """Devices as the panel sends them, without saying when they are ready."""
    return [{"entity_id": entity_id} for entity_id in entity_ids]


def names(remote):
    return [a.name for a in remote.activities()]


# -- the model ---------------------------------------------------------------------------


def test_adding_keeps_the_order_and_makes_readable_ids():
    remote = remote_with("Watch TV", "  Play   Xbox ")
    assert [(a.id, a.name) for a in remote.activities()] == [
        ("watch_tv", "Watch TV"),
        ("play_xbox", "Play Xbox"),
    ]


def test_an_id_never_repeats_and_is_never_the_global_scope():
    assert new_id("Global", [], "activity") == "global_2"
    assert new_id("Watch TV!", ["watch_tv"], "activity") == "watch_tv_2"
    assert new_id("Télé", [], "activity") == "tele"
    assert new_id("映画", [], "activity") == "activity"


def test_a_name_must_be_there_and_be_unique():
    remote = remote_with("Watch TV")
    for bad in ("", "   ", None, 5, "watch tv", "watch_tv", "Off", "GLOBAL"):
        with pytest.raises(ConfigError):
            remote.add_activity(bad)
    assert names(remote) == ["Watch TV"]


def test_renaming_keeps_the_id_and_can_change_only_the_case():
    remote = remote_with("Watch TV", "Music")
    remote.rename_activity("watch_tv", "watch tv")
    remote.rename_activity("watch_tv", "Television")
    assert remote.activity("watch_tv").name == "Television"
    with pytest.raises(ConfigError):
        remote.rename_activity("watch_tv", "music")
    with pytest.raises(ConfigError):
        remote.rename_activity("nope", "Anything")
    assert names(remote) == ["Television", "Music"]


FULL = {
    "activities": [
        {"id": "tv", "name": "TV", "devices": [{"entity_id": "switch.tv", "ready": 5000}, {"entity_id": "switch.amp"}],
         "startup": GOOD, "shutdown": [{"action": "bad.y"}]},
        {"id": "music", "name": "Music"},
    ],
    "mappings": {
        "a": {"actions": {"press": {"global": GOOD, "tv": GOOD}}}, "b": {"actions": {"press": {"tv": [{"action": "bad.x"}]}}},
        "c": {"actions": {"press": {"music": GOOD}}}, "d": {"switch": "tv"}, "ghost": {"actions": {"press": {"tv": GOOD}}},
    },
}


def test_a_copy_has_the_devices_and_actions_but_not_the_switches():
    remote = remote_with(config=FULL)
    before = remote.mappings()
    assert remote.copy_activity("tv", " Movies ").id == "movies"
    tv, _music, movies = (a.to_dict() for a in remote.activities())
    assert movies == {**tv, "id": "movies", "name": "Movies"}
    after = remote.mappings()
    assert after["a"]["actions"] == {"press": {"global": GOOD, "tv": GOOD, "movies": GOOD}}
    assert after["b"]["actions"]["press"]["movies"] == [{"action": "bad.x"}]
    assert all(after[button] == before[button] for button in ("c", "d", "ghost"))


def test_a_copy_and_the_original_are_independent():
    remote = remote_with(config=FULL)
    remote.copy_activity("tv", "Movies")
    remote.set_activity_devices("movies", [])
    remote.set_actions("a", {"press": []}, "movies")
    remote.delete_activity("movies")
    assert remote.to_saved() == remote_with(config=FULL).to_saved()


def test_a_copy_needs_an_activity_and_a_name_of_its_own():
    remote = remote_with(config=FULL)
    for args in (("nope", "Movies"), (None, "Movies"), ("tv", "tv"), ("tv", "Music"), ("tv", " "), ("tv", "Off")):
        with pytest.raises(ConfigError):
            remote.copy_activity(*args)
    assert remote.to_saved() == remote_with(config=FULL).to_saved()


def test_moving_changes_the_order_and_which_activity_is_the_default():
    remote = remote_with("TV", "Music", "Games")
    seen = []
    remote.subscribe(lambda: seen.append(names(remote)))
    remote.move_activity("games", 0)
    remote.move_activity("tv", 2)
    assert seen == [["Games", "TV", "Music"], ["Games", "Music", "TV"]]
    assert remote.default_activity.id == "games"
    for bad in (("nope", 0), ("tv", -1), ("tv", 3), ("tv", "1"), ("tv", True), ("tv", None)):
        with pytest.raises(ConfigError):
            remote.move_activity(*bad)
    assert names(remote) == ["Games", "Music", "TV"]


def test_an_old_id_cannot_be_taken_as_another_activitys_name():
    remote = remote_with("Watch TV")
    remote.rename_activity("watch_tv", "Television")
    with pytest.raises(ConfigError):
        remote.add_activity("watch_tv")
    assert remote.add_activity("Watch TV").id == "watch_tv_2"


def test_deleting_removes_the_activity_its_actions_and_the_switches_to_it():
    config = {
        "activities": [{"id": "tv", "name": "TV"}, {"id": "music", "name": "Music"}],
        "mappings": {
            "a": {"actions": {"press": {"global": GOOD, "tv": GOOD}}}, "b": {"actions": {"press": {"music": GOOD}}},
            "c": {"actions": {"press": {"tv": GOOD}}}, "d": {"switch": "tv"}, "e": {"switch": "music"}, "f": {"switch": None},
        },
    }
    remote = remote_with(config=config)
    remote.delete_activity("tv")
    assert names(remote) == ["Music"]
    assert remote.mappings() == {
        "a": {"actions": {"press": {"global": GOOD}}}, "b": {"actions": {"press": {"music": GOOD}}},
        "e": {"switch": "music"}, "f": {"switch": None},
    }
    with pytest.raises(ConfigError):
        remote.delete_activity("tv")


def test_activities_round_trip_and_junk_is_left_out():
    remote = remote_with("Watch TV", "Music")
    assert QlickRemote("r1", tiny(), remote.to_saved()).activities() == remote.activities()
    junk = [5, {}, {"id": "a.b", "name": "X"}, {"id": "global", "name": "X"}, {"id": "ok", "name": " "},
            {"id": "ok", "name": "Fine"}, {"id": "ok", "name": "Again"}]
    assert names(remote_with(config={"activities": junk})) == ["Fine"]


def test_mappings_of_an_activity_that_is_not_there_are_left_out():
    assert remote_with(config={"mappings": {"a": {"actions": {"press": {"gone": GOOD}}}}}).mappings() == {}


# -- storage --------------------------------------------------------------------------------


def test_version_1_data_gains_activities_and_loses_nothing():
    section = {"version": 1, "bindings": {"a": [{"trigger": "t"}]}, "mappings": {"global": {"a": GOOD}}}
    data = migrate(1, {"version": 1, "remotes": {"r1": section}})
    assert data == {
        "version": 8,
        "remotes": {
            "r1": {
                "version": 8,
                "activities": [],
                "icons": {"off": "mdi:power", "help": "mdi:help-circle"},
                "bindings": {"a": {"press": [{"trigger": "t"}]}},
                "mappings": {"a": {"actions": {"press": {"global": GOOD}}}},
            }
        },
    }


def test_version_2_data_keeps_what_has_an_equivalent_and_drops_the_rest(caplog):
    section = {
        "version": 2,
        "activities": [{"id": "tv", "name": "TV"}],
        "bindings": {},
        "mappings": {
            "global": {
                "lists": GOOD, "switch": {"switch": "tv"}, "off": {"switch": None},
                "mixed": GOOD, "dangling": {"switch": "gone"}, "half": {"switch": "gone"},
            },
            "tv": {"lists": GOOD, "mixed": {"switch": "tv"}, "scoped": {"switch": None}, "half": GOOD},
        },
    }
    data = migrate(2, {"version": 2, "remotes": {"r1": section}})
    assert data["remotes"]["r1"]["mappings"] == {
        "lists": {"actions": {"press": {"global": GOOD, "tv": GOOD}}},
        "switch": {"switch": "tv"},
        "off": {"switch": None},
        "half": {"actions": {"press": {"tv": GOOD}}},
    }
    for button in ("mixed", "dangling", "scoped"):
        assert button in caplog.text


def test_current_and_odd_data_pass_through_migration():
    assert migrate(8, {"remotes": {"r1": {"x": 1}}}) == {"version": 8, "remotes": {"r1": {"x": 1}}}
    assert migrate(1, {"remotes": "junk"})["remotes"] == "junk"
    odd = {"r1": 5, "r2": {"activities": 5, "mappings": 5}, "r3": {"activities": [5], "mappings": {"global": 5, "x": {"a": {"switch": []}}}}}
    assert migrate(2, {"remotes": odd})["remotes"]["r3"]["mappings"] == {}


# -- the Configurator --------------------------------------------------------------------------


def test_each_change_is_saved_and_a_refused_one_is_not():
    _a, store, persistence, *_, configurator = build()
    remote = remote_with()
    run(configurator.add_activity(remote, "TV"))
    run(configurator.rename_activity(remote, "tv", "Telly"))
    assert persistence.get("r1")["activities"] == [{"id": "tv", "name": "Telly", "icon": None, "devices": [], "startup": [], "shutdown": []}]
    saved = len(store.delayed)
    for change in (
        configurator.add_activity(remote, "telly"),
        configurator.rename_activity(remote, "nope", "X"),
        configurator.delete_activity(remote, "nope"),
    ):
        with pytest.raises(ConfigError):
            run(change)
    assert len(store.delayed) == saved


def test_deleting_drops_that_activitys_scripts_and_problems():
    adapter, _s, persistence, _e, _co, _l, configurator = build()
    config = {
        "activities": [{"id": "tv", "name": "TV"}],
        "mappings": {"a": {"actions": {"press": {"global": GOOD, "tv": GOOD}}}, "b": {"actions": {"press": {"tv": [{"action": "bad.x"}]}}}},
    }
    remote = remote_with(config=config)
    run(configurator.activate(remote))
    assert [p["where"] for p in configurator.problems("r1")] == ["mappings.tv.b.press"]
    run(configurator.delete_activity(remote, "tv"))
    assert configurator.problems("r1") == []
    assert [s.name for s in adapter.scripts if s.unloaded] == ["Qlick r1/tv/a/press"]
    assert persistence.get("r1")["mappings"] == {"a": {"actions": {"press": {"global": GOOD}}}}


def test_copying_makes_the_scripts_and_reports_the_same_problems():
    adapter, store, persistence, executor, _co, _l, configurator = build()
    remote = remote_with(config=FULL)
    run(configurator.activate(remote))
    run(configurator.copy_activity(remote, "tv", "Movies"))
    assert persistence.get("r1") == remote.to_saved()
    assert {s.name for s in adapter.scripts if "movies" in s.name} == {"Qlick r1/movies/a/press", "Qlick r1/movies/@startup"}
    where = {p["where"] for p in configurator.problems("r1")}
    assert {"mappings.movies.b.press", "activities.movies.shutdown", "mappings.tv.b.press", "activities.tv.shutdown"} <= where
    saved = len(store.delayed)
    with pytest.raises(ConfigError):
        run(configurator.copy_activity(remote, "tv", "Music"))
    assert len(store.delayed) == saved


def test_a_copy_of_an_activity_that_is_deleted_meanwhile_leaves_nothing():
    adapter, *_, configurator = build()
    remote = remote_with(config=FULL)
    validate = adapter.validate_actions

    async def slow(actions):
        if remote.activity("tv"):
            remote.delete_activity("tv")
        return await validate(actions)

    adapter.validate_actions = slow
    with pytest.raises(ConfigError):
        run(configurator.copy_activity(remote, "tv", "Movies"))
    assert names(remote) == ["Music"]
    assert all(s.unloaded for s in adapter.scripts)


# -- the panel's commands -------------------------------------------------------------------------


def test_the_commands_add_rename_and_delete():
    q, *_ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()

    def send(command, **msg):
        run(command(hass, conn, {"id": 1, "remote_id": "r1", **msg}))

    send(websocket_api.ws_activity_add, name="TV")
    send(websocket_api.ws_activity_rename, activity_id="tv", name="Telly")
    assert conn.results[-1][1]["activities"] == [{"id": "tv", "name": "Telly", "icon": None, "devices": [], "startup": [], "shutdown": []}]
    send(websocket_api.ws_activity_add, name="Telly")
    assert conn.errors[-1][1] == "invalid_config"
    send(websocket_api.ws_activity_copy, activity_id="tv", name="Movies")
    assert [a["id"] for a in conn.results[-1][1]["activities"]] == ["tv", "movies"]
    send(websocket_api.ws_activity_move, activity_id="movies", position=0)
    assert [a["id"] for a in conn.results[-1][1]["activities"]] == ["movies", "tv"]
    assert [a["id"] for a in q.persistence.get("r1")["activities"]] == ["movies", "tv"]
    send(websocket_api.ws_icon_set, target="tv", icon="mdi:movie")
    send(websocket_api.ws_icon_set, target=None, icon=None)
    assert conn.results[-1][1]["activities"][1]["icon"] == "mdi:movie"
    assert conn.results[-1][1]["icons"] == {"off": None, "help": "mdi:help-circle"}
    send(websocket_api.ws_activity_delete, activity_id="movies")
    send(websocket_api.ws_activity_delete, activity_id="tv")
    assert conn.results[-1][1]["activities"] == []


# -- icons --------------------------------------------------------------------------------------


def test_an_activity_can_have_an_icon():
    _a, _s, persistence, *_, configurator = build()
    remote = remote_with("TV")
    run(configurator.set_icon(remote, "tv", "mdi:movie"))
    assert persistence.get("r1")["activities"][0]["icon"] == "mdi:movie"
    run(configurator.rename_activity(remote, "tv", "Telly"))
    run(configurator.copy_activity(remote, "tv", "Films"))
    assert [a.icon for a in remote.activities()] == ["mdi:movie", "mdi:movie"]
    for bad in ("movie", "", "mdi:a b", 5, ["mdi:movie"]):
        with pytest.raises(ConfigError, match="An icon needs"):
            remote.set_icon("tv", bad)
    run(configurator.set_icon(remote, "tv", None))
    assert remote.activity("tv").icon is None
    for unknown in ("gone", 5, []):
        with pytest.raises(ConfigError, match="does not exist"):
            remote.set_icon(unknown, "mdi:movie")


def test_off_and_help_start_with_an_icon_that_can_be_changed_and_removed():
    _a, _s, persistence, *_, configurator = build()
    remote = remote_with("TV")
    assert remote.icons() == {"off": "mdi:power", "help": "mdi:help-circle"}
    run(configurator.set_icon(remote, None, "mdi:sleep"))
    run(configurator.set_icon(remote, CURRENT, None))
    assert persistence.get("r1")["icons"] == {"off": "mdi:sleep", "help": None}
    again = QlickRemote("r1", tiny(), persistence.get("r1"))
    assert again.icons() == {"off": "mdi:sleep", "help": None}, "one that was removed stays removed"
    assert remote_with(config={"icons": {"off": 5}}).icons() == {"off": None, "help": None}


def test_version_6_data_gains_the_icons_that_off_and_help_had():
    section = {"version": 6, "activities": [{"id": "tv", "name": "TV", "icon": "mdi:movie"}]}
    data = migrate(6, {"version": 6, "remotes": {"r1": dict(section)}})
    icons = {"off": "mdi:power", "help": "mdi:help-circle"}
    assert data == {"version": 8, "remotes": {"r1": {**section, "version": 8, "icons": icons}}}
    remote = remote_with(config=data["remotes"]["r1"])
    assert remote.icons() == icons and remote.activity("tv").icon == "mdi:movie"


def test_a_button_has_the_icon_of_what_it_switches_to():
    remote = remote_with("TV")
    seen = []
    remote.subscribe(lambda: seen.append(remote.button_icon("a")))
    remote.set_actions("a", {"press": GOOD})
    assert remote.button_icon("a") is None
    for target in ("tv", None, CURRENT):
        remote.set_switch("a", target)
    remote.set_icon("tv", "mdi:movie")
    remote.set_switch("a", "tv")
    remote.set_icon("tv", None)
    remote.clear_switch("a")
    assert seen == [None, "mdi:power", "mdi:help-circle", "mdi:help-circle", "mdi:movie", None, None]


def test_a_saved_icon_that_cannot_be_used_is_left_out():
    saved = {"activities": [{"id": "tv", "name": "TV", "icon": 5}, {"id": "m", "name": "M", "icon": "mdi:music"}]}
    assert [a.icon for a in remote_with(config=saved).activities()] == [None, "mdi:music"]
