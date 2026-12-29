"""State changes that are not button presses, and flagging triggers on missing entities."""

import sys
import types
from types import SimpleNamespace

from fakes import FakeAdapter, FakeStore, drawn, on, qlick_from, run

from qlick.websocket_api import payload
from qlick.definition import parse_definition
from qlick.ha.references import HaReferences
from qlick.listener import Listener, not_a_press
from qlick.persistence import Persistence
from qlick.qlick_remote import QlickRemote
from qlick.tracker import DeviceTracker
from qlick.coordinator import Coordinator
from qlick.executor import Executor

DEFINITION = parse_definition(drawn(
    {"id": "tiny", "name": "Tiny", "groups": [{"id": "g", "label": "G"}],
     "buttons": [{"id": "a", "label": "A", "group": "g"}, {"id": "b", "label": "B", "group": "g"}]}
))


def change(old, new, platform="state"):
    s = lambda v: None if v is None else SimpleNamespace(state=v)
    return {"trigger": {"platform": platform, "from_state": s(old), "to_state": s(new)}}


def test_ordinary_changes_are_presses():
    assert not_a_press(change("2026-12-22T05:00:00", "2026-12-22T05:00:05")) is False
    assert not_a_press(change("unknown", "2026-12-22T05:00:05")) is False  # the first press ever
    assert not_a_press(change("off", "on")) is False


def test_these_are_not_presses():
    assert not_a_press(change("unavailable", "2026-12-22T05:00:00")) is True  # restored after start or reload
    assert not_a_press(change("2026-12-22T05:00:00", "unavailable")) is True
    assert not_a_press(change("2026-12-22T05:00:00", "unknown")) is True
    assert not_a_press(change(None, "2026-12-22T05:00:00")) is True  # entity appeared
    assert not_a_press(change("2026-12-22T05:00:00", None)) is True  # entity removed


def test_other_kinds_of_trigger_always_pass():
    assert not_a_press(change("unavailable", None, platform="event")) is False
    assert not_a_press({}) is False
    assert not_a_press({"trigger": "text"}) is False


def test_dict_states_work_too():
    v = {"trigger": {"platform": "state", "from_state": {"state": "unavailable"}, "to_state": {"state": "x"}}}
    assert not_a_press(v) is True


def test_the_listener_drops_them_before_the_action():
    adapter = FakeAdapter()
    ex = Executor(adapter)
    listener = Listener(adapter, Coordinator(ex, DeviceTracker(adapter), Persistence(FakeStore())))
    remote = on(QlickRemote("r1", DEFINITION, {"mappings": {"a": {"actions": {"press": {"global": [{"action": "x.y"}]}}}}}))
    run(listener.bind(remote, "a", {"press": [{"trigger": "state", "entity_id": "event.e"}]}))
    reg = adapter.live()[0]
    run(reg.fire(change("unavailable", "2026-12-22T05:00:00")))
    run(reg.fire(change("2026-12-22T05:00:00", "unavailable")))
    assert adapter.scripts == []
    run(reg.fire(change("2026-12-22T05:00:00", "2026-12-22T05:00:09")))
    assert len(adapter.scripts) == 1 and adapter.scripts[0].runs


# -- things that are referred to but are not there --------------------------------------------------


class Registry:
    """A registry that knows some ids, under the method name Home Assistant uses."""

    def __init__(self, method, known):
        setattr(self, method, lambda item: object() if item in known else None)


def stub_module(monkeypatch, name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)
    parent, _, child = name.rpartition(".")
    monkeypatch.setattr(sys.modules[parent], child, module, raising=False)
    return module


class TargetKey:
    AREA_ID, FLOOR_ID, LABEL_ID = "area_id", "floor_id", "label_id"


