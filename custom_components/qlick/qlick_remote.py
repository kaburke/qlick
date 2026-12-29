"""QlickRemote: one remote's buttons, trigger bindings, activities and mappings.

Its buttons are those of its RemoteDefinition and its own, which the user adds, such as
the soft buttons on a touchscreen. Bindings, mappings and presses treat both alike.

The domain model of one remote: its own buttons, activities, mappings and bindings are changed only
through it, and it enforces the rules between them. It does no I/O. It does not
register triggers, run actions or save anything; other objects do that.

It is also the only source of the current activity and of whether a switch is in
progress, and keeps the last activity used. The `remote` entity subscribes to it and
shows them.

Saved form (one per remote):

    {
      "version": 8,
      "buttons": [{"id": "netflix", "label": "Netflix"}, ...],
      "activities": [<see activity.py>, ...],
      "icons": {"off": "mdi:power", "help": "mdi:help-circle"},      or null for no icon
      "bindings": {"vol_up": {"press": [<trigger in the editor's format>, ...]}},
      "mappings": {"vol_up": {"actions": {"press": {"global": [<action>, ...]}}},
                   "tv": {"switch": "watch_tv"}},
      "state": {"current_activity": "watch_tv", "last_activity": "watch_tv"}
    }

"state" is not configuration: it changes when the remote is used. A current_activity
of null is Off.

A button can be used in more than one way, called a gesture: see GESTURES in const.py. What a button does is a Mapping (see `mapping.py`), at most one per button.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .activity import (
    AT_ONCE,
    MAX_READY_DELAY,
    PHASES,
    Activity,
    Device,
    is_entity_id,
    is_icon,
    is_ready_rule,
    parse_activities,
)
from .const import GESTURES, GLOBAL, PRESS, STORAGE_VERSION
from .definition import Button, Group, RemoteDefinition
from .errors import ConfigError
from .mapping import (
    CURRENT,
    ActionLists,
    ActionMapping,
    Mapping,
    Resolved,
    ResolvedSwitch,
    SwitchMapping,
    is_step_list,
    parse_mapping,
)
from .names import clean_name, is_id, new_id

# The panel lists these beside the activities, so no activity may be called the same.
RESERVED_NAMES = ("off", "global", "help")

# The icons that Off and Help have when a remote is added. After that they are the user's: one
# that was removed stays removed.
FIRST_ICONS = {"off": "mdi:power", "help": "mdi:help-circle"}
ICON_KEYS = {None: "off", CURRENT: "help"}  # by the target of a switch button

# The heading for the remote's own buttons.
OWN_GROUP = Group("added", "Added buttons")

TriggerList = list[dict[str, Any]]

_LOGGER = logging.getLogger(__name__)


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    """One part of the saved data, or {} if it is missing or malformed."""
    found = data.get(key)
    return found if isinstance(found, dict) else {}


class QlickRemote:
    """One remote built from a RemoteDefinition."""

    def __init__(
        self,
        remote_id: str,
        definition: RemoteDefinition,
        saved: dict[str, Any] | None = None,
    ) -> None:
        """Start from the saved form, leaving out whatever in it cannot be used."""
        saved = saved if isinstance(saved, dict) else {}
        self._id = remote_id
        self._definition = definition
        self._own_buttons: list[Button] = self._parse_buttons(saved.get("buttons"))
        self._activities: list[Activity] = parse_activities(saved.get("activities"))
        icons = saved.get("icons")
        self._icons: dict[str, str | None] = {
            key: icon if is_icon(icon := icons.get(key)) else None for key in FIRST_ICONS
        } if isinstance(icons, dict) else dict(FIRST_ICONS)
        # By button and then by gesture, without what is empty.
        self._bindings: dict[str, dict[str, TriggerList]] = {}
        for button, by_gesture in _section(saved, "bindings").items():
            for gesture, triggers in by_gesture.items() if isinstance(by_gesture, dict) else ():
                if gesture in GESTURES and triggers and is_step_list(triggers):
                    self._bindings.setdefault(str(button), {})[gesture] = copy.deepcopy(triggers)
        ids = {a.id for a in self._activities}
        self._mappings: dict[str, Mapping] = {
            str(button): mapping
            for button, data in _section(saved, "mappings").items()
            if (mapping := parse_mapping(data, ids)) is not None
        }
        state = _section(saved, "state")
        current = self.activity(state.get("current_activity"))
        last = self.activity(state.get("last_activity"))
        self._current: str | None = current.id if current is not None else None
        self._last: str | None = last.id if last is not None else self._current
        self._switching = False
        self._target: str | None = None  # of the switch in progress
        self._on = self._current is not None
        # The activity whose startup has begun and whose shutdown has not run. It differs
        # from the current activity only during a switch, or after one that did not complete.
        self._entered: str | None = self._current
        self._observers: list[Callable[[], None]] = []

    def _parse_buttons(self, data: Any) -> list[Button]:
        """Read the saved own buttons, leaving out any that cannot be used."""
        found: dict[str, Button] = {}
        for item in data if isinstance(data, list) else []:
            if not isinstance(item, dict):
                continue
            button, label = item.get("id"), clean_name(item.get("label"))
            if is_id(button) and button not in self._definition.button_ids and label:
                found.setdefault(button, Button(button, label, OWN_GROUP.id))
        return list(found.values())

    # -- what it is ---------------------------------------------------------------

    @property
    def id(self) -> str:
        return self._id

    @property
    def definition(self) -> RemoteDefinition:
        return self._definition

    def has_button(self, button: str) -> bool:
        return any(b.id == button for b in self.buttons())

    def buttons(self) -> tuple[Button, ...]:
        """All its buttons: the definition's, then its own."""
        return (*self._definition.buttons, *self._own_buttons)

    def own_buttons(self) -> tuple[Button, ...]:
        """The buttons the user added."""
        return tuple(self._own_buttons)

    def groups(self) -> tuple[Group, ...]:
        """The headings its buttons are listed under."""
        return (*self._definition.groups, OWN_GROUP)

    def activities(self) -> tuple[Activity, ...]:
        """The remote's activities, in order."""
        return tuple(self._activities)

    def activity(self, activity_id: Any) -> Activity | None:
        """The activity with this id, or None."""
        return next((a for a in self._activities if a.id == activity_id), None)

    def icons(self) -> dict[str, str | None]:
        """The icons of Off and Help, by "off" and "help". None is no icon."""
        return dict(self._icons)

    def button_icon(self, button: str) -> str | None:
        """The icon of what a button switches to. None if that has none, or if the button
        doesn't switch. Users don't choose an icon for a button itself."""
        mapping = self._mappings.get(button)
        # A switch button does the same whatever the current activity is.
        resolved = mapping.resolve(self._current) if mapping is not None else None
        if not isinstance(resolved, ResolvedSwitch):
            return None
        if resolved.target in ICON_KEYS:
            return self._icons[ICON_KEYS[resolved.target]]
        activity = self.activity(resolved.target)
        return activity.icon if activity is not None else None

    def bindings(self) -> dict[str, dict[str, TriggerList]]:
        """A copy of the trigger bindings, keyed by button id and then gesture."""
        return copy.deepcopy(self._bindings)

    def mappings(self) -> dict[str, dict[str, Any]]:
        """The saved form of each mapping, keyed by button id."""
        return {button: mapping.to_dict() for button, mapping in self._mappings.items()}

    def action_lists(self) -> dict[str, ActionLists]:
        """A copy of every action list, keyed by button id, then gesture and then scope."""
        found = {button: m.action_lists() for button, m in self._mappings.items()}
        return {button: lists for button, lists in found.items() if lists}

    def to_saved(self) -> dict[str, Any]:
        """The form to save."""
        current, last = self.current_activity, self.last_activity
        return {
            "version": STORAGE_VERSION,
            "buttons": [{"id": b.id, "label": b.label} for b in self._own_buttons],
            "activities": [a.to_dict() for a in self._activities],
            "icons": self.icons(),
            "bindings": self.bindings(),
            "mappings": self.mappings(),
            "state": {
                "current_activity": current.id if current is not None else None,
                "last_activity": last.id if last is not None else None,
            },
        }

    # -- the current activity --------------------------------------------------------

    @property
    def current_activity(self) -> Activity | None:
        """The current activity. None means Off."""
        return self.activity(self._current)

    @property
    def last_activity(self) -> Activity | None:
        """The activity started most recently, even if its start was interrupted."""
        return self.activity(self._last)

    @property
    def default_activity(self) -> Activity | None:
        """What to start when no activity is named: the last used, else the first."""
        return self.last_activity or next(iter(self._activities), None)

    def find_activity(self, name_or_id: str) -> Activity | None:
        """The activity with this id or, if there is none, with this name.

        An automation that uses the id still works after the activity is renamed.
        """
        return self.activity(name_or_id) or next(
            (a for a in self._activities if a.name == name_or_id), None
        )

    def activate(self, activity_id: str | None) -> None:
        """Make an activity current, or none, which is Off.

        The only way the current activity changes. The Coordinator calls it at the
        end of a switch, which it completes.
        """
        if activity_id is not None:
            self._last = self._check_activity(activity_id).id
        self._current = self._entered = activity_id
        self._on = activity_id is not None
        self._switching = False
        self._target = None
        self._publish()

    @property
    def switching(self) -> bool:
        """Whether a switch is in progress. Until it ends, action buttons do nothing."""
        return self._switching

    @property
    def is_on(self) -> bool:
        """On from the moment an activity starts until a switch to Off has finished.

        So a dashboard toggle during a start sends Off, and off means that it is done. Off
        in Off, which turns off what was left on, does not make it on.
        """
        return self._on

    @property
    def switch_target(self) -> Activity | None:
        """What the switch in progress leads to. None means Off, or that there is none."""
        return self.activity(self._target)

    @property
    def activity_to_end(self) -> Activity | None:
        """The activity whose shutdown actions still have to run when a switch leaves it."""
        return self.activity(self._entered)

    def check_target(self, target: str | None) -> None:
        """Raise ConfigError if there is no such activity to switch to. None is Off."""
        if target is not None:
            self._check_activity(target)

    def begin_switch(self, target: str | None) -> Activity | None:
        """Note that a switch has started, or that it replaces the one in progress.

        Returns the activity to switch to (None is Off).
        """
        activity = self._check_activity(target) if target is not None else None
        self._switching = True
        self._target = target
        if activity is not None:
            self._last = activity.id
            self._on = True
        self._publish()
        return activity

    def note_shutdown_ran(self) -> None:
        """During a switch: the shutdown actions of `activity_to_end` have run."""
        self._entered = None

    def note_startup_begins(self) -> None:
        """During a switch: the target's startup actions are about to run."""
        self._entered = self._target

    def abandon_switch(self) -> None:
        """End a switch that did not complete. The current activity stays."""
        if self._switching:
            self._switching = False
            self._target = None
            self._on = self._current is not None
            self._publish()

    def subscribe(self, observer: Callable[[], None]) -> Callable[[], None]:
        """Call `observer` when the current activity, the list of activities, the remote's
        own buttons, an icon, what a button switches to or `switching` changes.

        Returns a function that ends the subscription.
        """
        self._observers.append(observer)
        return lambda: self._observers.remove(observer)

    def _publish(self) -> None:
        """Tell every subscriber. One that fails must not undo or stop the change."""
        for observer in list(self._observers):
            try:
                observer()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("A subscriber of remote %s failed", self._id)

    # -- resolving a press -----------------------------------------------------

    def resolve(self, button: str, gesture: str = PRESS) -> Resolved | None:
        """What using this button does now: run actions, switch, or None."""
        mapping = self._mappings.get(button)
        # During a switch, only switch buttons work, just as in Off.
        current = None if self._switching else self._current
        return mapping.resolve(current, gesture) if mapping is not None else None

    # -- changing the configuration ---------------------------------------------
    #
    # Each change has a check_ method that raises ConfigError and changes nothing,
    # and a set_ method that checks again and then commits. Callers that must do
    # something else first (attach triggers, build a script) call check_, do it,
    # and then call set_, which cannot fail.

    def _check_activity(self, activity_id: Any) -> Activity:
        activity = self.activity(activity_id)
        if activity is None:
            raise ConfigError("That activity does not exist.", str(activity_id))
        return activity

    def _check_activity_name(self, name: Any, renaming: str | None = None) -> str:
        """A usable name. It may not match another activity's name or id, because
        an activity can be asked for by either."""
        cleaned = clean_name(name)
        if not cleaned:
            raise ConfigError("An activity needs a name.")
        if cleaned.casefold() in RESERVED_NAMES:
            raise ConfigError(f"{cleaned} has its own meaning in Qlick. Choose another name.")
        for other in self._activities:
            if other.id != renaming and cleaned.casefold() in (other.name.casefold(), other.id):
                raise ConfigError(f"There is already an activity called {cleaned}.")
        return cleaned

    def check_add_activity(self, name: Any) -> Activity:
        """The activity that adding this name would create."""
        cleaned = self._check_activity_name(name)
        taken = [t for a in self._activities for t in (a.id, a.name)]
        return Activity(new_id(cleaned, taken, "activity"), cleaned)

    def add_activity(self, name: Any) -> Activity:
        activity = self.check_add_activity(name)
        self._activities.append(activity)
        self._publish()
        return activity

    def check_copy_activity(self, activity_id: Any, name: Any) -> Activity:
        """The activity that copying this one under a new name would create."""
        source, new = self._check_activity(activity_id), self.check_add_activity(name)
        return replace(copy.deepcopy(source), id=new.id, name=new.name)

    def copy_activity(self, activity_id: Any, name: Any) -> Activity:
        """Add an activity with the devices and actions of another one, also of its buttons.

        The switches to it are not copied, because a button switches to one activity only.
        """
        activity = self.check_copy_activity(activity_id, name)
        self._activities.append(activity)
        for button, mapping in list(self._mappings.items()):
            if not self.has_button(button):
                continue
            lists = mapping.action_lists().items()
            if actions := {g: by_scope[activity_id] for g, by_scope in lists if activity_id in by_scope}:
                self._replace(button, mapping.with_actions(activity.id, actions))
        self._publish()
        return activity

    def check_rename_activity(self, activity_id: Any, name: Any) -> Activity:
        """The activity as it would be after the rename. Its id stays the same."""
        activity = self._check_activity(activity_id)
        return replace(activity, name=self._check_activity_name(name, renaming=activity.id))

    def rename_activity(self, activity_id: Any, name: Any) -> None:
        self._replace_activity(self.check_rename_activity(activity_id, name))
        self._publish()

    def move_activity(self, activity_id: Any, position: Any) -> None:
        """Put an activity at this place in the list, counted from 0 without it."""
        activity = self._check_activity(activity_id)
        others = [a for a in self._activities if a.id != activity.id]
        if type(position) is not int or not 0 <= position <= len(others):
            raise ConfigError("There is no such place in the list of activities.")
        self._activities = [*others[:position], activity, *others[position:]]
        self._publish()

    def set_icon(self, target: Any, icon: Any) -> None:
        """Set the icon of what a button can switch to: an activity, Off (None), or CURRENT,
        which is Help. An icon of None is no icon."""
        if icon is not None and not is_icon(icon):
            raise ConfigError("An icon needs a name such as mdi:movie.", str(icon))
        if target is None or target == CURRENT:
            self._icons[ICON_KEYS[target]] = icon
        else:
            self._replace_activity(replace(self._check_activity(target), icon=icon))
        self._publish()

    def _replace_activity(self, changed: Activity) -> None:
        self._activities = [changed if a.id == changed.id else a for a in self._activities]

    def check_activity_devices(self, activity_id: Any, devices: Any) -> Activity:
        """The activity as it would be with these devices, each one once.

        One that does not say when it is ready keeps what it has in this activity, or
        else starts with a copy of what it has in another one.
        """
        activity = self._check_activity(activity_id)
        if not is_step_list(devices) or not all(is_entity_id(d.get("entity_id")) for d in devices):
            raise ConfigError("Devices must be a list of entity ids.")
        others = (a for a in self._activities if a.id != activity.id)
        known: dict[str, str | int] = {}
        for device in (d for a in (activity, *others) for d in a.devices):
            known.setdefault(device.entity_id, device.ready)
        found: dict[str, Device] = {}
        for device in devices:
            entity_id = device["entity_id"]
            ready = device.get("ready", known.get(entity_id, AT_ONCE))
            if not is_ready_rule(ready):
                raise ConfigError(f"The delay must be from 1 to {MAX_READY_DELAY} milliseconds.")
            found.setdefault(entity_id, Device(entity_id, ready))
        return replace(activity, devices=tuple(found.values()))

    def set_activity_devices(self, activity_id: Any, devices: Any) -> None:
        """Set the devices an activity needs. It counts from the next switch."""
        self._replace_activity(self.check_activity_devices(activity_id, devices))

    def check_activity_actions(self, activity_id: Any, phase: Any, actions: Any) -> Activity:
        """The activity as it would be with this startup or shutdown."""
        activity = self._check_activity(activity_id)
        if phase not in PHASES:
            raise ConfigError("Actions belong to the startup or the shutdown.", str(phase))
        if not is_step_list(actions):
            raise ConfigError("Actions must be a list of steps.")
        return replace(activity, **{phase: copy.deepcopy(actions)})

    def set_activity_actions(self, activity_id: Any, phase: Any, actions: Any) -> None:
        """Set what runs when an activity starts or ends. An empty list clears it."""
        self._replace_activity(self.check_activity_actions(activity_id, phase, actions))

    def check_delete_activity(self, activity_id: Any) -> Activity:
        """The current activity is refused, and so is the one that a switch leads to: the
        remote has to switch to Off first."""
        activity = self._check_activity(activity_id)
        if activity.id in (self._current, self._target):
            raise ConfigError("That activity is running. Switch to Off first.")
        return activity

    def delete_activity(self, activity_id: Any) -> None:
        """Delete an activity, its action lists and the switches to it."""
        activity = self.check_delete_activity(activity_id)
        self._activities = [a for a in self._activities if a.id != activity.id]
        for button, mapping in list(self._mappings.items()):
            self._replace(button, mapping.without_activity(activity.id))
        self._publish()

    def _check_label(self, label: Any, renaming: str | None = None) -> str:
        """A usable label: no two buttons of a remote have the same one."""
        cleaned = clean_name(label)
        if not cleaned:
            raise ConfigError("A button needs a name.")
        for other in self.buttons():
            if other.id != renaming and other.label.casefold() == cleaned.casefold():
                raise ConfigError(f"This remote already has a button called {other.label}.")
        return cleaned

    def _check_own_button(self, button: Any) -> Button:
        for own in self._own_buttons:
            if own.id == button:
                return own
        self._check_button(button)
        raise ConfigError("That button is part of the remote model, so it cannot be changed.")

    def add_button(self, label: Any) -> Button:
        """Add a button of the remote's own. Its id is made from the label and is fixed."""
        cleaned = self._check_label(label)
        taken = [b.id for b in self.buttons()]
        button = Button(new_id(cleaned, taken, "button"), cleaned, OWN_GROUP.id)
        self._own_buttons.append(button)
        self._publish()
        return button

    def rename_button(self, button: Any, label: Any) -> None:
        own = self._check_own_button(button)
        renamed = Button(own.id, self._check_label(label, renaming=own.id), own.group)
        self._own_buttons = [renamed if b.id == own.id else b for b in self._own_buttons]
        self._publish()

    def move_button(self, button: Any, position: Any) -> None:
        """Put one of the remote's own buttons at this place among them, counted from 0
        without it."""
        own = self._check_own_button(button)
        others = [b for b in self._own_buttons if b.id != own.id]
        if type(position) is not int or not 0 <= position <= len(others):
            raise ConfigError("There is no such place in the list of buttons.")
        self._own_buttons = [*others[:position], own, *others[position:]]
        self._publish()

    def delete_button(self, button: Any) -> None:
        """Delete one of the remote's own buttons, its triggers and its mapping."""
        own = self._check_own_button(button)
        self._own_buttons = [b for b in self._own_buttons if b.id != own.id]
        self._bindings.pop(own.id, None)
        self._mappings.pop(own.id, None)
        self._publish()

    def _check_button(self, button: Any) -> str:
        if not isinstance(button, str) or not self.has_button(button):
            raise ConfigError("That button is not on this remote.", str(button))
        return button

    @staticmethod
    def _check_gesture(gesture: Any) -> None:
        if gesture not in GESTURES:
            raise ConfigError("A button can't be used like that.", str(gesture))

    def check_binding(self, button: Any, triggers: dict[str, Any]) -> dict[str, TriggerList]:
        """`triggers` has a list for each gesture that changes."""
        button = self._check_button(button)
        for gesture, wanted in triggers.items():
            self._check_gesture(gesture)
            if not is_step_list(wanted):
                raise ConfigError(
                    "Triggers must be a list of triggers.", f"bindings.{button}.{gesture}"
                )
        return copy.deepcopy(triggers)

    def set_binding(self, button: Any, triggers: dict[str, Any]) -> None:
        """Store the triggers of a button for the given gestures. An empty list removes them."""
        changed = {**self._bindings.get(button, {}), **self.check_binding(button, triggers)}
        if kept := {gesture: found for gesture, found in changed.items() if found}:
            self._bindings[button] = kept
        else:
            self._bindings.pop(button, None)

    def _check_scope(self, scope: Any) -> None:
        if scope != GLOBAL:
            self._check_activity(scope)

    def _replace(self, button: str, mapping: Mapping | None) -> None:
        if mapping is None:
            self._mappings.pop(button, None)
        else:
            self._mappings[button] = mapping

    def check_switch(self, button: Any, target: Any) -> None:
        self._check_button(button)
        if target not in (None, CURRENT):
            self._check_activity(target)

    def set_switch(self, button: Any, target: Any) -> None:
        """Make a button switch to an activity, to Off (None), or to CURRENT, which is Help.

        Its actions go.
        """
        self.check_switch(button, target)
        self._replace(button, SwitchMapping(target))
        self._publish()

    def clear_switch(self, button: Any) -> None:
        """Stop a button from switching. Does nothing if it is not a switch button."""
        mapping = self._mappings.get(self._check_button(button))
        if mapping is not None:
            self._replace(button, mapping.without_switch())
            self._publish()

    def _with_actions(self, button: Any, actions: dict[str, Any], scope: str) -> Mapping | None:
        button = self._check_button(button)
        self._check_scope(scope)
        for gesture, wanted in actions.items():
            self._check_gesture(gesture)
            if not is_step_list(wanted):
                raise ConfigError(
                    "Actions must be a list of steps.", f"mappings.{scope}.{button}.{gesture}"
                )
        mapping = self._mappings.get(button, ActionMapping({}))
        return mapping.with_actions(scope, actions)

    def check_actions(self, button: Any, actions: dict[str, Any], scope: str = GLOBAL) -> None:
        """`actions` has a list for each gesture that changes. A switch button is refused too:
        it runs no actions."""
        self._with_actions(button, actions, scope)

    def set_actions(self, button: Any, actions: dict[str, Any], scope: str = GLOBAL) -> None:
        """Set what a button runs for the given gestures in one scope. An empty list clears one."""
        self._replace(button, self._with_actions(button, actions, scope))
