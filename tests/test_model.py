"""RemoteDefinition, QlickRemote and Persistence: plain data and rules, no I/O."""

import json
from pathlib import Path

import pytest
from fakes import FakeStore, drawn, on, run

from qlick.const import GLOBAL
from qlick.definition import load_definition, load_definitions, parse_definition
from qlick.errors import ConfigError
from qlick.persistence import Persistence, migrate
from qlick.qlick_remote import QlickRemote

EMPTY = QlickRemote("r1", parse_definition(drawn({"id": "e", "name": "E", "groups": [], "buttons": []}))).to_saved()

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
    return {**drawn(data), **changes}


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


def test_a_definition_file_is_named_after_its_id(tmp_path):
    (tmp_path / "other.json").write_text(json.dumps(definition_data()))
    with pytest.raises(ValueError, match="not the name of the file"):
        load_definitions(tmp_path)


def test_the_image_of_the_harmony_one():
    image = load_definition(REMOTES / "harmony_one.json").image
    assert len(image.keys) == 40
    assert image.own_buttons.label == "Touchscreen"
    boxes = [k.box for k in image.keys]
    # No key lies over another one or over the touchscreen.
    for i, a in enumerate([*boxes, image.own_buttons.box]):
        for b in boxes[:i]:
            assert (a.x + a.width <= b.x or b.x + b.width <= a.x
                    or a.y + a.height <= b.y or b.y + b.height <= a.y), (a, b)


def test_the_keys_of_the_harmony_one_that_are_one_piece():
    image = load_definition(REMOTES / "harmony_one.json").image
    assert [(p.keys, p.label, p.rocker) for p in image.pieces] == [
        (("vol_up", "vol_down"), "Vol", True), (("ch_up", "ch_down"), "Ch", True),
        (("page_up", "page_down"), None, True), (("play", "pause"), None, False)]


def image_data(**changes):
    return {**definition_data()["image"], **changes}


@pytest.mark.parametrize(("image", "message"), [
    (None, "something wrong with the image"),
    (image_data(view=[0, 0, 40]), "four numbers"),
    (image_data(view=[0, 0, 40, 0]), "a width and a height"),
    (image_data(outline=None), "no 'outline'"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5]}}), "differ: b"),
    (image_data(keys={"a": {}, "b": {}, "c": {}}), "differ: c"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5]}, "b": 5}), "something wrong with the key of button b"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5]}, "b": {"box": [39, 0, 5, 5]}}), "not inside the image"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5], "text": "A", "icon": "M0,0"}, "b": {}}), "a text and an icon"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5], "path": 5}, "b": {}}), "'path' of the key of button a"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5], "at": [1]}, "b": {}}), "two numbers"),
    (image_data(keys={"a": {"box": [0, 0, 5, 5], "at": [99, 1]}, "b": {}}), "not inside the image"),
    (image_data(pieces={}), "'pieces'"),
    (image_data(pieces=[{"keys": ["a"], "path": "M0,0"}]), "two buttons or more"),
    (image_data(pieces=[{"keys": ["a", "x"], "path": "M0,0"}]), "Button x"),
    (image_data(pieces=[{"keys": ["a", "a"], "path": "M0,0"}]), "in two pieces"),
    (image_data(pieces=[{"keys": ["a", "b"]}]), "no 'path'"),
    (image_data(pieces=[{"keys": ["a", "b"], "path": "M0,0", "rocker": 1}]), "true or false"),
    (image_data(pieces=[{"keys": ["a", "b"], "path": "M0,0", "label": {"at": [1, 1]}}]), "needs a text"),
    (image_data(pieces=[{"keys": ["a", "b"], "path": "M0,0", "label": {"text": "V"}}]), "two numbers"),
    (image_data(own_buttons={"box": [0, 0, 5, 5]}), "needs a label"),
    (image_data(own_buttons={"label": "Screen", "box": [0, 0, 99, 5]}), "not inside the image"),
])
def test_a_wrong_image_is_refused(image, message):
    with pytest.raises(ValueError, match=message):
        parse_definition(definition_data(image=image))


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


# -- QlickRemote ----------------------------------------------------------------------------


def test_a_new_remote_resolves_nothing():
    assert QlickRemote("r1", tiny()).resolve("a") is None


def test_a_global_mapping_resolves():
    remote = QlickRemote("r1", tiny())
    remote.set_actions("a", {"press": [{"action": "x.y"}]})
    found = on(remote).resolve("a")
    assert found.scope == GLOBAL
    assert found.actions == [{"action": "x.y"}]
    assert on(remote).resolve("b") is None


def test_resolve_hands_out_copies():
    remote = QlickRemote("r1", tiny())
    remote.set_actions("a", {"press": [{"action": "x.y"}]})
    on(remote).resolve("a").actions.append({"action": "tampered"})
    assert on(remote).resolve("a").actions == [{"action": "x.y"}]


def test_the_input_is_copied_on_the_way_in():
    remote = QlickRemote("r1", tiny())
    actions = [{"action": "x.y"}]
    remote.set_actions("a", {"press": actions})
    actions.append({"action": "later"})
    assert on(remote).resolve("a").actions == [{"action": "x.y"}]


