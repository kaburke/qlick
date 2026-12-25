"""DeviceTracker: which devices have to change when a remote switches.

One DeviceTracker serves every QlickRemote, because they can share devices. It counts
references: a remote claims the devices of its current activity, and a device is turned
off only when the last remote lets go of it, and only if Qlick turned it on. A device
that was already on is left alone.

It decides and remembers, but never acts: the Coordinator has the changes carried out
and reports back which ones worked. It does not correct changes made outside Qlick.

A device's power is read from its entity. An entity that only assumes its state, or is
not available, cannot tell, and then the last thing Qlick did counts (dead reckoning).

Nothing here is saved. After a restart, `restore` takes the devices of a remote's
current activity to be on and turned on by Qlick, so that the next switch can turn
them off.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple, Protocol


class PowerAdapter(Protocol):
    def is_on(self, device: str) -> bool | None:
        """Whether a device is on. None if its entity cannot tell."""


class DeviceChanges(NamedTuple):
    """What a switch has to do, in order."""

    turn_off: tuple[str, ...]
    turn_on: tuple[str, ...]


class DeviceTracker:
    def __init__(self, power: PowerAdapter) -> None:
        self._power = power
        self._claims: dict[str, tuple[str, ...]] = {}
        self._turned_on: set[str] = set()  # by Qlick, and not turned off since
        self._reckoned: dict[str, bool] = {}

    def claim(self, remote_id: str, devices: Iterable[str]) -> DeviceChanges:
        """Make these the devices a remote needs, and let go of its others."""
        before = self._claims.get(remote_id, ())
        wanted = tuple(devices)
        self._claims[remote_id] = wanted
        turn_off = []
        for device in before:
            if self._is_claimed(device) or device not in self._turned_on:
                continue
            if self._is_on(device):
                turn_off.append(device)
            else:  # someone else turned it off, so it is no longer Qlick's to turn off
                self._turned_on.discard(device)
        turn_on = [device for device in wanted if not self._is_on(device)]
        return DeviceChanges(tuple(turn_off), tuple(turn_on))

    def record(self, device: str, on: bool) -> None:
        """Note that Qlick turned a device on or off."""
        self._reckoned[device] = on
        if on:
            self._turned_on.add(device)
        else:
            self._turned_on.discard(device)

    def restore(self, remote_id: str, devices: Iterable[str]) -> None:
        """Pick up where a remote left off, at startup."""
        self._claims[remote_id] = tuple(devices)
        for device in self._claims[remote_id]:
            self.record(device, True)

    def release(self, remote_id: str) -> None:
        """Forget a remote that is no longer running. Its devices stay as they are."""
        self._claims.pop(remote_id, None)

    def _is_claimed(self, device: str) -> bool:
        return any(device in devices for devices in self._claims.values())

    def _is_on(self, device: str) -> bool:
        observed = self._power.is_on(device)
        return self._reckoned.get(device, False) if observed is None else observed