def adapter_with(monkeypatch, states=(), devices=(), areas=(), floors=(), labels=(), triggers=None):
    """An adapter whose Home Assistant knows exactly these things.

    `triggers` maps a trigger's "id" to what Home Assistant's extraction gives for it.
    """
    gets = {"states": states}
    stub_module(monkeypatch, "homeassistant.const", TargetKey=TargetKey)
    stub_module(monkeypatch, "homeassistant.helpers.device_registry",
                async_get=lambda hass: Registry("async_get", devices))
    stub_module(monkeypatch, "homeassistant.helpers.area_registry",
                async_get=lambda hass: Registry("async_get_area", areas))
    stub_module(monkeypatch, "homeassistant.helpers.floor_registry",
                async_get=lambda hass: Registry("async_get_floor", floors))
    stub_module(monkeypatch, "homeassistant.helpers.label_registry",
                async_get=lambda hass: Registry("async_get_label", labels))
    found = triggers or {}

    def ids(kind):
        def extract(conf, key=None):
            what = found[conf["id"]]
            if key is not None:
                kind_name = {"area_id": "area", "floor_id": "floor", "label_id": "label"}[key]
                if isinstance(what.get(kind_name), Exception):
                    raise what[kind_name]
                return what.get(kind_name, [])
            return what.get(kind, [])
        return extract

    stub_module(monkeypatch, "homeassistant.helpers.trigger",
                async_extract_entities=ids("entity"), async_extract_devices=ids("device"),
                async_extract_targets=ids(None))
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda eid: object() if eid in gets["states"] else None))
    return HaReferences(hass)


def test_triggers_report_each_kind_of_missing_thing_once_in_a_fixed_order(monkeypatch):
    a = adapter_with(monkeypatch, states={"event.here"}, devices={"d1"}, areas={"a1"},
                     triggers={"t1": {"entity": ["event.here", "event.gone"], "device": ["d1", "dgone"],
                                      "area": ["a1"], "floor": ["f9"], "label": ["l9"]},
                               "t2": {"entity": ["event.gone2"], "label": ["l8"]}})
    got = a.missing_in_triggers([{"id": "t1"}, {"id": "t2"}])
    assert got == ["missing_entity", "missing_device", "missing_floor", "missing_label"]


def test_nothing_missing_means_no_categories(monkeypatch):
    a = adapter_with(monkeypatch, states={"event.here"}, devices={"d1"}, areas={"a1"}, floors={"f1"}, labels={"l1"},
                     triggers={"t": {"entity": "event.here", "device": ["d1"], "area": ["a1"], "floor": ["f1"], "label": ["l1"]}})
    assert a.missing_in_triggers([{"id": "t"}]) == []
    assert a.missing_in_triggers([]) == []


def test_an_unavailable_entity_is_not_missing_but_a_gone_one_is(monkeypatch):
    # an unavailable entity has a state; a deleted or disabled one has none
    a = adapter_with(monkeypatch, states={"event.unavailable"},
                     triggers={"ok": {"entity": ["event.unavailable"]}, "gone": {"entity": ["event.gone"]}})
    assert a.missing_in_triggers([{"id": "ok"}]) == []
    assert a.missing_in_triggers([{"id": "gone"}]) == ["missing_entity"]


def test_templates_all_none_and_non_ids_are_not_looked_up(monkeypatch):
    a = adapter_with(monkeypatch, triggers={"t": {"entity": ["{{ x }}", "all", "none", "not an id", None, 5]}})
    assert a.missing_in_triggers([{"id": "t"}]) == []


def test_a_trigger_that_cannot_be_read_does_not_break_the_others(monkeypatch):
    a = adapter_with(monkeypatch, triggers={"odd": {"area": RuntimeError("odd")}, "t": {"entity": ["event.gone"]}})
    assert a.missing_in_triggers([{"id": "odd"}, {"id": "t"}]) == ["missing_entity"]


def test_a_lookup_that_fails_does_not_flag_anything(monkeypatch):
    a = adapter_with(monkeypatch, triggers={"t": {"device": ["d1"]}})
    stub_module(monkeypatch, "homeassistant.helpers.device_registry", async_get=lambda hass: 1 / 0)
    assert a.missing_in_triggers([{"id": "t"}]) == []


def script(**refs):
    return SimpleNamespace(**{f"referenced_{k}": v for k, v in refs.items()})


