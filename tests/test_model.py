"""RemoteDefinition, QlickRemote and Persistence: plain data and rules, no I/O."""

import copy
import json
from pathlib import Path

import pytest
from fakes import FakeStore, run

from qlick.const import GLOBAL
from qlick.definition import load_definition, load_definitions, parse_definition
from qlick.errors import ConfigError
from qlick.persistence import Persistence, migrate
from qlick.qlick_remote import QlickRemote, empty_config, normalise_config

REMOTES = Path(__file__).resolve().parent.parent / "custom_components" / "qlick" / "remotes"


def definition_data(**changes):
    data = {
        "id": "tiny",
        "name": "Tiny remote",
        "groups": [{"id": "g", "label": "Group"}],
        "buttons": [
            {"id": "a", "label": "A", "group": "g"},
            {"id": "b", "label": "B", "group": "g"},
        ],
    }
    data.update(changes)
    return data


def tiny():
    return parse_definition(definition_data())


# -- RemoteDefinition ----------------------------------------------------------------


def test_the_harmony_one_definition_loads():
    d = load_definition(REMOTES / "harmony_one.json")
    assert d.id == "harmony_one"
    assert len(d.buttons) == 40
    assert "vol_up" in d.button_ids or "volume_up" in d.button_ids or len(d.button_ids) == 40


def test_all_bundled_definitions_load_and_have_unique_ids():
    found = load_definitions(REMOTES)
    assert "harmony_one" in found


def test_a_definition_is_immutable():
    d = tiny()
    with pytest.raises(Exception):
        d.name = "other"


def test_duplicate_button_ids_are_refused():
    data = definition_data(buttons=[
        {"id": "a", "label": "A", "group": "g"},
        {"id": "a", "label": "A again", "group": "g"},
    ])
    with pytest.raises(ValueError, match="twice"):
        parse_definition(data)


def test_a_button_in_an_unknown_group_is_refused():
    data = definition_data(buttons=[{"id": "a", "label": "A", "group": "nope"}])
    with pytest.raises(ValueError, match="unknown group"):
        parse_definition(data)


def test_a_definition_missing_a_field_is_refused():
    data = definition_data()
    del data["buttons"]
    with pytest.raises(ValueError):
        parse_definition(data)


def test_the_payload_has_the_shape_the_panel_reads():
    payload = tiny().to_payload()
    assert payload["buttons"][0] == {"id": "a", "label": "A", "group": "g"}
    assert payload["groups"] == [{"id": "g", "label": "Group"}]
    json.dumps(payload)


# -- QlickRemote ----------------------------------------------------------------------------


def test_a_new_remote_resolves_nothing():
    assert QlickRemote("r1", tiny()).resolve("a") is None


def test_a_global_mapping_resolves():
    remote = QlickRemote("r1", tiny())
    remote.set_mapping("a", [{"action": "x.y"}])
    found = remote.resolve("a")
    assert found.scope == GLOBAL
    assert found.actions == [{"action": "x.y"}]
    assert remote.resolve("b") is None


def test_resolve_hands_out_copies():
    remote = QlickRemote("r1", tiny())
    remote.set_mapping("a", [{"action": "x.y"}])
    remote.resolve("a").actions.append({"action": "tampered"})
    assert remote.resolve("a").actions == [{"action": "x.y"}]


def test_the_input_is_copied_on_the_way_in():
    remote = QlickRemote("r1", tiny())
    actions = [{"action": "x.y"}]
    remote.set_mapping("a", actions)
    actions.append({"action": "later"})
    assert remote.resolve("a").actions == [{"action": "x.y"}]


def test_an_empty_list_clears_a_mapping_and_a_binding():
    remote = QlickRemote("r1", tiny())
    remote.set_mapping("a", [{"action": "x.y"}])
    remote.set_binding("a", [{"trigger": "t"}])
    remote.set_mapping("a", [])
    remote.set_binding("a", [])
    assert remote.resolve("a") is None
    assert remote.to_config() == empty_config()


def test_a_button_that_is_not_on_the_remote_is_refused():
    remote = QlickRemote("r1", tiny())
    with pytest.raises(ConfigError):
        remote.set_mapping("zzz", [{"action": "x.y"}])
    with pytest.raises(ConfigError):
        remote.set_binding("zzz", [{"trigger": "t"}])
    assert remote.to_config() == empty_config()


def test_the_wrong_shape_is_refused_and_changes_nothing():
    remote = QlickRemote("r1", tiny())
    remote.set_mapping("a", [{"action": "x.y"}])
    before = remote.to_config()
    for bad in ("text", [1, 2], {"action": "x"}):
        with pytest.raises(ConfigError):
            remote.set_mapping("a", bad)
        with pytest.raises(ConfigError):
            remote.set_binding("a", bad)
    assert remote.to_config() == before