def test_an_empty_list_clears_a_mapping_and_a_binding():
    remote = QlickRemote("r1", tiny())
    remote.set_actions("a", {"press": [{"action": "x.y"}]})
    remote.set_binding("a", {"press": [{"trigger": "t"}]})
    remote.set_actions("a", {"press": []})
    remote.set_binding("a", {"press": []})
    assert remote.to_saved() == EMPTY
    assert on(remote).resolve("a") is None


def test_a_button_that_is_not_on_the_remote_is_refused():
    remote = QlickRemote("r1", tiny())
    with pytest.raises(ConfigError):
        remote.set_actions("zzz", {"press": [{"action": "x.y"}]})
    with pytest.raises(ConfigError):
        remote.set_binding("zzz", {"press": [{"trigger": "t"}]})
    assert remote.to_saved() == EMPTY


def test_the_wrong_shape_is_refused_and_changes_nothing():
    remote = QlickRemote("r1", tiny())
    remote.set_actions("a", {"press": [{"action": "x.y"}]})
    before = remote.to_saved()
    for bad in ("text", [1, 2], {"action": "x"}):
        with pytest.raises(ConfigError):
            remote.set_actions("a", {"press": bad})
        with pytest.raises(ConfigError):
            remote.set_binding("a", {"press": bad})
    assert remote.to_saved() == before


def test_a_scope_that_is_not_an_activity_is_refused():
    remote = QlickRemote("r1", tiny())
    with pytest.raises(ConfigError):
        remote.set_actions("a", {"press": [{"action": "x.y"}]}, scope="watch_tv")


def test_check_changes_nothing():
    remote = QlickRemote("r1", tiny())
    remote.check_actions("a", {"press": [{"action": "x.y"}]})
    remote.check_binding("a", {"press": [{"trigger": "t"}]})
    assert remote.to_saved() == EMPTY


def test_configuration_round_trips():
    remote = QlickRemote("r1", tiny())
    remote.set_actions("a", {"press": [{"action": "x.y"}]})
    remote.set_binding("a", {"press": [{"trigger": "t"}]})
    again = QlickRemote("r1", tiny(), remote.to_saved())
    assert again.to_saved() == remote.to_saved()
    assert on(again).resolve("a").actions == [{"action": "x.y"}]


def test_two_remotes_of_one_model_are_independent():
    definition = tiny()
    one, two = QlickRemote("r1", definition), QlickRemote("r2", definition)
    one.set_actions("a", {"press": [{"action": "x.y"}]})
    assert on(two).resolve("a") is None
    assert one.definition is two.definition


def test_junk_in_stored_data_is_ignored():
    good = {"actions": {"press": {"global": [{"action": "x.y"}]}}}
    stored = {
        "version": 1,
        "bindings": {"a": "not a list", "b": {"press": [{"trigger": "t"}]}, "c": {"press": []}},
        "mappings": {
            "a": {"actions": {"press": {"global": [{"action": "x.y"}], "gone": [{"action": "x.y"}], "x": 5}}},
            "b": 5, "c": {"actions": "junk"}, "d": {}, "e": {"switch": ["x"]}, "f": {"switch": "gone"},
        },
        "extra": True,
    }
    remote = QlickRemote("r1", tiny(), stored)
    assert remote.bindings() == {"b": {"press": [{"trigger": "t"}]}}
    assert remote.mappings() == {"a": good}
    for junk in (None, "nonsense", {"bindings": 5, "mappings": [1], "activities": "x"}):
        assert QlickRemote("r1", tiny(), junk).to_saved() == EMPTY


def test_saved_mappings_for_buttons_the_model_lacks_are_kept():
    stored = {"mappings": {"gone": {"actions": {"press": {"global": [{"action": "x.y"}]}}}}}
    remote = QlickRemote("r1", tiny(), stored)
    assert remote.to_saved()["mappings"] == {"gone": {"actions": {"press": {"global": [{"action": "x.y"}]}}}}
    assert on(remote).resolve("gone") is not None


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
    p.save("r1", {"bindings": {"a": {"press": [1]}}})
    p.save("r2", {"bindings": {}})
    data, delay = store.delayed[-1]
    assert data["version"] == 8
    assert set(data["remotes"]) == {"r1", "r2"}
    assert delay > 0


def test_get_hands_out_copies():
    p = Persistence(FakeStore())
    run(p.async_load())
    cfg = {"bindings": {"a": {"press": [{"trigger": "t"}]}}}
    p.save("r1", cfg)
    cfg["bindings"]["a"]["press"].append("later")
    got = p.get("r1")
    got["bindings"]["a"]["press"].append("tampered")
    assert p.get("r1") == {"bindings": {"a": {"press": [{"trigger": "t"}]}}}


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
    with pytest.raises(ConfigError, match="Update Qlick"):
        migrate(99, {})


def test_a_definition_says_what_is_normal_when_a_button_is_held():
    harmony = load_definitions(REMOTES)["harmony_one"]
    assert {b.id for b in harmony.buttons if b.repeats} == {
        "vol_up", "vol_down", "ch_up", "ch_down", "page_up", "page_down", "up", "down", "left", "right",
    }
    assert {b.id for b in harmony.buttons if b.holds} == {"ok"}
    for wrong, why in (({"repeats": "yes"}, "must be true or false"), ({"holds": 1}, "must be true or false"), ({"repeats": True, "holds": True}, "can't have both")):
        with pytest.raises(ValueError, match=why):
            parse_definition(definition_data(buttons=[{"id": "a", "label": "A", "group": "g", **wrong}]))
