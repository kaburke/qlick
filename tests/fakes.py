"""Stand-ins for what the `ha` package and the Store provide."""

import asyncio
import json

from qlick.errors import ConfigError
from qlick.integration import Qlick


def run(coro):
    return asyncio.run(coro)


def on(remote):
    """The same remote, switched on. Gives it an activity if it has none."""
    if remote.current_activity is None:
        activity = remote.default_activity or remote.add_activity("On")
        remote.activate(activity.id)
    return remote


class FakeScript:
    def __init__(self, name, actions):
        self.name = name
        self.actions = actions
        self.runs = []
        self.unloaded = False

    async def async_run(self, variables, context=None):
        self.runs.append((variables, context))
        if "boom" in json.dumps(self.actions):
            raise RuntimeError("the action failed")


class Registration:
    """One attached set of triggers."""

    def __init__(self, triggers, action, name, log):
        self.triggers = triggers
        self.action = action
        self.name = name
        self.detached = False
        self._log = log

    def detach(self):
        self._log.append(("detach", self.name))
        if "detach-fails" in self.name:
            raise RuntimeError("detach failed")
        self.detached = True

    async def fire(self, variables=None, context=None):
        await self.action(variables if variables is not None else {"trigger": {}}, context)


class FakeAdapter:
    """Plays every adapter Qlick is given. Anything containing "bad" is refused."""

    def __init__(self):
        self.log = []
        self.scripts = []
        self.registrations = []
        self.hair = []
        self.power = {}  # what the entities say; one that is not here cannot tell
        self.follow = True  # whether the entities in `power` change when turned on or off
        self.ran = []  # ("on" or "off", device), in order
        self.hang = set()  # devices whose commands never finish
        self.fail = set()  # devices whose commands fail
        self.waits_forever = set()  # devices that never report that they are on
        self.on_wait = lambda: None
        self.real_time = False  # whether a delay takes as long as it says
        self.pause = None  # an Event that the text "pause" waits for
        self.done = []  # everything that ran, as text

    def is_on(self, device):
        return self.power.get(device)

    def hair_remotes(self):
        return self.hair

    def missing_in_triggers(self, validated):
        return []

    def missing_in_script(self, script):
        return []

    async def validate_actions(self, actions):
        self.log.append(("validate_actions",))
        if "bad" in json.dumps(actions):
            raise ConfigError("not a valid action")
        return list(actions)

    def build_script(self, validated, name):
        script = FakeScript(name, validated)
        self.scripts.append(script)
        self.log.append(("build_script", name))
        return script

    async def run_script(self, script, run_variables, context):
        for action in script.actions:
            await self._power(action)
            await self._wait(action)
            if text := action.get("data", {}).get("text"):
                if text != "boom":
                    self.done.append(text)
                if text == "endless":
                    await asyncio.Event().wait()
                if text == "pause":
                    await self.pause.wait()
        await script.async_run(run_variables, context)

    async def _power(self, action):
        verb = action.get("action", "").partition(".turn_")[2]
        device = action.get("target", {}).get("entity_id")
        if device is None:
            return
        self.ran.append((verb, device))
        self.done.append(f"{verb} {device}")
        await asyncio.sleep(0)
        if device in self.hang:
            await asyncio.Event().wait()
        if device in self.fail:
            raise RuntimeError("the command failed")
        if self.follow and device in self.power:
            self.power[device] = verb == "on"

    async def _wait(self, action):
        if "delay" in action:
            delay = action["delay"]["milliseconds"]
            # Without real time, what the test itself took is rounded away.
            self.done.append(f"delay {delay if self.real_time else round(delay, -2)}")
            if self.real_time:
                await asyncio.sleep(delay / 1000)
        elif "wait_template" in action:
            device = action["wait_template"].split("'")[1]
            if device in self.waits_forever:
                await asyncio.Event().wait()
            self.done.append(f"wait {device}")
        else:
            return
        self.on_wait()

    async def unload_script(self, script):
        script.unloaded = True
        self.log.append(("unload_script", script.name))

    async def validate_triggers(self, triggers):
        if "bad" in json.dumps(triggers):
            raise ConfigError("not a valid trigger")
        return list(triggers)

    async def attach_triggers(self, validated, action, name):
        self.log.append(("attach", name))
        registration = Registration(validated, action, name, self.log)
        self.registrations.append(registration)
        return registration.detach

    def live(self):
        return [r for r in self.registrations if not r.detached]


def qlick_from(adapter, persistence, definitions):
    """A Qlick whose adapters are all the same fake."""
    return Qlick(
        actions=adapter,
        triggers=adapter,
        references=adapter,
        hair=adapter,
        power=adapter,
        media=adapter,
        persistence=persistence,
        definitions=definitions,
    )


class FakeStore:
    def __init__(self, stored=None):
        self.stored = stored
        self.delayed = []
        self.saved = []

    async def async_load(self):
        return self.stored

    def async_delay_save(self, data_func, delay=0):
        self.delayed.append((data_func(), delay))

    async def async_save(self, data):
        self.saved.append(data)
