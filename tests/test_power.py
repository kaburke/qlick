"""Switching turns devices on and off: the DeviceTracker, the steps and the switch itself."""

import asyncio
from types import SimpleNamespace

import pytest
from fakes import FakeAdapter, FakeStore, qlick_from, run
from test_activities import needs, remote_with
from test_model import tiny
from test_runtime import GOOD, build
from test_wiring import Connection, entry, hass_with

from qlick import steps as steps_module
from qlick import tracker as tracker_module
from qlick import websocket_api
from qlick.errors import ConfigError
from qlick.executor import Executor, Step
from qlick.ha.power import HaPower
from qlick.persistence import Persistence
from qlick.tracker import DeviceTracker

TV, AMP, BOX = "media_player.tv", "switch.amp", "media_player.box"


async def home(adapter, *remote_ids, stored=None):
    """Qlick with these remotes. Each has Watch (TV and amp), Play (amp and box) and Idle."""
    q = qlick_from(adapter, Persistence(FakeStore(stored)), {"tiny": tiny()})
    await q.async_load()
    remotes = []
    for remote_id in remote_ids:
        remote = await q.async_add_remote(remote_id, "tiny")
        if not remote.activities():
            for name, devices in (("Watch", [TV, AMP]), ("Play", [AMP, BOX]), ("Idle", [])):
                remote.set_activity_devices(remote.add_activity(name).id, needs(*devices))
        remotes.append(remote)
    return q, *remotes


def off(*devices):
    adapter = FakeAdapter()
    adapter.power = dict.fromkeys(devices or (TV, AMP, BOX), False)
    return adapter


def ran(adapter):
    """What was sent since the last time this was asked."""
    found, adapter.ran = adapter.ran, []
    return found


# -- which devices change --------------------------------------------------------------------


@pytest.mark.parametrize("feedback", [True, False])
def test_a_switch_turns_on_what_is_needed_and_off_what_is_not(feedback):
    async def go():
        adapter = off() if feedback else FakeAdapter()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        assert ran(adapter) == [("on", TV), ("on", AMP)]
        await q.coordinator.switch(remote, "play")
        assert ran(adapter) == [("off", TV), ("on", BOX)]  # the amp stays on
        await q.coordinator.switch(remote, "play")
        assert ran(adapter) == []
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", AMP), ("off", BOX)]

    run(go())


def test_a_device_that_was_already_on_is_left_alone():
    async def go():
        adapter = off()
        adapter.power[TV] = True
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("on", AMP), ("off", AMP)]

    run(go())


def test_a_device_turned_off_by_hand_is_no_longer_qlicks(monkeypatch):
    monkeypatch.setattr(tracker_module, "POWER_SETTLE_TIME", 0)

    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        adapter.power[TV] = False
        await q.coordinator.switch(remote, None)
        adapter.power[TV] = True  # turned on again by hand
        await q.coordinator.switch(remote, "watch")
        await q.coordinator.switch(remote, None)
        assert [r for r in ran(adapter) if r[1] == TV] == [("on", TV)]

    run(go())


@pytest.mark.parametrize(
    ("before", "first", "second", "expected"),
    [
        (None, "watch", "play", [("on", TV), ("on", AMP), ("off", TV), ("on", BOX)]),
        ("watch", "play", "watch", [("off", TV), ("on", BOX), ("off", BOX), ("on", TV)]),
    ],
)
def test_switching_again_before_the_entities_have_caught_up(before, first, second, expected):
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, before)
        ran(adapter)
        adapter.follow = False  # the entities keep showing the old state
        await q.coordinator.switch(remote, first)
        await q.coordinator.switch(remote, second)
        assert ran(adapter) == expected
        await q.coordinator.switch(remote, None)
        assert sorted(ran(adapter)) == sorted(("off", d) for d in remote.activity(second).device_ids)

    run(go())


