"""A remote's own buttons: the ones the user adds, beside those of the remote's model."""

import asyncio

import pytest
from fakes import run
from test_activities import remote_with
from test_model import tiny
from test_runtime import GOOD, build, make_qlick
from test_trigger_import import make, src
from test_wiring import Connection, entry, hass_with

from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.qlick_remote import QlickRemote
from qlick.trigger_import import SourceRemote
from qlick.trigger_importer import Pick

TRIGGER = [{"trigger": "t"}]


def labels(remote):
    return [b.label for b in remote.own_buttons()]


def test_an_added_button_works_like_any_other():
    adapter, _s, _p, _e, coordinator, _l, configurator = build()
    remote = remote_with("TV")
    run(configurator.add_button(remote, " My  Netflix "))
    assert labels(remote) == ["My Netflix"]
    assert [b.id for b in remote.buttons()][-1] == "my_netflix"
    run(configurator.set_binding(remote, "my_netflix", {"press": TRIGGER}))
    run(configurator.set_actions(remote, "my_netflix", {"press": GOOD}, "tv"))
    remote.activate("tv")
    run(adapter.live()[0].fire())
    assert adapter.scripts[0].runs
    run(configurator.set_switch(remote, "my_netflix", None))
    run(adapter.live()[0].fire())
    assert remote.current_activity is None


def test_names_are_unique_on_a_remote():
    remote = remote_with()
    remote.add_button("Netflix")
    for name in ("netflix", " NETFLIX ", "a", "", "  ", 5):
        with pytest.raises(ConfigError):
            remote.add_button(name)
    remote.add_button("Hulu")
    with pytest.raises(ConfigError):
        remote.rename_button("hulu", "Netflix")
    remote.rename_button("hulu", "HULU")
    assert labels(remote) == ["Netflix", "HULU"]


def test_their_order_can_be_changed_and_is_saved():
    _a, _s, persistence, _e, _c, _l, configurator = build()
    remote = remote_with()
    for name in ("One", "Two", "Three"):
        run(configurator.add_button(remote, name))
    run(configurator.move_button(remote, "three", 0))
    run(configurator.move_button(remote, "one", 2))
    assert labels(remote) == ["Three", "Two", "One"]
    assert [b["id"] for b in persistence.get("r1")["buttons"]] == ["three", "two", "one"]
    for position in (-1, 3, "0", True, None):
        with pytest.raises(ConfigError, match="no such place"):
            remote.move_button("two", position)
    assert labels(remote) == ["Three", "Two", "One"]


def test_a_rename_keeps_the_settings_and_the_old_id():
    remote = remote_with()
    remote.add_button("Netflix")
    remote.set_binding("netflix", {"press": TRIGGER})
    remote.rename_button("netflix", "Films")
    assert remote.bindings() == {"netflix": {"press": TRIGGER}}
    assert remote.add_button("Netflix").id == "netflix_2"


def test_the_models_buttons_cannot_be_changed():
    remote = remote_with()
    for change in (lambda: remote.rename_button("a", "X"), lambda: remote.delete_button("a"),
                   lambda: remote.move_button("a", 0)):
        with pytest.raises(ConfigError, match="part of the remote model"):
            change()
    with pytest.raises(ConfigError, match="not on this remote"):
        remote.delete_button("nope")


def test_deleting_removes_its_triggers_mapping_and_scripts():
    adapter, _s, persistence, _e, _co, _l, configurator = build()
    remote = remote_with("TV")
    run(configurator.add_button(remote, "Netflix"))
    run(configurator.set_binding(remote, "netflix", {"press": TRIGGER}))
    for scope in ("global", "tv"):
        run(configurator.set_actions(remote, "netflix", {"press": GOOD}, scope))
    run(configurator.delete_button(remote, "netflix"))
    assert adapter.live() == [] and all(s.unloaded for s in adapter.scripts)
    saved = persistence.get("r1")
    assert (saved["buttons"], saved["bindings"], saved["mappings"]) == ([], {}, {})


