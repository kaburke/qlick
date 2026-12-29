"""DeviceTracker: which devices have to change when a remote switches.

One DeviceTracker serves every QlickRemote, because they can share devices. It counts
references: a remote claims the devices of the activity it switches to, and a device that
the last remote lets go of is turned off, whoever turned it on.

It decides and remembers, but never acts: the Coordinator has the changes carried out
and reports back what happened. It does not correct changes made outside Qlick.

Nothing else determines whether a device is on, or whether it is ready. The two are
separate:

- On: for a short time after a command, the command is assumed to have worked, because
  many entities report their new state late. After that, the entity counts. If the entity
  cannot tell, because it is not available or never shows anything but "on", the last
  command still counts.
- Ready: a device is still starting until its delay has passed since it was turned on.
  Until then nothing is asked of it, because many devices ignore commands while they start.

Nothing here is saved. After a restart, `restore` takes the devices of a remote's
current activity to be on, unless their entities say otherwise. When only the remote was
reloaded, what is known about them still counts.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import NamedTuple, Protocol

from .activity import Device
from .const import POWER_SETTLE_TIME


class PowerAdapter(Protocol):
    def is_on(self, device: str) -> bool | None:
        """Whether a device is on. None if its entity cannot tell."""


class DeviceChanges(NamedTuple):
    """What has to change now. `not_yet` has to be turned off too, but is still starting."""

    turn_on: tuple[str, ...]
    turn_off: tuple[str, ...]
    not_yet: tuple[str, ...]


class DeviceTracker:
    def __init__(self, power: PowerAdapter) -> None:
        self._power = power
        self._claims: dict[str, tuple[str, ...]] = {}
        # Per remote, what it let go of and still has to turn off. A switch that is
        # interrupted leaves some here, for the next one. Never holds a claimed device.
        self._left: dict[str, tuple[str, ...]] = {}
        # Per remote, everything it let go of in its last switch to somewhere else, also what
        # is off now, for starting the current activity again. Never holds a claimed device either: a remote that claims one
        # is the next to let go of it.
        self._let_go: dict[str, tuple[str, ...]] = {}
        self._commanded: dict[str, bool] = {}
        self._assumed_until: dict[str, float] = {}
        self._ready_at: dict[str, float] = {}

    def claim(
        self,
        remote_id: str,
        devices: Iterable[str],
        also_leaving: Iterable[str] = (),
        continues: bool = False,
    ) -> None:
        """Make these the devices a remote needs, and let go of its others.

        `also_leaving` are devices to let go of although the remote has no claim on them.
        `continues` says that the last claim was for a switch that did not complete, so what
        the remote let go of then still counts as let go of last.
        """
        left = (*self._left.get(remote_id, ()), *self._claims.get(remote_id, ()), *also_leaving)
        self._left[remote_id] = tuple(dict.fromkeys(left))
        before = self._let_go.get(remote_id, ()) if continues else ()
        self._let_go[remote_id] = tuple(dict.fromkeys((*before, *left)))
        self._claims[remote_id] = tuple(devices)
        self._drop_claimed()

    def claim_again(self, remote_id: str, devices: Iterable[str]) -> None:
        """Claim what a remote's current activity needs once more, to start it again.

        What the remote let go of last has to be off, so it is looked at again.
        """
        self._left[remote_id] = self._let_go.get(remote_id, ())
        self.claim(remote_id, devices)

    def changes(self, remote_id: str) -> DeviceChanges:
        """What has to change now for a remote. The answer can be another one later."""
        # A device that is on is not sent "on" again: equipment with a single power
        # command would switch off.
        turn_on = tuple(
            d for d in self._claims.get(remote_id, ()) if not self.ready_in(d) and not self._is_on(d)
        )
        left = self._left.get(remote_id, ())
        not_yet = tuple(d for d in left if self.ready_in(d))
        turn_off = tuple(d for d in left if d not in not_yet and self._is_on(d))
        # One that is off is done with, also if somebody turns it on later.
        self._left[remote_id] = tuple(d for d in left if d in not_yet or d in turn_off)
        return DeviceChanges(turn_on, turn_off, not_yet)

    def ready_in(self, device: str) -> float:
        """How many seconds a device is still busy starting. 0 if it is not."""
        return max(0.0, self._ready_at.get(device, 0.0) - time.monotonic())

    def record_on(self, device: Device, worked: bool) -> None:
        """Note that Qlick just sent "on".

        If that failed, the device may still have received it, so it gets its time to start.
        """
        self._ready_at[device.entity_id] = time.monotonic() + device.start_time
        if worked:
            self._assume(device.entity_id, True)

    def begin_off(self, device: str) -> None:
        """Note that Qlick is about to send "off", so that no other remote sends it too.

        One that fails is not tried again by itself.
        """
        for remote_id, left in self._left.items():
            self._left[remote_id] = tuple(d for d in left if d != device)

    def record_off(self, device: str, worked: bool) -> None:
        """Note that Qlick just sent "off"."""
        if worked:
            self._ready_at.pop(device, None)
            self._assume(device, False)

    def restore(self, remote_id: str, devices: Iterable[str]) -> None:
        """Pick up where a remote left off, at startup."""
        self._claims[remote_id] = tuple(devices)
        self._drop_claimed()
        for device in self._claims[remote_id]:
            self._commanded.setdefault(device, True)

    def release(self, remote_id: str) -> None:
        """Forget a remote that is no longer running. Its devices stay as they are."""
        self._claims.pop(remote_id, None)
        self._left.pop(remote_id, None)
        self._let_go.pop(remote_id, None)

    def _drop_claimed(self) -> None:
        """What any remote needs is no longer something to turn off."""
        claimed = {device for devices in self._claims.values() for device in devices}
        for lists in (self._left, self._let_go):
            for remote_id, devices in lists.items():
                lists[remote_id] = tuple(d for d in devices if d not in claimed)

    def _assume(self, device: str, on: bool) -> None:
        self._commanded[device] = on
        self._assumed_until[device] = time.monotonic() + POWER_SETTLE_TIME

    def _is_on(self, device: str) -> bool:
        observed = self._power.is_on(device)
        if observed is None or time.monotonic() < self._assumed_until.get(device, 0.0):
            return self._commanded.get(device, False)
        return observed