def test_the_entity_counts_again_once_it_has_had_time_to_catch_up(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(tracker_module.time, "monotonic", lambda: now[0])
    adapter = off()
    tracker = DeviceTracker(adapter)
    tracker.claim("r1", [TV])
    tracker.record(TV, True)  # the command was sent, but the TV never came on
    now[0] += 29
    assert tracker.claim("r1", [TV]).turn_on == ()
    now[0] += 2
    assert tracker.claim("r1", [TV]).turn_on == (TV,)


def test_a_shared_device_goes_off_with_the_last_remote_that_needs_it():
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        await q.coordinator.switch(one, "watch")
        await q.coordinator.switch(two, "watch")
        assert ran(adapter) == [("on", TV), ("on", AMP)]
        await q.coordinator.switch(one, None)
        assert ran(adapter) == []
        await q.coordinator.switch(two, "play")
        assert ran(adapter) == [("off", TV), ("on", BOX)]

    run(go())


def test_two_remotes_leaving_a_device_together_turn_it_off_once():
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        for remote in (one, two):
            await q.coordinator.switch(remote, "watch")
        ran(adapter)
        await asyncio.gather(*(q.coordinator.switch(r, None) for r in (one, two)))
        assert sorted(ran(adapter)) == [("off", TV), ("off", AMP)]

    run(go())


def test_changing_the_current_activitys_devices_counts_from_the_next_switch():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        ran(adapter)
        await q.configurator.set_activity_devices(remote, "watch", needs(AMP, BOX))
        assert ran(adapter) == []
        await q.coordinator.switch(remote, None)
        assert sorted(ran(adapter)) == [("off", TV), ("off", AMP)]

    run(go())


def test_after_a_restart_the_current_activitys_devices_are_taken_to_be_on():
    async def go():
        q, remote = await home(off(), "r1")
        await q.coordinator.switch(remote, "watch")
        stored = {"remotes": {"r1": remote.to_saved()}}
        for power, expected in (({}, [("off", TV), ("off", AMP)]), ({TV: False, AMP: True}, [("off", AMP)])):
            adapter = FakeAdapter()
            adapter.power = power
            q, remote = await home(adapter, "r1", stored=stored)
            assert ran(adapter) == [] and remote.current_activity.id == "watch"
            await q.coordinator.switch(remote, None)
            assert ran(adapter) == expected

    run(go())


def test_a_remote_that_is_removed_no_longer_holds_its_devices():
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        for remote in (one, two):
            await q.coordinator.switch(remote, "watch")
        ran(adapter)
        await q.async_remove_remote("r1")
        assert ran(adapter) == []
        await q.coordinator.switch(two, None)
        assert ran(adapter) == [("off", TV), ("off", AMP)]

    run(go())


# -- steps that go wrong ------------------------------------------------------------------------


def test_a_failed_or_endless_step_does_not_stop_the_rest(monkeypatch, caplog):
    monkeypatch.setattr(steps_module, "POWER_TIME_LIMIT", 0.01)

    async def go():
        adapter = FakeAdapter()
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("watch", needs(TV, AMP, BOX))
        adapter.fail, adapter.hang = {TV}, {AMP}
        await q.coordinator.switch(remote, "watch")
        assert ran(adapter) == [("on", TV), ("on", AMP), ("on", BOX)]
        assert remote.current_activity.id == "watch" and not remote.switching
        assert TV in caplog.text and "did not finish in time" in caplog.text
        assert all(script.unloaded for script in adapter.scripts)
        # Only what worked is Qlick's to turn off.
        adapter.fail, adapter.hang = set(), set()
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", BOX)]

    run(go())


def test_steps_report_which_worked_and_refused_ones_count():
    adapter = FakeAdapter()
    steps = [Step("a", [{"action": "bad.x"}]), Step("b", GOOD), Step("c", [{"action": "x.boom"}])]

    async def go():
        found = Executor(adapter).run_steps([[steps[0]], [], steps[1:]], "ctx")
        return [(step.name, worked) async for step, worked in found]

    assert run(go()) == [("a", False), ("b", True), ("c", False)]
    assert adapter.scripts[0].runs == [({}, "ctx")]


# -- waiting for devices, and the activities' own actions -------------------------------------


def said(text):
    return [{"action": "test.say", "data": {"text": text}}]


async def with_actions(adapter):
    """Watch and Play each say something when they start and when they end."""
    q, remote = await home(adapter, "r1")
    for activity in ("watch", "play"):
        for phase in ("startup", "shutdown"):
            await q.configurator.set_activity_actions(remote, activity, phase, said(f"{activity} {phase}"))
    return q, remote


def order(adapter):
    """Everything that ran, as text, in order."""
    found, adapter.done = adapter.done, []
    return found


def test_the_order_of_a_switch():
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        remote.set_activity_devices("play", [{"entity_id": AMP}, {"entity_id": BOX, "ready": 1500}])
        await q.coordinator.switch(remote, "watch")
        assert order(adapter) == [f"on {TV}", f"on {AMP}", "watch startup"]
        await q.coordinator.switch(remote, "play")
        assert order(adapter) == ["watch shutdown", f"off {TV}", f"on {BOX}", "delay 1500", "play startup"]
        await q.coordinator.switch(remote, None)
        assert order(adapter) == ["play shutdown", f"off {AMP}", f"off {BOX}"]

    run(go())


def test_failing_actions_do_not_stop_the_switch(caplog):
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        await q.configurator.set_activity_actions(remote, "watch", "startup", said("boom"))
        await q.configurator.set_activity_actions(remote, "watch", "shutdown", said("boom"))
        await q.coordinator.switch(remote, "watch")
        assert remote.current_activity.id == "watch" and "The startup of Watch failed" in caplog.text
        order(adapter)
        await q.coordinator.switch(remote, "play")
        assert remote.current_activity.id == "play" and "The shutdown of Watch failed" in caplog.text
        assert order(adapter) == [f"off {TV}", f"on {BOX}", "play startup"]

    run(go())


def test_only_devices_just_turned_on_are_waited_for():
    async def go():
        adapter = off()
        adapter.power[AMP] = True
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("watch", [{"entity_id": TV, "ready": 5}, {"entity_id": AMP, "ready": 7}])
        await q.coordinator.switch(remote, "watch")
        assert order(adapter) == [f"on {TV}", "delay 5"]

    run(go())


def test_devices_are_waited_for_together_and_one_that_never_comes_on_is_given_up(monkeypatch, caplog):
    monkeypatch.setattr(steps_module, "READY_TIME_LIMIT", 0.01)

    async def go():
        adapter = off()
        adapter.waits_forever = {TV}
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices(
            "watch", [{"entity_id": TV, "ready": "when_on"}, {"entity_id": AMP, "ready": "when_on"},
                      {"entity_id": BOX, "ready": 5}])
        await q.configurator.set_activity_actions(remote, "watch", "startup", said("hello"))
        await q.coordinator.switch(remote, "watch")
        assert order(adapter)[3:] == [f"wait {AMP}", "delay 5", "hello"]
        assert f"Waiting for {TV} did not finish in time" in caplog.text
        assert remote.current_activity.id == "watch"

    run(go())


def test_the_time_an_entity_has_to_catch_up_starts_again_when_the_device_is_ready(monkeypatch):
    async def go(ready, fails):
        now = [100.0]
        monkeypatch.setattr(tracker_module.time, "monotonic", lambda: now[0])
        adapter = off()
        adapter.follow = False
        adapter.fail = {TV} if fails else set()
        adapter.on_wait = lambda: now.__setitem__(0, now[0] + 40)
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("watch", [{"entity_id": TV, "ready": ready}])
        await q.coordinator.switch(remote, "watch")
        ran(adapter)
        await q.coordinator.switch(remote, None)
        return ran(adapter)

    assert run(go(40_000, False)) == [("off", TV)]
    assert run(go(40_000, True)) == []
    assert run(go("when_on", True)) == [("off", TV)]  # it reported that it is on


# -- a switch is atomic -----------------------------------------------------------------------------


async def started(adapter, q, remote, target):
    """A switch that is waiting for its first command to finish."""
    task = asyncio.create_task(q.coordinator.switch(remote, target))
    while not adapter.ran:
        await asyncio.sleep(0)
    return task


def test_during_a_switch_action_buttons_do_nothing_and_the_old_activity_stays_current():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.set_actions("a", GOOD)
        seen = []
        remote.subscribe(lambda: seen.append((remote.switching, remote.current_activity)))
        await q.coordinator.switch(remote, "idle")
        assert (await q.coordinator.press(remote, "a"))["mapped"]
        task = await started(adapter, q, remote, "watch")
        assert remote.switching and remote.current_activity.id == "idle"
        assert await q.coordinator.press(remote, "a") == {"mapped": False}
        await task
        assert (await q.coordinator.press(remote, "a"))["mapped"]
        assert [(s, a and a.id) for s, a in seen] == [
            (True, None), (False, "idle"), (True, "idle"), (False, "watch")]

    run(go())


def test_switches_take_turns_in_the_order_pressed():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.add_button("C")
        for button, target in (("a", "watch"), ("b", "play"), ("c", None)):
            remote.set_switch(button, target)
        await asyncio.gather(*(q.coordinator.press(remote, b) for b in ("a", "a", "b", "c")))
        assert ran(adapter) == [
            ("on", TV), ("on", AMP), ("off", TV), ("on", BOX), ("off", AMP), ("off", BOX)]
        assert remote.current_activity is None

    run(go())


def test_remotes_do_not_wait_for_each_other():
    async def go():
        adapter = off()
        adapter.hang = {TV}
        q, one, two = await home(adapter, "r1", "r2")
        task = await started(adapter, q, one, "watch")
        await q.coordinator.switch(two, "play")
        assert two.current_activity.id == "play" and one.switching
        task.cancel()

    run(go())


def test_a_switch_completes_when_whoever_asked_for_it_is_cancelled():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        task = await started(adapter, q, remote, "watch")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await q.coordinator.finish(remote)
        assert remote.current_activity.id == "watch" and not remote.switching
        assert q.persistence.get("r1")["state"]["current_activity"] == "watch"

    run(go())


def test_an_unexpected_error_leaves_the_old_activity_and_working_buttons(monkeypatch):
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")

        def breaks(*_args):
            raise RuntimeError("broken")

        monkeypatch.setattr(q.executor, "run_steps", breaks)
        with pytest.raises(RuntimeError):
            await q.coordinator.switch(remote, "watch")
        assert remote.current_activity is None and not remote.switching

    run(go())


def test_removing_a_remote_cancels_its_switches():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "idle")
        remote.set_switch("a", "play")
        task = await started(adapter, q, remote, "watch")
        waiting = asyncio.create_task(q.coordinator.press(remote, "a"))
        await asyncio.sleep(0)
        await q.async_remove_remote("r1")
        assert not remote.switching and remote.current_activity.id == "idle"
        await task  # whoever asked for it gets no error
        await waiting
        assert ran(adapter) == [("on", TV)]
        assert q.persistence.get("r1")["state"]["current_activity"] == "idle"
        assert all(script.unloaded for script in adapter.scripts)

    run(go())


