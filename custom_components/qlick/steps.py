"""The steps of a switch: turning a device on or off, and an activity's actions.

Pure functions. They make steps in Home Assistant's own action format, for the Executor
to run.
"""

from __future__ import annotations

from .activity import STARTUP, Activity
from .const import POWER_TIME_LIMIT
from .executor import Step, phase_owner_for


def power_step(entity_id: str, on: bool) -> Step:
    """Turn one device on or off, with the standard action of its domain."""
    verb = "on" if on else "off"
    action = {
        "action": f"{entity_id.partition('.')[0]}.turn_{verb}",
        "target": {"entity_id": entity_id},
    }
    return Step(f"Turning {verb} {entity_id}", [action], POWER_TIME_LIMIT)


def actions_step(remote_id: str, activity: Activity, phase: str) -> Step | None:
    """What the user set for an activity's startup or shutdown. None if nothing."""
    actions = activity.action_lists().get(phase)
    if actions is None:
        return None
    owner = phase_owner_for(remote_id, activity.id, phase)
    name = f"The {phase} of {activity.name}"
    return Step(name, actions, owner=owner, interruptible=phase == STARTUP)