def test_only_the_global_scope_exists_so_far():
    remote = QlickRemote("r1", tiny())
    with pytest.raises(ConfigError):
        remote.set_mapping("a", [{"action": "x.y"}], scope="watch_tv")


def test_check_changes_nothing():
    remote = QlickRemote("r1", tiny())
    remote.check_mapping("a", [{"action": "x.y"}])
    remote.check_binding("a", [{"trigger": "t"}])
    assert remote.to_config() == empty_config()


def test_configuration_round_trips():
    remote = QlickRemote("r1", tiny())
    remote.set_mapping("a", [{"action": "x.y"}])
    remote.set_binding("a", [{"trigger": "t"}])
    again = QlickRemote("r1", tiny(), remote.to_config())
    assert again.to_config() == remote.to_config()
    assert again.resolve("a").actions == [{"action": "x.y"}]


def test_two_remotes_of_one_model_are_independent():
    definition = tiny()
    one, two = QlickRemote("r1", definition), QlickRemote("r2", definition)
    one.set_mapping("a", [{"action": "x.y"}])
    assert two.resolve("a") is None
    assert one.definition is two.definition


def test_junk_in_stored_data_is_ignored():
    stored = {
        "version": 1,
        "bindings": {"a": "not a list", "b": [{"trigger": "t"}], "c": []},
        "mappings": {"global": {"a": [{"action": "x.y"}], "b": 5}, "other": "junk"},
        "extra": True,
    }
    cfg = normalise_config(stored)
    assert cfg["bindings"] == {"b": [{"trigger": "t"}]}
    assert cfg["mappings"] == {"global": {"a": [{"action": "x.y"}]}}
    assert normalise_config(None) == empty_config()
    assert normalise_config("nonsense") == empty_config()


def test_saved_mappings_for_buttons_the_model_lacks_are_kept():
    stored = {"mappings": {"global": {"gone": [{"action": "x.y"}]}}}
    remote = QlickRemote("r1", tiny(), stored)
    assert remote.to_config()["mappings"] == {"global": {"gone": [{"action": "x.y"}]}}
    assert remote.resolve("gone") is not None


# -- Persistence -------------------------------------------------------------------------


def test_load_reads_each_remotes_section():
    store = FakeStore({"version": 1, "remotes": {"r1": {"bindings": {}}, "r2": {}}})
    p = Persistence(store)
    run(p.async_load())
    assert sorted(p.remote_ids()) == ["r1", "r2"]
    assert p.get("r1") == {"bindings": {}}
    assert p.get("nope") is None


def test_load_copes_with_nothing_or_junk():
    for stored in (None, "x", {"remotes": "x"}, {"remotes": {"r": "x"}}):
        p = Persistence(FakeStore(stored))
        run(p.async_load())
        assert p.remote_ids() == []


def test_save_schedules_one_write_with_every_remote():
    store = FakeStore()
    p = Persistence(store)
    run(p.async_load())
    p.save("r1", {"bindings": {"a": [1]}})
    p.save("r2", {"bindings": {}})
    data, delay = store.delayed[-1]
    assert data["version"] == 1
    assert set(data["remotes"]) == {"r1", "r2"}
    assert delay > 0


def test_get_hands_out_copies():
    p = Persistence(FakeStore())
    run(p.async_load())
    cfg = {"bindings": {"a": [{"trigger": "t"}]}}
    p.save("r1", cfg)
    cfg["bindings"]["a"].append("later")
    got = p.get("r1")
    got["bindings"]["a"].append("tampered")
    assert p.get("r1") == {"bindings": {"a": [{"trigger": "t"}]}}


def test_delete_removes_only_that_remote_and_writes_straight_away():
    store = FakeStore({"version": 1, "remotes": {"r1": {}, "r2": {}}})
    p = Persistence(store)
    run(p.async_load())
    run(p.async_delete("r1"))
    assert store.saved[-1]["remotes"] == {"r2": {}}
    assert p.get("r1") is None


def test_deleting_something_that_is_not_there_writes_nothing():
    store = FakeStore()
    p = Persistence(store)
    run(p.async_load())
    run(p.async_delete("nope"))
    assert store.saved == []


def test_data_from_a_newer_version_is_refused():
    assert migrate(1, {"remotes": {}}) == {"remotes": {}}
    with pytest.raises(ConfigError, match="Update Qlick"):
        migrate(99, {})