def test_a_reloaded_remote_knows_which_devices_were_turned_off():
    async def go():
        adapter = FakeAdapter()  # the entities cannot tell
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        adapter.hang = {BOX}
        task = asyncio.create_task(q.coordinator.switch(remote, "play"))
        while ("on", BOX) not in adapter.ran:
            await asyncio.sleep(0)
        remote = await q.async_add_remote("r1", "tiny")  # reloads it
        await task
        assert remote.current_activity.id == "watch"
        ran(adapter)
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", AMP)]  # the TV is off already

    run(go())


@pytest.mark.parametrize(
    ("deleted", "current", "left"),
    [("idle", "watch", ["watch", "play"]), ("watch", None, ["play", "idle"])],
)
def test_deleting_an_activity_waits_for_the_switch(deleted, current, left):
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "idle")
        task = await started(adapter, q, remote, "watch")
        conn, hass = Connection(), hass_with(entry("r1"), qlick=q)
        msg = {"id": 1, "remote_id": "r1", "activity_id": deleted}
        await websocket_api.ws_activity_delete(hass, conn, msg)
        assert not remote.switching and conn.errors == []
        await task
        assert [a.id for a in remote.activities()] == left
        assert (remote.current_activity and remote.current_activity.id) == current
        turned_off = [("off", TV), ("off", AMP)] if current is None else []
        assert ran(adapter) == [("on", TV), ("on", AMP), *turned_off]

    run(go())