def test_scripts_report_what_they_refer_to_that_is_missing(monkeypatch):
    a = adapter_with(monkeypatch, states={"light.on"}, areas={"lounge"})
    got = a.missing_in_script(script(entities={"light.on", "notify.dolos"}, devices=set(),
                                     areas={"lounge", "attic"}, floors=set(), labels=set()))
    assert got == ["missing_entity", "missing_area"]
    assert a.missing_in_script(script(entities={"light.on"}, devices=set(), areas=set(), floors=set(), labels=set())) == []


def test_a_script_that_cannot_list_a_kind_still_reports_the_others(monkeypatch):
    a = adapter_with(monkeypatch)

    class Odd:
        referenced_entities = {"light.gone"}

        @property
        def referenced_devices(self):
            raise RuntimeError("odd")

    assert a.missing_in_script(Odd()) == ["missing_entity"]


# -- the panel's problems -----------------------------------------------------------------------------


def qlick_with(adapter):
    q = qlick_from(adapter, Persistence(FakeStore()), {"tiny": DEFINITION})
    run(q.async_load())
    return q, run(q.async_add_remote("r1", "tiny"))


def test_missing_things_show_up_as_problems_in_the_payload():
    adapter = FakeAdapter()
    adapter.missing_in_triggers = lambda validated: ["missing_entity", "missing_device"] if "gone" in str(validated) else []
    adapter.missing_in_script = lambda script: ["missing_area"] if "attic" in str(script.actions) else []
    q, remote = qlick_with(adapter)
    run(q.configurator.set_binding(remote, "a", {"press": [{"trigger": "state", "entity_id": "event.gone"}]}))
    run(q.configurator.set_binding(remote, "b", {"press": [{"trigger": "state", "entity_id": "event.fine"}]}))
    run(q.configurator.set_actions(remote, "a", {"press": [{"action": "light.turn_on", "target": {"area_id": "attic"}}]}))
    problems = payload(q, q.remote("r1"), "Lounge")["problems"]
    assert [(p["where"], p["button"], p["kind"], p["category"], p["text"]) for p in problems] == [
        ("bindings.a.press", "a", "trigger", "missing_entity", "missing entity in trigger"),
        ("bindings.a.press", "a", "trigger", "missing_device", "missing device in trigger"),
        ("mappings.global.a.press", "a", "action", "missing_area", "missing area in action"),
    ]
    adapter.missing_in_triggers = lambda validated: []
    adapter.missing_in_script = lambda script: []
    assert payload(q, q.remote("r1"), "Lounge")["problems"] == []


def test_refused_and_missing_problems_can_both_be_on_one_button():
    adapter = FakeAdapter()
    adapter.missing_in_triggers = lambda validated: ["missing_entity"]
    q = qlick_from(adapter, Persistence(FakeStore({"version": 1, "remotes": {"r1": {
        "bindings": {"a": {"press": [{"trigger": "state", "entity_id": "event.e"}]}, "ghost": {"press": [{"trigger": "state", "entity_id": "event.e"}]}},
        "mappings": {"a": {"actions": {"press": {"global": [{"action": "bad.thing"}]}}}, "ghost": {"actions": {"press": {"global": [{"action": "x.y"}]}}}}}}})), {"tiny": DEFINITION})
    run(q.async_load())
    run(q.async_add_remote("r1", "tiny"))
    got = {(p["where"], p["category"]) for p in payload(q, q.remote("r1"), "Lounge")["problems"]}
    assert got == {
        ("bindings.a.press", "missing_entity"),
        ("mappings.global.a.press", "bad"),
        ("bindings.ghost.press", "not_on_remote"),
        ("mappings.global.ghost.press", "not_on_remote"),
    }


def test_a_problem_names_the_button_and_the_category_in_short_words():
    from qlick.problems import make_problem

    p = make_problem("mappings.global.menu.press", "bad", "Invalid thing")
    assert (p["button"], p["kind"], p["text"], p["message"]) == ("menu", "action", "bad action", "Invalid thing")
    assert make_problem("bindings.num_5.press", "not_on_remote")["text"] == "not on this remote"
    assert make_problem("bindings.num_5.press", "missing_label")["text"] == "missing label in trigger"
