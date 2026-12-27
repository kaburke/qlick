"""DeviceTracker: which devices have to change when a remote switches.

One DeviceTracker serves every QlickRemote, because they can share devices. It counts
references: a remote claims the devices of the activity it switches to, and a device that
the last remote lets go of is turned off, whoever turned it on.

It decides and remembers, but never acts: the Coordinator has the changes carried out
and reports back what happened. It does not correct changes made outside Qlick.

A device's power is read from its entity. An entity that only assumes its state, or is
not available, cannot tell, and then the last thing Qlick did counts (dead reckoning). It
also counts while a device starts and for a short time after, because many entities
report their new state late.

Nothing here is saved. After a restart, `restore` takes the devices of a remote's
current activity to be on, unless their entities say otherwise. When only the remote was
reloaded, what is known about them still counts.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import NamedTuple, Protocol

from .activity import WHEN_ON, Device
from .const import POWER_SETTLE_TIME


class PowerAdapter(Protocol):
    def is_on(self, device: str) -> bool | None:
        """Whether a device is on. None if its entity cannot tell."""


class DeviceChanges(NamedTuple):
    """What a switch has to do. `turn_off_when_ready` are devices that are still starting."""

    turn_off: tuple[str, ...]
    turn_on: tuple[str, ...]
    turn_off_when_ready: tuple[str, ...]


@dataclass(frozen=True, eq=False)
class Starting:
    """One start of a device. It is over at `until`, or sooner if the device says it is on."""

    device: Device
    until: float
    command_worked: bool

    @property
    def seconds_left(self) -> float:
        return max(0.0, self.until - time.monotonic())


class DeviceTracker:
    def __init__(self, power: PowerAdapter) -> None:
        self._power = power
        self._claims: dict[str, tuple[str, ...]] = {}
        # Per remote, what it let go of and has not tried to turn off yet. A switch that
        # is interrupted leaves some here, for the next one.
        self._left: dict[str, tuple[str, ...]] = {}
        self._off_when_ready: set[str] = set()
        self._starting: dict[str, Starting] = {}
        self._reckoned: dict[str, bool] = {}
        self._settled_at: dict[str, float] = {}

    def claim(
        self, remote_id: str, devices: Iterable[str], also_leaving: Iterable[str] = ()
    ) -> DeviceChanges:
        """Make these the devices a remote needs, and let go of its others.

        `also_leaving` are devices to let go of although the remote has no claim on them.
        """
        before = dict.fromkeys(
            (*self._left.get(remote_id, ()), *self._claims.get(remote_id, ()), *also_leaving)
        )
        wanted = tuple(devices)
        self._claims[remote_id] = wanted
        unneeded = [d for d in before if not self._is_claimed(d) and self._is_on(d)]
        later = tuple(d for d in unneeded if self.starting(d) is not None)
        turn_off = tuple(d for d in unneeded if d not in later)
        self._off_when_ready.update(later)
        self._off_when_ready.difference_update(turn_off)
        self._left[remote_id] = turn_off
        # A device that is on is not sent "on" again: equipment with a single power
        # command would switch off.
        turn_on = tuple(d for d in wanted if not self._is_on(d))
        return DeviceChanges(turn_off, turn_on, later)

    def record_on(self, device: Device, worked: bool, start_time: float) -> None:
        """Note that Qlick just sent "on", and how many seconds the device may take to start."""
        now = time.monotonic()
        if worked:
            self._reckon(device.entity_id, True)
        self._starting.pop(device.entity_id, None)
        if start_time > 0:
            until = now + start_time
            self._starting[device.entity_id] = Starting(device, until, worked)
            if worked:
                late = 0 if device.ready == WHEN_ON else POWER_SETTLE_TIME
                settled = max(until + late, now + POWER_SETTLE_TIME)
                self._settled_at[device.entity_id] = settled

    def record_ready(self, starting: Starting, worked: bool) -> None:
        """Note that waiting for a device has ended, and whether it became ready."""
        entity_id = starting.device.entity_id
        if self._starting.get(entity_id) is not starting:
            return  # it was turned off or on again in the meantime
        del self._starting[entity_id]
        # A delay alone does not prove that a device is on, so then the command must have
        # worked too. Its entity gets its time to catch up from now.
        when_on = starting.device.ready == WHEN_ON
        if worked and (when_on or starting.command_worked):
            self._reckon(entity_id, True)
        elif when_on:
            self._settled_at.pop(entity_id, None)  # it never came on, so believe its entity

    def record_off(self, device: str, worked: bool) -> None:
        """Note that Qlick just sent "off". One that failed is not tried again by itself."""
        for remote_id, left in self._left.items():
            self._left[remote_id] = tuple(d for d in left if d != device)
        if worked:
            self._starting.pop(device, None)
            self._reckon(device, False)

    def _reckon(self, device: str, on: bool) -> None:
        self._reckoned[device] = on
        self._settled_at[device] = time.monotonic() + POWER_SETTLE_TIME

    def starting(self, device: str) -> Starting | None:
        """The start that a device is still busy with, or None."""
        starting = self._starting.get(device)
        if starting is not None and starting.seconds_left <= 0:
            del self._starting[device]
            return None
        return starting

    def take_off_when_ready(self, device: str) -> bool:
        """Whether a device that has become ready still has to be turned off. True only once."""
        if device not in self._off_when_ready:
            return False
        self._off_when_ready.discard(device)
        return not self._is_claimed(device) and self._is_on(device)

    def restore(self, remote_id: str, devices: Iterable[str]) -> None:
        """Pick up where a remote left off, at startup."""
        self._claims[remote_id] = tuple(devices)
        for device in self._claims[remote_id]:
            self._reckoned.setdefault(device, True)

    def release(self, remote_id: str) -> None:
        """Forget a remote that is no longer running. Its devices stay as they are."""
        self._claims.pop(remote_id, None)
        self._left.pop(remote_id, None)

    def _is_claimed(self, device: str) -> bool:
        return any(device in devices for devices in self._claims.values())

    def _is_on(self, device: str) -> bool:
        observed = self._power.is_on(device)
        if observed is None or time.monotonic() < self._settled_at.get(device, 0.0):
            return self._reckoned.get(device, False)
        return observed