def test_the_saved_state_and_a_missing_activity():
    adapter, store, persistence, _e, coordinator, *_ = build()
    remote = remote_with("TV")
    with pytest.raises(ConfigError):
        run(coordinator.switch(remote, "nope"))
    assert store.delayed == [] and not remote.switching
    run(coordinator.switch(remote, "tv"))
    assert persistence.get("r1")["state"]["current_activity"] == "tv"


# -- reading an entity -------------------------------------------------------------------------------


def test_an_entity_that_only_assumes_its_state_cannot_tell():
    def state(value, **attributes):
        return SimpleNamespace(state=value, attributes=attributes)

    states = {
        "a.on": state("on"), "a.idle": state("idle"), "a.off": state("off"), "a.standby": state("standby"),
        "a.guess": state("on", assumed_state=True), "a.gone": state("unavailable"), "a.new": state("unknown"),
    }
    power = HaPower(SimpleNamespace(states=states))
    found = {name: power.is_on(name) for name in (*states, "a.missing")}
    assert found == {
        "a.on": True, "a.idle": True, "a.off": False, "a.standby": False,
        "a.guess": None, "a.gone": None, "a.new": None, "a.missing": None,
    }


def test_claiming_twice_counts_once():
    adapter = FakeAdapter()
    tracker = DeviceTracker(adapter)
    for _ in range(2):
        tracker.claim("r1", [TV])
    tracker.record(TV, True)
    assert tracker.claim("r1", []).turn_off == (TV,)
