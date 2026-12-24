# Qlick: Architecture

This document is the guide to how Qlick is structured: the objects, what each is responsible for, the flows between them, and the reasons. It describes the intended structure and does not track what has been built. The [backlog](backlog.md) does that.

If something we want to build doesn’t fit this document, we stop and find out why. Either this document needs to change, or we are building the wrong thing.

## Principles

- **One way in for each kind of request.** Every press and every activity switch goes through the Coordinator. Every change to a remote’s configuration goes through the Configurator. Adding, renaming and deleting a remote belong to Home Assistant’s config entries.
- **One way out.** Only the Executor runs actions.
- **State has one owner.** Each piece of state belongs to one object, and only that object changes it.
- **Home Assistant’s own formats and helpers.** Actions and triggers are stored in Home Assistant’s formats, and Home Assistant validates and runs them. Where Home Assistant has a standard way to do something, Qlick does it that way, so that it behaves as users expect.
- **Home Assistant’s internals stay at the edge.** The core is plain Python and imports nothing from Home Assistant. Calls to its internal helpers live in one package, `ha/`.
- **No third-party add-ons.** HAIR may be a source of triggers, but Qlick never depends on it.

## Model

```mermaid
flowchart TD
    HA1["Home Assistant<br/>fires a trigger"] -->|trigger| L["Listener<br/>registers the triggers,<br/>filters what is not a press"]
    U["Home Assistant<br/>dashboards, automations"] -->|"remote.* actions"| N["Entry points<br/>remote entity, runtime card"]
    L -->|press| C["Coordinator<br/>press: resolve, then run<br/>switch: plan, then run<br/>holds no state"]
    N -->|"press, switch"| C
    C -->|"resolve, activate"| R["QlickRemote<br/>bindings, mappings,<br/>activities"]
    C -->|device plan| D["DeviceTracker<br/>believed device power"]
    C -->|steps| E["Executor<br/>builds and runs scripts"]
    E -->|actions| HA2["Home Assistant<br/>runs the action steps"]
    W["Setup panel backend<br/>websocket commands"] -->|"switch to Off"| C
    W -->|change| G["Configurator<br/>check, make live,<br/>commit, save"]
    G -->|"check, commit"| R
    G -->|register triggers| L
    G -->|build script| E
    G -->|save| P["Persistence<br/>saves and loads config"]
    classDef ha fill:#eee,stroke:#999
    class HA1,HA2,U ha
```

*Grey: Home Assistant. Not drawn: the integration instance, which builds and wires all of these, and the `ha/` package, through which they reach Home Assistant’s internal helpers.*

## Objects and data structures

A data structure holds values and has no behavior of its own. An object encapsulates a data structure together with the methods that mutate it. Qlick keeps the two apart.

