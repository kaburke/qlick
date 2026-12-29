"""Switching turns devices on and off: the DeviceTracker, the steps and the switch itself."""

import asyncio
import gc
import random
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
from qlick.activity import Device
from qlick.errors import ConfigError
from qlick.executor import Executor, Step
from qlick.ha.power import HaPower
from qlick.mapping import CURRENT
from qlick.persistence import Persistence
from qlick.remote import QlickRemoteEntity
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


async def settled(q, remote):
    """Until nothing is left to turn off. A switch to an activity does not wait for that."""
    if tasks := q.coordinator._work[remote].tasks:
        await asyncio.wait(set(tasks))


async def switched(q, remote, target):
    await q.coordinator.switch(remote, target)
    await settled(q, remote)


# -- which devices change --------------------------------------------------------------------


@pytest.mark.parametrize("feedback", [True, False])
def test_a_switch_turns_on_what_is_needed_and_off_what_is_not(feedback):
    async def go():
        adapter = off() if feedback else FakeAdapter()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        assert ran(adapter) == [("on", TV), ("on", AMP)]
        await switched(q, remote, "play")
        assert sorted(ran(adapter)) == [("off", TV), ("on", BOX)]  # the amp stays on
        await q.coordinator.switch(remote, "play")
        assert ran(adapter) == []
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", AMP), ("off", BOX)]

    run(go())


def test_a_device_that_is_on_is_not_turned_on_again_but_is_turned_off_after():
    async def go():
        adapter = off()
        adapter.power[TV] = True
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        assert ran(adapter) == [("on", AMP)]
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", TV), ("off", AMP)]

    run(go())


def test_a_device_switched_by_hand_is_turned_off_only_if_it_is_on(monkeypatch):
    monkeypatch.setattr(tracker_module, "POWER_SETTLE_TIME", 0)

    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, "watch")
        adapter.power[TV] = False
        ran(adapter)
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", AMP)]
        await q.coordinator.switch(remote, "watch")
        adapter.power[TV] = False
        adapter.power[TV] = True  # off and on again by hand
        ran(adapter)
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", TV), ("off", AMP)]

    run(go())


def test_off_again_turns_off_what_is_still_on():
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        await q.coordinator.switch(one, "watch")
        adapter.fail = {TV}
        await q.coordinator.switch(one, None)
        await q.coordinator.switch(two, "play")  # needs the amp
        adapter.fail = set()
        ran(adapter)
        for expected in ([("off", TV)], []):
            await q.coordinator.switch(one, None)
            assert ran(adapter) == expected
            assert one.current_activity is None and not one.switching

    run(go())


@pytest.mark.parametrize(
    ("before", "first", "second", "expected"),
    [
        (None, "watch", "play", [[("on", TV), ("on", AMP)], [("off", TV), ("on", BOX)]]),
        ("watch", "play", "watch", [[("off", TV), ("on", BOX)], [("off", BOX), ("on", TV)]]),
    ],
)
def test_switching_again_before_the_entities_have_caught_up(before, first, second, expected):
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, before)
        ran(adapter)
        adapter.follow = False  # the entities keep showing the old state
        for target, sent in zip((first, second), expected):
            await switched(q, remote, target)
            assert sorted(ran(adapter)) == sorted(sent)
        await q.coordinator.switch(remote, None)
        assert sorted(ran(adapter)) == sorted(("off", d) for d in remote.activity(second).device_ids)

    run(go())


