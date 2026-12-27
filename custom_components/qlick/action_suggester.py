"""ActionSuggester: suggests what the buttons of an activity could do.

An application service. For each group of buttons it proposes, for every Home Assistant
device that has something to offer, an action for each button that does nothing in the
activity yet. It applies the chosen ones through the Configurator, as ordinary action
mappings. The matching rules are in `suggestions.py`. It holds no state.
"""

from __future__ import annotations

from typing import Any, Protocol

from .activity import Activity
from .configurator import Configurator
from .errors import ConfigError
from .qlick_remote import QlickRemote
from .suggestions import Offer, suggest


class OfferAdapter(Protocol):
    def offers(self) -> list[Offer]:
        """What every Home Assistant device with a media player or a button can do."""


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

    def propose(self, remote: QlickRemote, activity_id: str) -> list[dict[str, Any]]:
        """The groups with a button that does nothing in the activity, and for each one the
        devices that fit, with what they would do. The activity's own devices go first."""
        wanted = set(self._activity(remote, activity_id).device_ids)
        offers = sorted(
            self._offers.offers(),
            key=lambda o: (o.entities.isdisjoint(wanted), o.name.casefold(), o.id),
        )
        unused = remote.unused_buttons(activity_id)
        found = []
        for group in remote.groups():
            buttons = [b for b in unused if b.group == group.id]
            if not buttons:
                continue
            devices = []
            for offer in offers:
                if fits := suggest(buttons, offer, wanted):
                    texts = {button: s.text for button, s in fits.items()}
                    devices.append({"id": offer.id, "name": offer.name, "suggestions": texts})
            found.append({"id": group.id, "label": group.label, "devices": devices})
        return found

    async def apply(
        self, remote: QlickRemote, activity_id: str, picks: dict[str, str]
    ) -> dict[str, str]:
        """Give each picked button what its device would do, in this activity only.

        `picks` is {button: device id}. Returns {button: error}. Each button is applied on
        its own, so one that is refused does not stop the others.
        """
        wanted = self._activity(remote, activity_id).device_ids
        offers = {offer.id: offer for offer in self._offers.offers()}
        failed: dict[str, str] = {}
        for button, device in picks.items():
            try:
                unused = [b for b in remote.unused_buttons(activity_id) if b.id == button]
                if not unused:
                    raise ConfigError("That button already does something in this activity.")
                offer = offers.get(device)
                suggestion = suggest(unused, offer, wanted).get(button) if offer else None
                if suggestion is None:
                    raise ConfigError("That device no longer has anything for this button.")
                await self._configurator.set_actions(
                    remote, button, [suggestion.action], activity_id
                )
            except ConfigError as err:
                failed[button] = err.message
        return failed
