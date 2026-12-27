"""The steps of a switch: turning a device on or off, waiting for it, an activity's actions.

Pure functions. They make steps in Home Assistant's own action format, for the Executor
to run.
"""

from __future__ import annotations

import math

from .activity import AT_ONCE, STARTUP, WHEN_ON, Activity, Device
from .const import NOT_ON_STATES, POWER_TIME_LIMIT, READY_TIME_LIMIT
from .executor import Step, phase_owner_for
from .tracker import Starting


def power_step(entity_id: str, on: bool) -> Step:
    """Turn one device on or off, with the standard action of its domain."""
    verb = "on" if on else "off"
    action = {
        "action": f"{entity_id.partition('.')[0]}.turn_{verb}",
        "target": {"entity_id": entity_id},
    }
    return Step(f"Turning {verb} {entity_id}", [action], POWER_TIME_LIMIT)


def start_time(device: Device) -> float:
    """How many seconds a device that is turned on may take until it is ready."""
    if device.ready == AT_ONCE:
        return 0
    return READY_TIME_LIMIT if device.ready == WHEN_ON else device.ready / 1000


def ready_step(starting: Starting) -> Step:
    """Wait for what is left of a device's start."""
    device = starting.device
    name = f"Waiting for {device.entity_id}"
    if device.ready == WHEN_ON:
        states = list(NOT_ON_STATES)
        template = f"{{{{ states('{device.entity_id}') not in {states} }}}}"
        return Step(name, [{"wait_template": template}], starting.seconds_left, interruptible=True)
    delay = {"milliseconds": math.ceil(starting.seconds_left * 1000)}
    return Step(name, [{"delay": delay}], interruptible=True)


def actions_step(remote_id: str, activity: Activity, phase: str) -> Step | None:
    """What the user set for an activity's startup or shutdown. None if nothing."""
    actions = activity.action_lists().get(phase)
    if actions is None:
        return None
    owner = phase_owner_for(remote_id, activity.id, phase)
    name = f"The {phase} of {activity.name}"
    return Step(name, actions, owner=owner, interruptible=phase == STARTUP)