| Name | Kind | Holds | Responsible for, and not responsible for |
| --- | --- | --- | --- |
| RemoteDefinition | data structure | Buttons (id, label, group), groups, the image and the hotspot positions | Static, read from a definition file in `remotes/`. One definition serves any number of remotes. |
| QlickRemote | object | Its trigger bindings, activities, mappings (by scope, then button), current activity and last used activity | Qlick’s model of one remote. Owns the invariants. `resolve(button)` returns an action list, a switch or nothing. `activate(activity)` is the only way the current activity changes. Tells its subscribers when the current activity or the list of activities changes, which is how the entity stays up to date. Each configuration change has a `check_` method that changes nothing and a `set_` method that commits. Does no I/O. |
| Activity | data structure, held by a QlickRemote | A fixed id, a name, devices (optional power override, order, delay), startup actions, shutdown actions | Describes what the activity needs. Knows nothing about the remote’s buttons. |
| Mapping | data structure, held by a QlickRemote | Either an action list or a switch, to an activity or to Off | Never a mix of the two. A sequence contains actions only. |
| Listener | object | One detach handle and the validated triggers per (remote, button) | Registers each binding with Home Assistant’s trigger helper. Each callback closes over (remote, button) and calls `coordinator.press`. Ignores state changes that are not presses. Home Assistant does the matching. |
| Coordinator | object, no state | Nothing | The single entry point: `press(remote, button, …)` and `switch(remote, target)`. Sequences the other objects. |
| Executor | object | One built Home Assistant `Script` per owner, `"{remote}/{scope}/{button}"` | Validates an action list, builds its script, keeps it until the list changes, and runs it. Runs a switch’s steps in order. The only place actions touch the outside world. Never calls the Coordinator. |
| Configurator | object | The problems found when saved settings were made live | Applies one configuration change in order: check, make live, commit, save. A refused change leaves everything untouched. Also makes a remote’s saved settings live when it starts. |
| DeviceTracker | object | Believed power state per device, shared across remotes | `changes_for(desired)` returns the device changes needed. Fed by observation where a device entity exists, by dead reckoning otherwise. Observes only; never corrects drift. |
| Persistence | object | The saved configuration of every remote, in memory | Saves and loads the configuration in one Store file, `.storage/qlick`, with a section per remote keyed by config entry id. |
| QlickRemoteEntity | object, a Home Assistant entity | A reference to its QlickRemote | Home Assistant’s view of one remote. Inherits from `RemoteEntity` and `RestoreEntity`. Shows the current activity, turns `turn_on`, `turn_off` and `send_command` into Coordinator calls, and restores the current activity after a restart. Thin: it does no I/O and owns no Qlick state. |
| Setup panel backend | module, `websocket_api.py` | Nothing | The setup panel’s commands. Admin only. Reads through the integration instance, and changes through the Configurator. Before it deletes the current activity, it switches to Off through the Coordinator. |
| Integration instance (`Qlick`) | object | The other objects, and the running QlickRemotes | The composition root. Builds and wires the objects and owns their lifecycle. Also builds the state the setup panel shows, including problems. |
| Problem | data structure | The button, whether it is the trigger or the action, a category and a message | Describes something that isn’t working as set up, for the setup panel. |
| Remote view | frontend object | The image | Lives in the JavaScript frontend, in the runtime card and the setup panel. Maps image regions to button ids, so it depends on the RemoteDefinition’s button list. |

A **remote** in Home Assistant is therefore three things: a config entry (its model and name), a device, and a `remote` entity on that device. Behind them is one QlickRemote.

Mappings and bindings live on the QlickRemote, not on the Activity, because an Activity must not depend on a remote’s buttons. Activities are per remote. Devices can be shared between remotes.

## The boundary with Home Assistant

Home Assistant’s helpers for scripts, triggers, registries, storage and panels are internal code, not a published interface, and can change in any release. Only the `ha/` package calls them, with one module per job:

| Module | Job | Used by |
| --- | --- | --- |
| `scripts.py` | Validates action lists and builds scripts | Executor |
| `triggers.py` | Validates and attaches triggers | Listener |
| `references.py` | Finds what triggers and scripts refer to that is missing | Integration instance |
| `hair.py` | Reads HAIR’s remotes from the registries | Integration instance |
| `storage.py` | Makes the Store | Persistence |
| `devices.py` | Shows a remote as a device | Integration setup |
| `frontend.py` | Registers the panel, its files and the sidebar icon | Integration setup |

Each object that needs one declares the narrow interface it uses, and receives an implementation when it is built. The modules hold no decisions: when to build, cache or discard something belongs to the object that asks.

The files Home Assistant loads by name (`__init__.py`, `config_flow.py`, and `remote.py` for the `remote` entity) and `websocket_api.py` use Home Assistant’s published interfaces directly.

## Flows

**Button press.**

1. Home Assistant fires a trigger bound to a (remote, button), which calls the Listener’s callback.
2. The Listener drops state changes that are not presses: an entity appearing or being removed, coming back from `unavailable`, or going to `unavailable` or `unknown`. Otherwise a restart or reload could run an action, because a state trigger on an `event` entity also fires when its state is restored. Triggers other than state triggers are not filtered.
3. The callback calls `coordinator.press`. The `remote` entity and the runtime card call it too, so every press behaves the same.
4. The Coordinator asks `remote.resolve(button)`, which looks at the current activity’s mapping, then the global one. In Off, it returns only a global switch, never an action list.
5. Nothing resolves: it stops.
6. An action list resolves: it goes to `executor.run`, with `qlick_remote`, `qlick_button` and `qlick_source` added to the variables. Scripts run queued, so repeated presses of one button run in the order tapped. If the script can’t be built or fails, the failure is logged and no other mapping is tried.
7. A switch resolves: it becomes `coordinator.switch(remote, target)`.