def test_the_entity_counts_again_once_it_has_had_time_to_catch_up(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(tracker_module.time, "monotonic", lambda: now[0])
    adapter = off()
    tracker = DeviceTracker(adapter)
    tracker.claim("r1", [TV])
    tracker.record_on(Device(TV), True)  # the command was sent, but the TV never came on
    now[0] += 29
    assert tracker.changes("r1").turn_on == ()
    now[0] += 2
    assert tracker.changes("r1").turn_on == (TV,)


def test_a_device_is_not_judged_while_it_starts_and_a_delay_is_not_the_time_to_catch_up(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(tracker_module.time, "monotonic", lambda: now[0])
    tracker = DeviceTracker(off())
    tracker.claim("r1", [TV])
    tracker.record_on(Device(TV, 70_000), True)
    now[0] += 69
    assert tracker.changes("r1").turn_on == () and tracker.ready_in(TV) == 1
    now[0] += 2
    assert tracker.changes("r1").turn_on == (TV,)  # its entity had 30 seconds long ago
    tracker.record_on(Device(TV, 70_000), True)
    tracker.claim("r1", [])
    assert tracker.changes("r1") == ((), (), (TV,))
    now[0] += 71
    assert tracker.changes("r1") == ((), (), ())  # it never came on, so there is nothing to do


def test_two_remotes_waiting_to_turn_off_a_device_do_it_once():
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        for remote in (one, two):
            remote.set_activity_devices("watch", [{"entity_id": TV, "ready": 150}])
        await switched(q, one, "watch")
        await switched(q, one, None)
        adapter.follow = False
        ran(adapter)
        task = await started(adapter, q, two, "watch")
        await asyncio.sleep(0.005)
        await asyncio.gather(q.coordinator.switch(two, None), q.coordinator.switch(one, None), task)
        assert ran(adapter) == [("on", TV), ("off", TV)]

    run(go())


def test_a_shared_device_goes_off_with_the_last_remote_that_needs_it():
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        await q.coordinator.switch(one, "watch")
        await q.coordinator.switch(two, "watch")
        assert ran(adapter) == [("on", TV), ("on", AMP)]
        await q.coordinator.switch(one, None)
        assert ran(adapter) == []
        await switched(q, two, "play")
        assert sorted(ran(adapter)) == [("off", TV), ("on", BOX)]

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
        # The two that did not work are tried once more.
        assert ran(adapter) == [("on", TV), ("on", AMP), ("on", BOX), ("on", TV), ("on", AMP)]
        assert f"{TV} did not come on" in caplog.text and f"{BOX} did not" not in caplog.text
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
        found = Executor(adapter).run_steps(steps, "ctx")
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
        remote.set_activity_devices("play", [{"entity_id": AMP}, {"entity_id": BOX, "ready": 20}])
        await q.coordinator.switch(remote, "watch")
        assert order(adapter) == [f"on {TV}", f"on {AMP}", "watch startup"]
        await switched(q, remote, "play")
        found = order(adapter)
        assert (found[0], found[-1]) == ("watch shutdown", "play startup")
        assert sorted(found[1:-1]) == [f"off {TV}", f"on {BOX}"]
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
        await switched(q, remote, "play")
        assert remote.current_activity.id == "play" and "The shutdown of Watch failed" in caplog.text
        assert sorted(order(adapter)) == [f"off {TV}", f"on {BOX}", "play startup"]

    run(go())


async def seconds(coro):
    began = asyncio.get_running_loop().time()
    await coro
    return asyncio.get_running_loop().time() - began


def test_devices_are_waited_for_together_and_only_if_just_turned_on():
    async def go():
        adapter = off()
        adapter.power[AMP] = True
        q, one, two = await home(adapter, "r1", "r2")
        ready = [{"entity_id": TV, "ready": 300}, {"entity_id": BOX, "ready": 250}, {"entity_id": AMP, "ready": 9000}]
        for remote in (one, two):
            remote.set_activity_devices("watch", ready)
        first = asyncio.create_task(seconds(q.coordinator.switch(one, "watch")))
        await asyncio.sleep(0.1)
        # Another remote waits only for what is left.
        assert 0.05 < await seconds(q.coordinator.switch(two, "watch")) < 0.27
        assert 0.27 < await first < 0.5
        assert ran(adapter) == [("on", TV), ("on", BOX)]

    run(go())


@pytest.mark.parametrize("lost", [1, 2])
def test_a_device_that_did_not_come_on_is_turned_on_once_more(monkeypatch, caplog, lost):
    monkeypatch.setattr(tracker_module, "POWER_SETTLE_TIME", 0.01)

    async def go():
        adapter = off()
        send, left = adapter._power, [lost]

        async def loses(action):  # the first commands have no effect, and nobody is told
            adapter.follow = left[0] <= 0
            if action.get("target", {}).get("entity_id") == TV:
                left[0] -= 1
            await send(action)

        adapter._power = loses
        q, remote = await with_actions(adapter)
        remote.set_activity_devices("watch", [{"entity_id": TV, "ready": 40}])
        assert await seconds(q.coordinator.switch(remote, "watch")) > 0.06  # waited for twice
        assert order(adapter) == [f"on {TV}", f"on {TV}", "watch startup"]
        assert remote.current_activity.id == "watch"

    run(go())
    assert ("did not come on" in caplog.text) is (lost == 2)


def test_turning_off_does_not_hold_up_an_activity_but_does_hold_up_off():
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        await q.coordinator.switch(remote, "watch")
        order(adapter)
        adapter.hang = {TV}
        await q.coordinator.switch(remote, "play")
        assert remote.current_activity.id == "play" and order(adapter)[-1] == "play startup"
        await q.coordinator.cancel(remote)
        adapter.hang = {AMP}
        task = asyncio.create_task(q.coordinator.switch(remote, None))
        await asyncio.sleep(0.02)
        assert not task.done() and remote.is_on and remote.switching
        await q.coordinator.cancel(remote)
        await task

    run(go())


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
        remote.set_actions("a", {"press": GOOD})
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


def test_the_last_switch_wins():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.add_button("C")
        for button, target in (("a", "watch"), ("b", "play"), ("c", None)):
            remote.set_switch(button, target)
        await asyncio.gather(*(q.coordinator.press(remote, b) for b in ("a", "a", "c", "b")))
        assert ran(adapter) == [("on", AMP), ("on", BOX)]  # the first ones had not begun
        assert remote.current_activity.id == "play"
        task = await started(adapter, q, remote, "watch")
        assert sorted(ran(adapter)) == [("off", BOX), ("on", TV)]
        await q.coordinator.press(remote, "c")
        assert sorted(ran(adapter)) == [("off", TV), ("off", AMP)]
        await task  # whoever asked for the switch that was replaced gets no error
        assert remote.current_activity is None and not remote.switching

    run(go())


async def until(condition):
    while not condition():
        await asyncio.sleep(0)


def test_off_stops_the_startup_actions_and_runs_the_shutdown_actions(caplog):
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        await q.configurator.set_activity_actions(remote, "watch", "startup", said("endless"))
        task = asyncio.create_task(q.coordinator.switch(remote, "watch"))
        await until(lambda: "endless" in adapter.done)
        await q.coordinator.switch(remote, None)
        await task
        assert order(adapter) == [f"on {TV}", f"on {AMP}", "endless", "watch shutdown", f"off {TV}", f"off {AMP}"]
        assert remote.current_activity is None and remote.last_activity.id == "watch"

    run(go())
    gc.collect()
    assert caplog.text == ""  # an interrupted switch is not an error


def test_shutdown_actions_finish_and_run_once_however_often_the_switch_is_replaced():
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        await q.coordinator.switch(remote, "watch")
        order(adapter)
        adapter.pause = asyncio.Event()
        await q.configurator.set_activity_actions(remote, "watch", "shutdown", said("pause"))
        tasks = [asyncio.create_task(q.coordinator.switch(remote, "play"))]
        await until(lambda: "pause" in adapter.done)
        for target in (None, "idle", "watch"):
            tasks.append(asyncio.create_task(q.coordinator.switch(remote, target)))
            await asyncio.sleep(0.001)
            assert order(adapter) in (["pause"], [])
        adapter.pause.set()
        await asyncio.gather(*tasks)
        assert order(adapter) == ["watch startup"]  # it starts again, and its devices stayed on
        assert remote.current_activity.id == "watch"

    run(go())


def test_a_device_that_is_starting_is_waited_for_or_turned_off_when_ready():
    async def go(then):
        adapter = off()
        q, remote = await with_actions(adapter)
        for activity in ("watch", "play"):
            remote.set_activity_devices(activity, [{"entity_id": AMP, "ready": 300}])
        task = asyncio.create_task(q.coordinator.switch(remote, "watch"))
        await asyncio.sleep(0.1)
        order(adapter)
        took = await seconds(q.coordinator.switch(remote, then))
        assert 0.05 < took < 0.27  # only what was left of it
        at_once = order(adapter)
        if then is None:
            assert remote.current_activity is None and not remote.switching
        await asyncio.sleep(0.05)
        await task
        return at_once, order(adapter)

    at_once, later = run(go("play"))
    assert at_once == ["play startup"] and later == []
    at_once, later = run(go(None))
    assert at_once == [f"off {AMP}"] and later == []


def test_a_device_needed_again_before_it_was_ready_stays_on():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("watch", [{"entity_id": TV, "ready": 300}])
        for target in ("watch", None, "watch", None, "watch"):
            last = asyncio.create_task(q.coordinator.switch(remote, target))
            await asyncio.sleep(0.005)
        await last
        await asyncio.sleep(0.35)
        assert ran(adapter) == [("on", TV)] and remote.current_activity.id == "watch"

    run(go())


def test_on_shows_at_once_and_off_only_when_it_is_done():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        entity = QlickRemoteEntity(remote, q.coordinator)
        entity._context = None

        async def toggle():  # as a dashboard does
            await (entity.async_turn_off() if entity.is_on else entity.async_turn_on())

        seen = []
        remote.subscribe(lambda: seen.append((entity.is_on, entity.current_activity, remote.switching)))
        task = await started(adapter, q, remote, "watch")
        assert seen == [(True, None, True)]
        await toggle()
        await task
        assert seen[1:] == [(True, None, True), (False, None, False)]
        shown = entity.extra_state_attributes
        assert (shown["last_activity"], shown["switching"]) == ("Watch", False)
        await q.coordinator.switch(remote, "watch")
        ran(adapter)
        del seen[:]
        task = await started(adapter, q, remote, None)
        await toggle()  # Off is already happening
        await task
        assert seen == [(True, "Watch", True), (False, None, False)]
        del seen[:]
        adapter.power[TV] = True
        await entity.async_turn_off()
        assert {on for on, *_ in seen} == {False}  # Off in Off never shows as on

    run(go())


def test_off_is_done_when_a_device_an_earlier_switch_left_is_off_too():
    async def go(interrupt):
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("watch", [{"entity_id": TV, "ready": 300}])
        task = await started(adapter, q, remote, "watch")
        await asyncio.sleep(0.005)
        await q.coordinator.switch(remote, "idle")  # does not wait for the TV
        await task
        assert remote.current_activity.id == "idle" and adapter.power[TV]
        ending = asyncio.create_task(q.coordinator.switch(remote, None))
        await asyncio.sleep(0.005)
        assert remote.is_on and remote.switching
        if interrupt:
            await q.coordinator.switch(remote, "idle")
            assert remote.current_activity.id == "idle" and adapter.power[TV]
            await settled(q, remote)
        await ending
        assert remote.is_on is interrupt and not adapter.power[TV]
        assert ran(adapter) == [("on", TV), ("off", TV)]

    run(go(False))
    run(go(True))


class Equipment:
    """Real devices behind the entities. One that is starting ignores every command."""

    def __init__(self, adapter, start_times, feedback):
        self.on = dict.fromkeys(start_times, False)
        self.start_times, self.feedback, self.adapter = start_times, feedback, adapter
        self.busy_until = dict.fromkeys(start_times, 0.0)
        self.ignored = []
        adapter.is_on = lambda d: {"none": None, "true": self.on[d], "late": self.on[d] and not self.busy(d)}[feedback]
        adapter._power = self.command

    def busy(self, device):
        return asyncio.get_running_loop().time() < self.busy_until[device]

    async def command(self, action):
        verb = action.get("action", "").partition(".turn_")[2]
        if not verb:
            return
        device = action["target"]["entity_id"]
        await asyncio.sleep(0.001)
        if self.busy(device):
            self.ignored.append((verb, device))
        elif verb == "on" and not self.on[device]:
            self.busy_until[device] = asyncio.get_running_loop().time() + self.start_times[device]
            self.on[device] = True
        elif verb == "off":
            self.on[device] = False


@pytest.mark.parametrize("feedback", ["true", "late", "none"])
def test_after_any_switches_exactly_the_last_activitys_devices_are_on(feedback):
    async def go(seed):
        chance = random.Random(seed)
        adapter = FakeAdapter()
        q, remote, other = await home(adapter, "r1", "r2")
        equipment = Equipment(adapter, {TV: 0.02, AMP: 0, BOX: 0.008}, feedback)
        ready = {TV: 25, BOX: 12, AMP: "at_once"}
        for name, devices in (("watch", [TV, AMP]), ("play", [AMP, BOX])):
            remote.set_activity_devices(name, [{"entity_id": d, "ready": ready[d]} for d in devices])
            for phase in ("startup", "shutdown"):
                await q.configurator.set_activity_actions(remote, name, phase, [
                    {"action": "test.say", "data": {"text": f"{phase} {name}"}}, {"delay": {"milliseconds": 4}}])
        await q.coordinator.switch(other, "idle")
        target = None
        for _ in range(4):  # each time, a burst of switches and then rest
            tasks = []
            for _ in range(chance.randint(1, 7)):
                if (chosen := chance.choice(["watch", "play", "idle", None, CURRENT])) != CURRENT:
                    target = chosen
                tasks.append(asyncio.create_task(q.coordinator.switch(remote, chosen)))
                await asyncio.sleep(chance.choice([0, 0, 0.001, 0.004, 0.01, 0.03]))
            await asyncio.gather(*tasks)
            if target is None:
                assert not remote.is_on and not any(equipment.on.values())
            await settled(q, remote)
            assert remote.is_on is (target is not None)
            assert (remote.current_activity and remote.current_activity.id) == target
            assert not remote.switching
            wanted = remote.activity(target).device_ids if target else ()
            assert {d for d, on in equipment.on.items() if on} == set(wanted)
        assert equipment.ignored == []
        # Every startup that began is followed by one shutdown, before anything else starts,
        # except that Help runs the same startup again.
        said = [d for d in adapter.done if d.startswith(("startup", "shutdown"))]
        phases = [d.split() for d, before in zip(said, [None, *said]) if d != before]
        for begun, ended in zip(phases[::2], phases[1::2]):
            assert (begun[0], ended[0]) == ("startup", "shutdown") and begun[1] == ended[1]
        assert len(phases) % 2 == (target in ("watch", "play"))

    async def all_seeds():  # at the same time, because most of it is waiting
        await asyncio.gather(*(go(seed) for seed in range(12)))

    run(all_seeds())


def test_saving_actions_does_not_stop_the_ones_that_are_running():
    async def go(new):
        adapter = off()
        adapter.pause = asyncio.Event()
        q, remote = await with_actions(adapter)
        await q.configurator.set_activity_actions(remote, "watch", "startup", said("pause"))
        old = q.executor.script("r1/watch/@startup")
        task = asyncio.create_task(q.coordinator.switch(remote, "watch"))
        await until(lambda: "pause" in adapter.done)
        await q.configurator.set_activity_actions(remote, "watch", "startup", new)
        assert not old.unloaded and not task.done()
        adapter.pause.set()
        await task
        assert old.unloaded and old.runs

    run(go(said("other")))
    run(go([]))


def test_removing_a_remote_stops_replaced_actions_and_late_turn_offs():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("watch", [{"entity_id": TV, "ready": 200}])
        task = await started(adapter, q, remote, "watch")
        await asyncio.sleep(0.005)
        ending = asyncio.create_task(q.coordinator.switch(remote, None))
        await asyncio.sleep(0.005)
        await q.async_remove_remote("r1")
        await asyncio.gather(task, ending)
        await asyncio.sleep(0.25)
        assert ran(adapter) == [("on", TV)]
        assert all(script.unloaded for script in adapter.scripts)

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

        with monkeypatch.context() as patch:
            patch.setattr(q.executor, "run_steps", breaks)
            with pytest.raises(RuntimeError):
                await q.coordinator.switch(remote, "watch")
        assert remote.current_activity is None and not remote.switching
        await q.coordinator.switch(remote, "watch")
        monkeypatch.setattr(q.executor, "run_step", breaks)
        with pytest.raises(RuntimeError):  # Off fails if turning off does
            await q.coordinator.switch(remote, None)
        assert remote.current_activity.id == "watch" and not remote.switching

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
        await until(lambda: ("on", BOX) in adapter.ran and ("off", TV) in adapter.ran)
        await asyncio.sleep(0.005)
        remote = await q.async_add_remote("r1", "tiny")  # reloads it
        await task
        assert remote.current_activity.id == "watch"
        ran(adapter)
        await q.coordinator.switch(remote, None)
        assert ran(adapter) == [("off", AMP)]  # the TV is off already

    run(go())


@pytest.mark.parametrize(
    ("deleted", "current", "left", "sent"),
    [
        ("idle", "watch", ["watch", "play"], [("on", TV), ("on", AMP)]),  # it is being left
        ("watch", None, ["play", "idle"], [("on", TV), ("off", TV)]),  # it is being started
        ("play", "watch", ["watch", "idle"], [("on", TV), ("on", AMP)]),
    ],
)
def test_deleting_an_activity_during_a_switch(deleted, current, left, sent):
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
        assert ran(adapter) == sent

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


def test_an_entity_that_assumes_its_state_is_believed_once_it_said_off():
    def state(value):
        return SimpleNamespace(state=value, attributes={"assumed_state": True})

    states = {"a.tv": state("on"), "a.other": state("on")}
    power = HaPower(SimpleNamespace(states=states))
    assert power.is_on("a.tv") is None  # it may be one that always says "on"
    states["a.tv"] = state("off")
    assert power.is_on("a.tv") is False
    states["a.tv"] = state("on")
    assert power.is_on("a.tv") is True
    states["a.tv"] = state("unavailable")
    assert power.is_on("a.tv") is None
    assert power.is_on("a.other") is None  # each entity for itself


def test_what_an_entity_can_tell():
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


# -- Help ----------------------------------------------------------------------------------------------


@pytest.fixture
def seen_at_once(monkeypatch):
    """The entities show the truth right after a command."""
    monkeypatch.setattr(tracker_module, "POWER_SETTLE_TIME", 0)


@pytest.mark.parametrize("target", [CURRENT, "play"])
def test_help_or_the_same_activity_puts_the_devices_right_and_runs_only_the_startup_again(seen_at_once, target):
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        remote.set_switch("a", target)
        await switched(q, remote, "watch")
        await switched(q, remote, "play")
        adapter.power.update({TV: True, BOX: False})  # both missed their command
        ran(adapter), adapter.done.clear()
        assert await q.coordinator.press(remote, "a") == {"mapped": True}
        await settled(q, remote)
        assert sorted(ran(adapter)) == [("off", TV), ("on", BOX)]
        assert [d for d in adapter.done if not d.startswith(("on ", "off "))] == ["play startup"]
        assert remote.current_activity.id == "play" and not remote.switching
        # Again, although nothing was on the second time: what was let go of is still known.
        adapter.power[TV] = True
        await switched(q, remote, target)
        assert ran(adapter) == [("off", TV)]

    run(go())


def test_choosing_an_activity_twice_quickly_starts_it_once():
    async def go():
        adapter = off()
        adapter.pause = asyncio.Event()
        q, remote = await with_actions(adapter)
        await q.configurator.set_activity_actions(remote, "watch", "startup", said("pause"))
        for expected in (1, 2):  # when it starts, and when it starts again
            adapter.pause.clear()
            first = asyncio.create_task(q.coordinator.switch(remote, "watch"))
            await until(lambda: adapter.done.count("pause") == expected)
            second = asyncio.create_task(q.coordinator.switch(remote, "watch"))
            await asyncio.sleep(0.005)
            adapter.pause.set()
            await asyncio.gather(first, second)
            assert adapter.done.count("pause") == expected
        assert "watch shutdown" not in adapter.done

    run(go())


def test_help_sends_nothing_to_a_device_that_cannot_tell():
    async def go():
        adapter = FakeAdapter()
        q, remote = await home(adapter, "r1")
        await switched(q, remote, "watch")
        await switched(q, remote, "play")
        ran(adapter)
        await switched(q, remote, CURRENT)
        assert ran(adapter) == []

    run(go())


def test_help_in_off_is_off_again(seen_at_once):
    async def go():
        adapter = off()
        q, remote = await with_actions(adapter)
        await switched(q, remote, "watch")
        await switched(q, remote, None)
        adapter.power[TV] = True
        ran(adapter), adapter.done.clear()
        await switched(q, remote, CURRENT)
        assert ran(adapter) == [("off", TV)] and adapter.done == [f"off {TV}"]
        assert remote.current_activity is None and not remote.is_on

    run(go())


def test_help_before_any_activity_was_used_does_nothing():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await q.coordinator.switch(remote, CURRENT)
        assert ran(adapter) == [] and not remote.switching

    run(go())


def test_help_does_nothing_during_a_switch_and_can_be_interrupted():
    async def go():
        adapter = off()
        adapter.pause = asyncio.Event()
        q, remote = await with_actions(adapter)
        await q.configurator.set_activity_actions(remote, "watch", "startup", said("pause"))
        task = asyncio.create_task(q.coordinator.switch(remote, "watch"))
        await until(lambda: "pause" in adapter.done)
        await q.coordinator.switch(remote, CURRENT)  # returns at once
        assert not task.done() and adapter.done.count("pause") == 1
        adapter.pause.set()
        await task
        adapter.pause.clear()
        helping = asyncio.create_task(q.coordinator.switch(remote, CURRENT))
        await until(lambda: adapter.done.count("pause") == 2)
        assert remote.switching and remote.is_on
        await switched(q, remote, "play")
        await helping
        assert adapter.done.count("watch shutdown") == 1
        assert remote.current_activity.id == "play"

    run(go())


def test_help_remembers_what_an_interrupted_switch_let_go_of(seen_at_once):
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        remote.set_activity_devices("play", [{"entity_id": BOX, "ready": 200}])
        await switched(q, remote, "watch")
        task = await started(adapter, q, remote, "play")  # lets go of the TV and the amp
        await until(lambda: ("off", AMP) in adapter.ran)
        await asyncio.sleep(0.005)
        await switched(q, remote, "idle")
        await task
        adapter.power.update({TV: True, BOX: True})
        ran(adapter)
        await switched(q, remote, CURRENT)
        assert sorted(ran(adapter)) == [("off", BOX), ("off", TV)]
        # Only the last switch counts.
        await switched(q, remote, None)
        await switched(q, remote, "idle")
        adapter.power[TV] = True
        ran(adapter)
        await switched(q, remote, CURRENT)
        assert ran(adapter) == []

    run(go())


def test_help_leaves_what_another_remote_has_claimed_since(seen_at_once):
    async def go():
        adapter = off()
        q, one, two = await home(adapter, "r1", "r2")
        await switched(q, one, "watch")
        await switched(q, one, "idle")
        await switched(q, two, "watch")
        await switched(q, one, CURRENT)
        assert adapter.power[TV]
        await switched(q, two, None)
        adapter.power[TV] = True  # the other remote was the last to let go of it
        ran(adapter)
        await switched(q, one, CURRENT)
        assert ran(adapter) == []

    run(go())


def test_help_is_not_known_through_a_reload_but_starts_the_activity_again():
    async def go():
        adapter = off()
        q, remote = await home(adapter, "r1")
        await switched(q, remote, "watch")
        await switched(q, remote, "play")
        remote = await q.async_add_remote("r1", "tiny")
        adapter.power.update({TV: True, BOX: False})
        q.devices._assumed_until.clear()
        ran(adapter)
        await switched(q, remote, CURRENT)
        assert ran(adapter) == [("on", BOX)]

    run(go())


def test_claiming_twice_counts_once():
    adapter = FakeAdapter()
    tracker = DeviceTracker(adapter)
    for _ in range(2):
        tracker.claim("r1", [TV])
    tracker.record_on(Device(TV), True)
    tracker.claim("r1", [])
    assert tracker.changes("r1").turn_off == (TV,)