def test_deleting_clears_its_problems():
    *_, configurator = build()
    remote = remote_with(config={
        "buttons": [{"id": "x", "label": "X"}],
        "bindings": {"x": {"press": [{"trigger": "bad"}]}},
        "mappings": {"x": {"actions": {"press": {"global": [{"action": "bad.x"}]}}}},
    })
    run(configurator.activate(remote))
    assert {p["category"] for p in configurator.problems("r1")} == {"bad"}
    run(configurator.delete_button(remote, "x"))
    assert configurator.problems("r1") == []


def test_a_trigger_saved_while_its_button_is_deleted_does_not_stay_live():
    adapter, *_, configurator = build()
    remote = remote_with()
    remote.add_button("Netflix")
    attach = adapter.attach_triggers

    async def slow(*args):
        await asyncio.sleep(0)
        return await attach(*args)

    adapter.attach_triggers = slow

    async def both():
        return await asyncio.gather(
            configurator.set_binding(remote, "netflix", {"press": TRIGGER}),
            configurator.delete_button(remote, "netflix"),
            return_exceptions=True,
        )

    assert isinstance(run(both())[0], ConfigError)
    assert adapter.live() == [] and remote.bindings() == {}


def test_own_buttons_are_saved_and_junk_is_left_out():
    remote = remote_with()
    remote.add_button("Netflix")
    remote.set_switch("netflix", None)
    assert QlickRemote("r1", tiny(), remote.to_saved()).to_saved() == remote.to_saved()
    junk = [5, {}, {"id": "a", "label": "Taken"}, {"id": "x y", "label": "X"}, {"id": ["x"], "label": "X"},
            {"id": "ok", "label": " "}, {"id": "ok", "label": "Fine"}, {"id": "ok", "label": "Again"}]
    assert labels(remote_with(config={"buttons": junk})) == ["Fine"]
    assert labels(remote_with(config={"buttons": 5})) == []


def test_two_remotes_of_one_model_have_their_own():
    one, two = remote_with(), remote_with()
    one.add_button("Netflix")
    assert labels(two) == [] and not two.has_button("netflix")


def test_the_import_matches_them_too():
    q, adapter = make()
    remote = q.remote("r1")
    run(q.configurator.add_button(remote, "Netflix"))
    adapter.sources = [SourceRemote("h1", "Onkyo", (src("netflix", "n"),))]
    assert q.trigger_importer.propose(remote, "h1") == {"netflix": "n"}
    assert run(q.trigger_importer.apply(remote, "h1", {"netflix": Pick("n")})) == {}
    assert "netflix" in remote.bindings()


def test_the_commands_add_rename_and_delete():
    q, *_ = make_qlick()
    run(q.async_add_remote("r1", "tiny"))
    hass, conn = hass_with(entry("r1"), qlick=q), Connection()

    def send(command, **msg):
        run(command(hass, conn, {"id": 1, "remote_id": "r1", **msg}))
        return conn.results[-1][1] if conn.results else None

    shown = send(websocket_api.ws_button_add, name="Netflix")
    assert shown["own_buttons"] == ["netflix"]
    assert shown["remote"]["buttons"][-1] == {"id": "netflix", "label": "Netflix", "group": "added", "repeats": False, "holds": False}
    assert shown["remote"]["groups"][-1] == {"id": "added", "label": "Added buttons"}
    shown = send(websocket_api.ws_button_rename, button="netflix", name="Films")
    assert shown["remote"]["buttons"][-1]["label"] == "Films"
    send(websocket_api.ws_button_add, name="Lights")
    assert send(websocket_api.ws_button_move, button="lights", position=0)["own_buttons"] == ["lights", "netflix"]
    send(websocket_api.ws_button_delete, button="lights")
    send(websocket_api.ws_button_add, name="Films")
    assert conn.errors[-1][1] == "invalid_config"
    assert send(websocket_api.ws_button_delete, button="netflix")["own_buttons"] == []