**Activity switch.**

1. The Coordinator asks the QlickRemote for its current activity. If it equals the target, nothing happens.
2. It asks the DeviceTracker for the device changes needed to reach the target’s devices.
3. It builds one ordered list: the old activity’s shutdown actions, the power steps, then the new activity’s startup actions (order as in Feature List 6.1).
4. The remote shows a “switching” status while the Executor runs the list.
5. A failed step does not stop the list or roll anything back. The failure is reported.
6. The Coordinator records the result in the DeviceTracker, then calls `remote.activate(target)`. The current activity changes last.

Off is the state in which no activity is running. A switch to Off, `coordinator.switch(remote, None)`, ends the current activity: the old activity’s shutdown actions run and its devices are turned off by the same rules, with nothing to start. Switches on one remote run one at a time. A switch is not an action: anything that should happen during one goes in the activity’s startup and shutdown lists, so the Executor never calls back into the Coordinator.

**Configuration change.**

1. The setup panel sends a command, and the backend calls the Configurator.
2. The Configurator checks the change against the QlickRemote. Nothing changes yet.
3. It makes the change live: the Listener registers the new triggers before releasing the old ones, or the Executor builds the new script. If Home Assistant refuses, it stops here and the old ones stay in place.
4. It commits the change to the QlickRemote and saves it through Persistence.
5. The panel gets back the remote’s new state, including its problems.

Deleting the current activity takes one step more. The backend first calls `coordinator.switch(remote, None)` and waits for it to finish, so the shutdown actions run while the activity still exists. Then it calls the Configurator to delete it. The Configurator and the Coordinator don’t know about each other.

**Finding problems.** Problems come from two places, and the integration instance merges them each time the panel asks for a remote’s state.

- *When a remote starts*, the Configurator tries to make every saved trigger and action live. Each one that fails is skipped, so it doesn’t stop the others, and is recorded as `bad` (Home Assistant refuses it) or `not_on_remote` (the button isn’t in the definition file).
- *Each time the panel asks*, every live trigger and script is asked what it refers to, and each of those is looked up. This finds things deleted after saving, reported as `missing_entity`, `missing_device`, `missing_area`, `missing_floor` or `missing_label`. A switch to an activity that was deleted is found here too, from the QlickRemote itself, and reported as `missing_activity`.

What a trigger or script refers to comes from Home Assistant’s own extraction. Templates and services are not checked, and a lookup that fails counts as found. A missing reference is a warning and never blocks a save.

## Decisions

