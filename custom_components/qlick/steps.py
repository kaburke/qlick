"""The steps of a switch: turning a device on or off, waiting for it, an activity's actions.

Pure functions. They make steps in Home Assistant's own action format, for the Executor
to run.
"""

from __future__ import annotations

from .activity import AT_ONCE, WHEN_ON, Activity, Device
from .const import NOT_ON_STATES, POWER_TIME_LIMIT, READY_TIME_LIMIT
from .executor import Step, phase_owner_for


def power_step(entity_id: str, on: bool) -> Step:
    """Turn one device on or off, with the standard action of its domain."""
    verb = "on" if on else "off"
    action = {
        "action": f"{entity_id.partition('.')[0]}.turn_{verb}",
        "target": {"entity_id": entity_id},
    }
    return Step(f"Turning {verb} {entity_id}", [action], time_limit=POWER_TIME_LIMIT)


def ready_step(device: Device) -> Step | None:
    """Wait until a device that was just turned on is ready. None if it is at once."""
    if device.ready == AT_ONCE:
        return None
    name = f"Waiting for {device.entity_id}"
    if device.ready == WHEN_ON:
        states = list(NOT_ON_STATES)
        template = f"{{{{ states('{device.entity_id}') not in {states} }}}}"
        return Step(name, [{"wait_template": template}], time_limit=READY_TIME_LIMIT)
    return Step(name, [{"delay": {"milliseconds": device.ready}}])


def actions_step(remote_id: str, activity: Activity, phase: str) -> Step | None:
    """What the user set for an activity's startup or shutdown. None if nothing."""
    actions = activity.action_lists().get(phase)
    if actions is None:
        return None
    owner = phase_owner_for(remote_id, activity.id, phase)
    return Step(f"The {phase} of {activity.name}", actions, owner=owner)
