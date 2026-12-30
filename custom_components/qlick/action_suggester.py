"""ActionSuggester: suggests what the buttons of an activity could do.

An application service. For each group of buttons it proposes the Home Assistant devices that
fit, with the action that fits each button best and everything else the device can do. It
applies the chosen ones through the Configurator, as ordinary action mappings. Whether to
replace what a button already does is for the user to choose. The matching rules are in `suggestions.py`. It holds no state.
"""

from __future__ import annotations

from typing import Any, Protocol

from .activity import Activity
from .configurator import Configurator
from .const import PRESS
from .errors import ConfigError
from .qlick_remote import QlickRemote
from .suggestions import Offer, choices, suggest


class OfferAdapter(Protocol):
    def offers(self) -> list[Offer]:
        """What every Home Assistant device can do that has something for a button."""


class ActionSuggester:
    def __init__(self, offers: OfferAdapter, configurator: Configurator) -> None:
        self._offers = offers
        self._configurator = configurator

    @staticmethod
    def _activity(remote: QlickRemote, activity_id: Any) -> Activity:
        activity = remote.activity(activity_id)
        if activity is None:
            raise ConfigError("That activity does not exist.", str(activity_id))
        return activity

    def propose(self, remote: QlickRemote, activity_id: str) -> dict[str, Any]:
        """What the panel shows. `groups` has each group with a button that can run actions,
        and the devices that fit at least one of these buttons, with the id of the choice
        that fits each one. The activity's own devices go first. `devices` has all the
        choices of those devices."""
        wanted = set(self._activity(remote, activity_id).device_ids)
        offers = sorted(
            self._offers.offers(),
            key=lambda o: (o.entities.isdisjoint(wanted), o.name.casefold(), o.integration, o.id),
        )
        switches = {button for button, m in remote.mappings().items() if "switch" in m}
        groups, devices = [], {}
        for group in remote.groups():
            buttons = [b for b in remote.buttons() if b.group == group.id and b.id not in switches]
            if not buttons:
                continue
            fitting = []
            for offer in offers:
                if matches := suggest(buttons, offer, wanted):
                    fitting.append({"id": offer.id, "matches": matches})
                    devices[offer.id] = {
                        "name": offer.name,
                        "integration": offer.integration,
                        "choices": [
                            {"id": c.id, "label": c.label, "under": c.under} for c in choices(offer)
                        ],
                    }
            groups.append({"id": group.id, "label": group.label, "devices": fitting})
        return {"groups": groups, "devices": devices}

    async def apply(
        self, remote: QlickRemote, activity_id: str, picks: dict[str, str | None]
    ) -> dict[str, str]:
        """Give each picked button what was chosen for it, in this activity only.

        `picks` is {button: id of a choice, or None to remove its action}. Returns {button: error}. Each button is applied
        on its own, so one that is refused does not stop the others.
        """
        self._activity(remote, activity_id)
        known = {c.id: c for offer in self._offers.offers() for c in choices(offer)}
        failed: dict[str, str] = {}
        for button, chosen in picks.items():
            try:
                if chosen is not None and chosen not in known:
                    raise ConfigError("Home Assistant no longer offers this.")
                actions = [] if chosen is None else [known[chosen].action]
                await self._configurator.set_actions(remote, button, {PRESS: actions}, activity_id)
            except ConfigError as err:
                failed[button] = err.message
        return failed
