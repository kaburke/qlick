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
    """Plays all four adapters Qlick is given. Anything containing "bad" is refused."""

    def __init__(self):
        self.log = []
        self.scripts = []
        self.registrations = []
        self.hair = []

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
        await script.async_run(run_variables, context)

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
    """A Qlick whose four adapters are all the same fake."""
    return Qlick(
        actions=adapter,
        triggers=adapter,
        references=adapter,
        hair=adapter,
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