| Decision | Reason |
| --- | --- |
| The QlickRemote owns its current activity, and `activate` is the only mutator. | The current activity is the remote’s state. The Coordinator owns the switching process, not the state. |
| Off is the state in which no activity is running. In Off, only a global switch mapping works; action lists don’t run, including global ones. | Off means it does nothing, but a physical button must still be able to start an activity. |
| Off is not an activity. | It has no mappings, devices or actions, can’t be renamed or deleted, and is never what `turn_on` starts. It would need an exception almost everywhere. |
| Ending an activity is a switch to Off, not just clearing the current activity. A button can switch to Off as it can to an activity. | Shutdown actions run and devices power off as in any other switch, and the current activity has only one way to change. |
| Mappings and bindings live on the QlickRemote. | An Activity must not depend on a remote’s buttons. |
| A mapping is an action list or a switch, never a mix. | The Coordinator has two operations, `press` and `switch`, and the Executor never calls back into it, so there is no re-entrancy or deadlock. |
| An activity has a fixed id and an editable name. | Mappings survive a rename. |
| Deleting an activity deletes its own mappings, and if it is current, the remote switches to Off first. A switch mapping that points to it stays and is reported as a problem. | Nothing is left running for an activity that is gone, and a broken button is shown rather than silently cleared. |
| The Listener is separate from the QlickRemote. | Separation of concerns. The QlickRemote does no I/O. |
| The Coordinator holds no state and is the single entry point. | The Listener, the card and the `remote` entity all reach the same two operations. |
| The DeviceTracker is shared across remotes and only observes. | Devices can be shared. A device turns off only when no remote’s current activity needs it. Drift is not corrected. |
| A switch commits the activity last, shows “switching”, does not roll back, runs one at a time per remote, and re-selecting the current activity does nothing. | A failure is reported and the sequence continues. Presses during a switch are not specially handled. |
| Each QlickRemote has a Home Assistant `remote` entity, a thin adapter over the Coordinator. | Activities go through `turn_on` and button presses through `send_command`, so scripts, automations and the runtime card all use the same calls. The setup panel keeps its own backend. |
| The entity shows activity names, and `turn_on` accepts a name or an id. | It matches Home Assistant’s Harmony integration. An automation that uses the id survives a rename. |
| `turn_on` with no activity starts the last one used, or the first in the list if there is none. With no activities at all, it does nothing. | A dashboard toggle sends no activity. Home Assistant’s Harmony integration does the same, apart from its configurable default. |
| The current activity and the last used one are restored through Home Assistant’s `RestoreEntity`, saved as ids beside the entity’s state. The entity gives it to the QlickRemote, which still owns it. | It is Home Assistant’s standard way to restore state, and an id survives a rename. States are written every 15 minutes and on a clean stop, so after a crash the restored activity can be up to 15 minutes old. |
| One Home Assistant config entry per remote, holding its model and name. The rest of its configuration is in the Store file. The integration instance is built once, in `async_setup`, and each entry registers its QlickRemote with it. | Setup, unload and removal hooks are per entry, so each remote can be reloaded, removed or disabled on its own. Removing an entry must also delete its section of the Store file, because Home Assistant does not. |
| Stored data has a version number, and a change to its shape comes with a migration. | Updates must bring existing installs forward. |
| Remotes are added from Home Assistant’s device settings. Everything inside a remote is configured in a custom panel with its own sidebar entry. | Adding fits Home Assistant’s own pattern. The panel is one place to configure every remote, and is not tied to a single one. |
| Check first, commit last. | A change Home Assistant refuses leaves the running remote and the saved data as they were. |
| Missing references are found with Home Assistant’s own extraction, and only warned about. | Parsing the action format ourselves would break as it changes. Home Assistant accepts these configurations, so Qlick doesn’t block them. |
| Whether a service exists is not checked. | Too brittle. |
| The HAIR import is a one-time fill that saves ordinary bindings. | Qlick reads HAIR’s entities from Home Assistant’s registries and never calls HAIR’s code, so HAIR stays optional. |
| The version is written only in `manifest.json`. | Qlick asks Home Assistant for it and puts it in the panel and icon script addresses, so a browser fetches them again after an update. |
| The sidebar icon has its own small script, loaded on every page. | Home Assistant draws the sidebar before it loads any panel. If the script can’t be added, the panel uses `mdi:remote`. |
| Objects for stateful, long-lived things; pure functions for stateless transformations; Home Assistant callbacks stay closures. | Matches how Home Assistant integrations are written. |

## Rejected alternatives

- **Activity holds the mappings.** It would need to know the remote’s buttons.
- **The Coordinator owns the current activity.** It is the remote’s state.
- **A switch as an action inside a sequence.** The Executor would have to call back into the Coordinator.
- **Rolling back after a failed step.** A partial failure is reported and the sequence continues.
- **One runtime class holding config, scripts and listeners.** It assumes a single remote and carries too many responsibilities.
- **One adapter class for all Home Assistant calls.** It collects unrelated jobs and hides which object needs what.
- **The Executor and Listener calling Home Assistant’s helpers directly.** It would spread its internals through the core.
- **A `select` entity for the current activity.** The `remote` entity already shows and changes it.
- **Entities for the equipment being controlled.** Those are existing Home Assistant devices. Qlick reads their state and calls their services.
- **Configuration stored in entities.** Entities are runtime objects with a registry lifecycle, not persistence.
