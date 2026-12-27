"""Finding what triggers and scripts refer to that is not there.

What they refer to comes from Home Assistant's own extraction, not from reading the
configuration ourselves. Whether a service exists is not checked: that is too brittle.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from ..problems import MISSING

_LOGGER = logging.getLogger(__name__)

_ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
_NOT_AN_ID = ("all", "none")


def _ids(value: Any) -> list[str]:
    """Plain ids from what Home Assistant's extraction returns: a string or a list of them.

    Templates and the words "all" and "none" are not ids and are left out.
    """
    if value is None:
        return []
    items = [value] if isinstance(value, str) else list(value)
    return [
        i for i in items if isinstance(i, str) and "{" not in i and i not in _NOT_AN_ID
    ]


class HaReferences:
    """Qlick's ReferenceAdapter."""

    def __init__(self, hass: Any) -> None:
        self._hass = hass

    def missing_in_triggers(self, validated: list[Any]) -> list[str]:
        """Categories of what validated triggers refer to but cannot be found.

        Home Assistant's own extraction lists what each trigger refers to (the same
        functions it uses for a script's "wait for trigger"). Home Assistant accepts a
        trigger on something that is gone, and it simply never fires, so nothing else
        reports it. Needs triggers that have been validated, not the saved form.
        """
        from homeassistant.const import TargetKey
        from homeassistant.helpers import trigger as trigger_helper

        refs: dict[str, set[str]] = {kind: set() for kind in MISSING}
        for conf in validated:
            try:
                refs["entity"].update(_ids(trigger_helper.async_extract_entities(conf)))
                refs["device"].update(_ids(trigger_helper.async_extract_devices(conf)))
                for kind, key in (
                    ("area", TargetKey.AREA_ID),
                    ("floor", TargetKey.FLOOR_ID),
                    ("label", TargetKey.LABEL_ID),
                ):
                    refs[kind].update(_ids(trigger_helper.async_extract_targets(conf, key)))
            except Exception:  # noqa: BLE001 - an odd trigger must not break the panel
                _LOGGER.debug("Could not list what a trigger refers to", exc_info=True)
        return self._absent(refs)

    def missing_in_script(self, script: Any) -> list[str]:
        """Categories of what a built script refers to but cannot be found.

        The script lists what it refers to itself, including inside nested steps and
        conditions. Entities in templates are not listed, so they are not checked.
        """
        refs: dict[str, set[str]] = {kind: set() for kind in MISSING}
        for kind, attribute in (
            ("entity", "referenced_entities"),
            ("device", "referenced_devices"),
            ("area", "referenced_areas"),
            ("floor", "referenced_floors"),
            ("label", "referenced_labels"),
        ):
            try:
                refs[kind].update(_ids(getattr(script, attribute)))
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Could not list the %s a script refers to", kind, exc_info=True)
        return self._absent(refs)

    def _absent(self, refs: dict[str, set[str]]) -> list[str]:
        """The categories (in a fixed order) that have at least one id that is not there."""
        found = []
        for kind, ids in refs.items():
            if kind == "entity":
                ids = {i for i in ids if _ENTITY_ID.match(i)}
            if any(not self._exists(kind, i) for i in sorted(ids)):
                found.append(MISSING[kind])
        return found

    def _exists(self, kind: str, item: str) -> bool:
        """Whether a referenced id is there. If it cannot be looked up, say it is."""
        try:
            if kind == "entity":
                return self._hass.states.get(item) is not None
            if kind == "device":
                from homeassistant.helpers import device_registry as dr

                return dr.async_get(self._hass).async_get(item) is not None
            if kind == "area":
                from homeassistant.helpers import area_registry as ar

                return ar.async_get(self._hass).async_get_area(item) is not None
            if kind == "floor":
                from homeassistant.helpers import floor_registry as fr

                return fr.async_get(self._hass).async_get_floor(item) is not None
            from homeassistant.helpers import label_registry as lr

            return lr.async_get(self._hass).async_get_label(item) is not None
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not look up %s %s", kind, item, exc_info=True)
            return True
