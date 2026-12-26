# Qlick: Architecture

This document is the guide to how Qlick is structured: the objects, what each is responsible for, the flows between them, and the reasons. It describes the intended structure and does not track what has been built. The [backlog](backlog.md) does that.

If something we want to build doesn’t fit this document, we stop and find out why. Either this document needs to change, or we are building the wrong thing.

## Principles

- **A single entry point per kind of request.** Every press and every activity switch goes through the Coordinator. Every change to a QlickRemote’s configuration goes through the Configurator. Adding, renaming and deleting a remote belong to Home Assistant’s config entries.
- **Side effects are isolated.** Domain logic decides and has no side effects. Every side effect goes through a port and is carried out by an adapter at the boundary.
- **Single source of truth.** Each piece of state is encapsulated in one object, which is its only mutator.
- **Home Assistant’s own formats and helpers.** Actions and triggers are stored in Home Assistant’s formats, and Home Assistant validates and runs them. Where Home Assistant has a standard way to do something, Qlick does it that way, so that it behaves as users expect.
- **Ports and adapters.** The core declares the interfaces it needs (ports), and the adapters in `ha/` implement them over Home Assistant’s internal helpers. The core works with Home Assistant’s data formats.
- **No third-party add-ons.** HAIR may be a source of triggers, but Qlick never depends on it.

## Model

```mermaid
flowchart TD
    HA1["Home Assistant<br/>fires a trigger"] -->|trigger| L["Listener<br/>registers the triggers,<br/>filters what is not a press"]
    U["Home Assistant<br/>dashboards, automations"] -->|"remote.* actions"| N["Entry points<br/>QlickRemoteEntity,<br/>runtime card"]
    L -->|press| C["Coordinator<br/>press: resolve, then run<br/>switch: plan, then run<br/>holds no domain state"]
    N -->|"press, switch"| C
    C -->|"resolve, activate"| R["QlickRemote<br/>buttons, bindings, mappings,<br/>activities,<br/>current activity,<br/>switch in progress"]
    C -->|"claims, device plan,<br/>results"| D["DeviceTracker<br/>device claims,<br/>believed device power"]
    D -->|reads power state| HA3["Home Assistant<br/>entities"]
    U -->|"“Select input” action"| I["InputSelector<br/>skips an input<br/>that is already set"]
    HA2 -->|"“Select input” action"| I
    I -->|"reads input,<br/>selects input"| HA3
    C -->|steps| E["Executor<br/>builds and runs scripts"]
    E -->|actions| HA2["Home Assistant<br/>runs the action steps"]
    W["Setup panel backend<br/>websocket commands"] -->|"switch to Off"| C
    W -->|change| G["Configurator<br/>check, make live,<br/>commit, save"]
    G -->|"check, commit"| R
    G -->|register triggers| L
    G -->|build script| E
    G -->|save| P["Persistence<br/>saves and loads configuration<br/>and current activity"]
    C -->|save| P
    R -.->|publishes changes| N
    classDef ha fill:#eee,stroke:#999
    class HA1,HA2,HA3,U ha
```

*Grey: Home Assistant. Dotted: publish/subscribe (Observer). The QlickRemoteEntity subscribes to its QlickRemote. Not drawn: the integration instance, which is the composition root; the HairImporter and the QlickRemoteHealthCheck, which the setup panel backend uses; and the adapters in `ha/`.*

## Objects and data structures

A data structure holds values and has no behavior of its own. An object encapsulates a data structure together with the methods that mutate it. Qlick keeps the two apart.

| Name | Kind | Holds | Responsible for, and not responsible for |
| --- | --- | --- | --- |
| RemoteDefinition | data structure | Buttons (id, label, group), groups, the image and the hotspot positions | Immutable, loaded from a definition file in `remotes/`. Shared by every QlickRemote of that model. |
| Button | data structure, part of a RemoteDefinition or of a QlickRemote | A fixed id, a label, a group | The same type wherever it is defined. |
| QlickRemote | object | Its own buttons, trigger bindings (by button), activities, mappings (one per button), current activity, last used activity, and the target of a switch in progress | The domain model of one remote, and an aggregate root: its own buttons, activities, mappings and bindings are changed only through it, and it enforces the invariants across them. Single source of truth for the current activity and for whether a switch is in progress. `resolve(button)` returns an action list, a switch or nothing. `activate(activity)` is the only mutator of the current activity. As the subject of an Observer pattern, it publishes changes of the current activity, of the switch in progress and of the list of activities, and is decoupled from its subscribers. Each configuration change is split into a `check_` method, which validates without side effects, and a `set_` method, which commits. Does no I/O. |
| Activity | data structure, part of the QlickRemote aggregate | A fixed id, a name, devices (each a Home Assistant entity, by entity id, with a rule for when it is ready), in the order they are turned on, startup actions, shutdown actions | Declares the desired state. Has no dependency on buttons. |
| Mapping | object, part of the QlickRemote aggregate | What one button does. An interface with two implementations. A **SwitchMapping** holds its target: an activity, or Off. An **ActionMapping** holds action lists by scope: one per activity, and a global one | Polymorphic: callers depend on the interface, not on the concrete type. Referential integrity (whether a button or an activity exists) is the QlickRemote’s job. No reference to a mapping leaves the aggregate. Does no I/O. |
| Listener | object | One detach handle and the validated triggers per (remote, button) | Translates Home Assistant’s trigger events into presses. Registers each binding through the trigger adapter, with a callback that closes over (remote, button) and calls `coordinator.press`. Filters out state changes that are not presses. Home Assistant does the matching. |
| Coordinator | object | No domain state, only a lock per QlickRemote | An application service, and the single entry point for run-time requests: `press(remote, button, …)` and `switch(remote, target)`, where `remote` is a QlickRemote. Orchestrates the other objects and holds no domain rules. Serializes the switches of each QlickRemote. The last step of a switch saves the current activity through Persistence. |
| Executor | object | One built Home Assistant `Script` per action list, kept under the list’s owner. There are two kinds of owner: a button in one scope, and an activity’s startup or shutdown | Validates an action list, builds its script, caches it until the list changes, and runs it. Runs a switch’s steps in order, with a time limit on each power step, and reports which ones failed. The only object that runs action lists. Has no dependency on the Coordinator. |
| Configurator | object | The problems found when saved settings were made live | An application service, and the single entry point for configuration changes. Applies each change atomically in memory: check, make live, commit, then save. A refused change has no effect. Also makes a QlickRemote’s saved triggers and actions live at startup. |
| HairImporter | object, stateless | Nothing | An application service. Proposes which HAIR trigger belongs to each button, and applies the chosen ones through the Configurator. |
| QlickRemoteHealthCheck | object, stateless | Nothing | A query service. Reports what in a QlickRemote’s saved configuration isn’t working, as Problems. Read-only: it changes nothing and never refuses a change. |
| InputSelector | object, stateless | Nothing | An application service behind the “Select input” action. Compares the wanted input with the one the media player reports. If they match, it does nothing. Otherwise, or if the input is not known or only assumed, it selects the input through its own adapter. To the Executor, “Select input” is an action like any other. |
| DeviceTracker | object | Per device, shared across QlickRemotes: which QlickRemotes claim it, whether Qlick turned it on, and its believed power state | Reference counting for devices. A switch claims the target’s devices and releases the old activity’s, and the DeviceTracker returns the changes needed: turn on what is claimed and not on, and turn off what Qlick turned on and nothing claims any more. Claims are a set of QlickRemotes, not a number, so claiming twice has no effect. The power state is observed from the entity, or dead reckoned if the entity only assumes its state or is unavailable, and for 30 seconds after Qlick turned the device on or off, because entities can report late. Never acts on a device itself, and never corrects drift. |
| Persistence | object | What is saved for every QlickRemote, in memory | The data store. Saves and loads one Store file, `.storage/qlick`, with a section per QlickRemote keyed by config entry id. The current and last used activity are kept separate from the configuration. The unit of persistence is the aggregate: a save always replaces the whole section. |
| QlickRemoteEntity | object, a Home Assistant entity | A reference to its QlickRemote | The adapter between Home Assistant’s `RemoteEntity` interface and one QlickRemote. Outbound, it subscribes to the QlickRemote and projects its current activity as entity state. Inbound, it delegates `turn_on`, `turn_off` and `send_command` to the Coordinator. Stateless: it neither caches nor restores the current activity. Does no I/O. |
| Setup panel backend | module, `websocket_api.py` | Nothing | The setup panel’s API. Admin only. Queries the QlickRemote and the QlickRemoteHealthCheck, and sends changes through the Configurator and imports through the HairImporter. Before it deletes the current activity, it switches to Off through the Coordinator. |
| Integration instance (`Qlick`) | object | The other objects, and the running QlickRemotes | The composition root. Builds the objects, injects their dependencies and owns their lifecycle. |
| Problem | data structure | What it concerns (a button’s trigger or action, or an activity’s startup or shutdown actions), a category and a message | Describes something that isn’t working as set up, for the setup panel. |
| Remote view | frontend object | The image | Lives in the JavaScript frontend, in the runtime card and the setup panel. Maps image regions to button ids, so it depends on the RemoteDefinition’s button list. A QlickRemote’s own buttons have no position on the image and are shown beside it. |

What the user calls a remote, such as “Living room”, is three things in Home Assistant: a config entry (its model and name), a device, and a QlickRemoteEntity on that device. Behind them is one QlickRemote. The dependency is one-way, from the QlickRemoteEntity to the QlickRemote. Where it matters which of these is meant, this document uses the exact name, and “physical remote” for the one in your hand.

Mappings and bindings live on the QlickRemote, not on the Activity, because an Activity must not depend on buttons. Activities are scoped to one QlickRemote. Devices are shared between QlickRemotes.

## The boundary with Home Assistant

Home Assistant’s helpers for scripts, triggers, registries, storage and panels are internal code, not a published interface, and can change in any release. The adapters in `ha/` isolate Qlick from them, with one module per job:

| Module | Job | Used by |
| --- | --- | --- |
| `scripts.py` | Validates action lists, and builds and runs scripts | Executor |
| `triggers.py` | Validates and attaches triggers | Listener |
| `references.py` | Finds what triggers and scripts refer to that is missing | QlickRemoteHealthCheck |
| `hair.py` | Reads HAIR’s remotes from the registries | HairImporter |
| `power.py` | Reads whether a device is on, off or not known | DeviceTracker |
| `media.py` | Reads the input a media player reports, and selects another | InputSelector |
| `storage.py` | Makes the Store | Persistence |
| `devices.py` | Shows a remote as a device | Integration setup |
| `frontend.py` | Registers the panel, its files and the sidebar icon | Integration setup |

Each consumer declares the narrow interface it needs (interface segregation), and the implementation is injected through its constructor (dependency inversion). Adapters contain no policy: when to build, cache or discard something is the consumer’s decision.

The files Home Assistant loads by name (`__init__.py`, `config_flow.py`, and `remote.py` for the `remote` entity), `websocket_api.py`, and `services.py`, which registers Qlick’s own actions, use Home Assistant’s published interfaces directly.

## Flows

**Button press.**

1. Home Assistant fires a trigger bound to a (remote, button), which calls the Listener’s callback.
2. The Listener drops state changes that are not presses: an entity appearing or being removed, coming back from `unavailable`, or going to `unavailable` or `unknown`. Otherwise a restart or reload could run an action, because a state trigger on an `event` entity also fires when its state is restored. Triggers other than state triggers are not filtered.
3. The callback calls `coordinator.press`. The QlickRemoteEntity and the runtime card call it too, so every press behaves the same.
4. The Coordinator calls `QlickRemote.resolve(button)`, which delegates to the button’s mapping. A SwitchMapping always returns its switch, whatever the current activity. An ActionMapping returns the current activity’s action list, else the global one, and nothing in Off or during a switch, so such a press is discarded.
5. Nothing resolves, or the button has no mapping: it stops.
6. An action list resolves: it goes to `executor.run`, with `qlick_remote`, `qlick_button` and `qlick_source` added to the variables. Scripts run queued, so repeated presses of one button run in the order tapped. If the script can’t be built or fails, the failure is logged and no other action list is tried.
7. A switch resolves: it becomes `coordinator.switch(remote, target)`.

**Activity switch.**

1. The Coordinator waits for any earlier switch on the same QlickRemote to finish. Then, if the target is already the current activity, nothing happens.
2. It tells the QlickRemote that a switch to the target is in progress, which the QlickRemote publishes, and the QlickRemoteEntity shows a “switching” status.
3. It claims the target’s devices and releases the old activity’s in the DeviceTracker, which returns the device changes needed.
4. It builds one ordered list: the old activity’s shutdown actions, the power steps, a step that waits for the devices just turned on, each according to its ready rule, then the new activity’s startup actions (order as in Feature List 6.1). The Executor runs it.
5. A failed step does not stop the list or roll anything back. The failure is reported. A power step that takes longer than its time limit counts as failed. Startup and shutdown actions have no time limit.
6. The Coordinator records the power steps that succeeded in the DeviceTracker, then calls `QlickRemote.activate(target)`, which changes the current activity, ends the switch and publishes the change to its subscribers.
7. The Coordinator saves through Persistence.

Off is the state in which no activity is running. A switch to Off, `coordinator.switch(remote, None)`, ends the current activity: the old activity’s shutdown actions run and its devices are turned off by the same rules, with nothing to start. Switches are serialized per QlickRemote. A switch is not an action: anything that should happen during one goes in the activity’s startup and shutdown lists, so the Executor never calls back into the Coordinator.

**Configuration change.**

1. The setup panel sends a command, and the backend calls the Configurator.
2. The Configurator checks the change against the QlickRemote. Nothing changes yet.
3. It makes the change live: the Listener registers the new triggers before releasing the old ones, or the Executor builds the new script. If Home Assistant refuses, it stops here and the old ones stay in place.
4. It commits the change to the QlickRemote and saves it through Persistence.
5. The panel gets back the QlickRemote’s new configuration, including its problems.

One change covers one button’s trigger, one button’s switch, one button’s action list in one scope, one activity’s devices, or one activity’s startup or shutdown actions. The panel never sends a whole ActionMapping, which prevents lost updates between scopes when two browser tabs are open. Making a button a switch replaces its whole mapping, including its action lists in every activity, so the panel asks first.

Changing the devices of the current activity turns nothing on or off. It takes effect at the next switch.

Deleting an activity also removes the action lists that belong to it and every mapping that switches to it. If a switch is in progress on that QlickRemote, the backend waits for it to finish first. Deleting the current activity takes one step more. The backend first calls `coordinator.switch(remote, None)` and waits for it to finish, so the shutdown actions run while the activity still exists. Then it calls the Configurator to delete it. The backend orchestrates the two. The Configurator and the Coordinator have no dependency on each other.

Deleting one of a QlickRemote’s own buttons also deletes its bindings and its mapping.

**Startup.**

1. Home Assistant sets up a config entry, which gives the model and the name.
2. The integration instance builds the QlickRemote from the RemoteDefinition and its section of the Store file, including the current and last used activity. A saved activity that no longer exists is ignored, so the QlickRemote starts in Off.
3. If an activity is current, its devices are claimed in the DeviceTracker and recorded as on and as turned on by Qlick, so that the next switch can turn them off.
4. The Configurator makes the saved triggers and actions live.
5. The QlickRemoteEntity is created with a reference to the QlickRemote and added to Home Assistant, which shows the right activity from the start.

**Stopping.** Home Assistant unloads a config entry when the remote is reloaded, disabled or deleted. A switch in progress on its QlickRemote is cancelled: the remaining steps are not run, and the current activity does not change. Then its triggers and scripts are released, and its claims in the DeviceTracker.

**Finding problems.** Problems come from two places, and the QlickRemoteHealthCheck merges them each time the panel asks for a QlickRemote’s configuration.

- *At startup*, the Configurator tries to make every saved trigger and action live. Each one that fails is skipped, so it doesn’t stop the others, and is recorded as `bad` (Home Assistant refuses it) or `not_on_remote` (the QlickRemote has no such button).
- *Each time the panel asks*, every live trigger and script is asked what it refers to, and each of those is looked up. This finds things deleted after saving, reported as `missing_entity`, `missing_device`, `missing_area`, `missing_floor` or `missing_label`.

What a trigger or script refers to comes from Home Assistant’s own extraction. Templates and services are not checked, and a lookup that fails counts as found. A missing reference is a warning and never blocks a save.

## Decisions

| Decision | Reason |
| --- | --- |
| The QlickRemote is the single source of truth for the current activity. `activate` is the only mutator. | No duplicated state to synchronize. The Coordinator owns the switching process, not the state, and the QlickRemoteEntity is a projection of it. |
| The QlickRemoteEntity depends on the QlickRemote, never the reverse. Changes flow back through publish/subscribe (Observer). | The domain model has no dependency on its adapters. The QlickRemote works without Home Assistant, and also when the user has disabled the entity. |
| Off is the state in which no activity is running. In Off, action lists don’t run, including global ones. Buttons that switch still work. | Off means it does nothing, but a physical button must still be able to start an activity. |
| Off is not an activity. | It has no action lists or devices, can’t be renamed or deleted, and is never what `turn_on` starts. It would be a special case almost everywhere. |
| Ending an activity is a switch to Off, not just clearing the current activity. A button can switch to Off as it can to an activity. | Shutdown actions run and devices power off as in any other switch, and the current activity has only one way to change. |
| A QlickRemote’s buttons are the union of its RemoteDefinition’s and its own. Bindings, mappings and presses treat both alike. | Physical buttons are the same on every remote of a model. Others, such as the soft buttons on a touchscreen, depend on how the user set up the physical remote. The RemoteDefinition stays immutable and shared. |
| The QlickRemote’s own buttons can be added, renamed and deleted. Those of the RemoteDefinition can’t. | A definition describes the model, not one user’s remote. A fixed id lets bindings and mappings survive a rename. |
| Which soft buttons the physical remote shows at a given moment is not modeled. | Qlick can’t see it and doesn’t need it: a trigger identifies the button. |
| Mappings and bindings live on the QlickRemote. | An Activity must not depend on buttons. |
| A trigger belongs to a button, not to an activity. A button can have several. | A trigger identifies the physical button. What the button does is the mapping’s job. |
| A button has one mapping, which is action lists or a switch, never a mix. | The Coordinator has two operations, `press` and `switch`, and the Executor never calls back into it, so there is no re-entrancy or deadlock. |
| Mapping is an interface with two implementations, SwitchMapping and ActionMapping, not one class with a flag. | Invalid states are unrepresentable: a switch can’t have a scope or actions. Polymorphism replaces type checks, and each class encapsulates its own rules. |
| A switch has no scope. Its button does the same thing in every activity and in Off. | Changing activity is something the user does from any state, so it should always work the same way. |
| Buttons to switch targets is many-to-one: any number of buttons can switch to the same activity, or to Off. | No invariant requires uniqueness. |
| An activity has a fixed id and an editable name. | Mappings survive a rename. |
| Deleting an activity deletes its action lists and the mappings that switch to it. If it is current, there is a switch to Off first. | Referential integrity: no mapping refers to an activity that is gone, and nothing is left running for one. |
| The Listener is separate from the QlickRemote. | Separation of concerns. The QlickRemote does no I/O. |
| The Coordinator holds no domain state and is the single entry point for presses and switches. | The Listener, the runtime card and the QlickRemoteEntity all reach the same two operations. |
| A device is a Home Assistant entity that can be turned on and off. Qlick has no power override of its own. | An entity id identifies a device across activities and QlickRemotes. Equipment without such an entity, or that needs its own power commands, gets one from Home Assistant’s Template switch helper, defined once. |
| The DeviceTracker is shared across QlickRemotes and counts references: a device is turned off only when the last QlickRemote releases it, and only if Qlick turned it on. | Devices can be shared, and no QlickRemote needs to know about the others. Drift is not corrected. |
| An entity that only assumes its state is dead reckoned from what Qlick did, not read. | An assumed state can be wrong for good: some of Home Assistant’s infrared integrations always report on. |
| The DeviceTracker’s records are not saved. After a restart, the current activity’s devices are taken to be on and turned on by Qlick. | The next switch turns off the right devices. The cost is that it can also turn off one the user had turned on before the activity started. |
| Switches on different QlickRemotes are not serialized against each other. | One remote never waits for another. If two switch at the same moment and share a device, it can end up in the wrong power state, which is accepted as rare. |
| A power step has a time limit of 10 seconds. Startup and shutdown actions have none. | Power steps are Qlick’s, and one that never finishes would leave the QlickRemote switching, with its buttons dead. The actions are the user’s and can contain delays of any length, as in any Home Assistant script. Reloading the remote ends a switch that is stuck. |
| When a device is ready is set per device in an activity: at once, when its entity reports that it is on, or after a delay. It only counts when Qlick has just turned the device on, and all devices are waited for together. | Some equipment ignores commands while it starts. A delay in the startup actions would also run when the device was already on. Whether to wait depends on what the activity does next, so it is the activity’s setting. |
| Qlick offers an action of its own, “Select input”, which any Home Assistant action list can use. | Home Assistant sends a command even if it changes nothing. The user chooses the action, so nothing is hidden, and the action lists stay in Home Assistant’s format. |
| An activity has a list of devices and two optional action lists, in a fixed order around the power steps. | Which devices an activity uses is the first thing a user wants to see and set. The power steps depend on what is on and on what other activities and QlickRemotes need, so Qlick works them out. |
| A switch commits the current activity last, shows “switching”, has no rollback or compensation, and is serialized per QlickRemote. During a switch, a press that resolves to an action list is discarded. Re-selecting the current activity is a no-op. | A switch is atomic in the sense of isolation: switches on one QlickRemote never interleave, no press starts an action list during one, and no intermediate state is visible as the current activity. It is not all-or-nothing: a failure is reported and the sequence continues. |
| Each QlickRemote has a QlickRemoteEntity, a thin adapter over the Coordinator. | Activities go through `turn_on` and button presses through `send_command`, so scripts, automations and the runtime card all use the same calls. The setup panel keeps its own backend. |
| The QlickRemoteEntity shows activity names, and `turn_on` accepts a name or an id. | It matches Home Assistant’s Harmony integration. An automation that uses the id survives a rename. |
| `turn_on` with no activity starts the last one used, which the QlickRemote keeps, or the first in the list if there is none. With no activities at all, it does nothing. | A dashboard toggle sends no activity. Home Assistant’s Harmony integration does the same, apart from its configurable default. |
| The current and last used activity are saved in Qlick’s own Store file, as ids, by the Coordinator at the end of each switch. | There is one saved copy, it is up to date after a crash, and the QlickRemote is right from the moment it is built. It doesn’t depend on the entity, which the user can disable. An id survives a rename. |
| One Home Assistant config entry per QlickRemote, holding its model and name. Everything else saved for it is in the Store file. The integration instance is built once, in `async_setup`, and each entry registers its QlickRemote with it. | Setup, unload and removal hooks are per entry, so each one can be reloaded, removed or disabled on its own. Removing an entry must also delete its section of the Store file, because Home Assistant does not. |
| Stored data has a version number, and a change to its shape comes with a migration. | Updates must bring existing installs forward. |
| Remotes are added from Home Assistant’s device settings. Everything else about them is configured in a custom panel with its own sidebar entry. | Adding fits Home Assistant’s own pattern. The panel is one place to configure every remote, and is not tied to a single one. |
| The panel has three tabs: Activities (with the buttons that switch to each one, and to Off), Actions and Triggers. | Switches and triggers don’t depend on an activity, and only action lists do. Separate tabs show that. |
| Configuration changes validate first and commit last. | Atomicity: a change Home Assistant refuses leaves the QlickRemote and the saved data as they were. |
| Missing references are found with Home Assistant’s own extraction, and only warned about. | Parsing the action format ourselves would break as it changes. Home Assistant accepts these configurations, so Qlick doesn’t block them. |
| Whether a service exists is not checked. | Too brittle. |
| The HAIR import is a one-time fill that saves ordinary bindings. | Qlick reads HAIR’s entities from Home Assistant’s registries and never calls HAIR’s code, so HAIR stays optional. |
| The version is written only in `manifest.json`. | Qlick asks Home Assistant for it and puts it in the panel and icon script addresses, so a browser fetches them again after an update. |
| The sidebar icon has its own small script, loaded on every page. | Home Assistant draws the sidebar before it loads any panel. If the script can’t be added, the panel uses `mdi:remote`. |
| Objects for stateful, long-lived things; pure functions for stateless transformations; Home Assistant callbacks stay closures. | Matches how Home Assistant integrations are written. |

## Rejected alternatives

- **Activity holds the mappings.** It would couple the Activity to the buttons.
- **The Coordinator owns the current activity.** It is part of the QlickRemote’s state, and the Coordinator has none.
- **The QlickRemoteEntity owns the current activity, or restores it with `RestoreEntity`.** It would persist the same state twice, and the copies could diverge. Home Assistant writes its own every 15 minutes and on a clean stop, so it can be out of date after a crash.
- **Soft buttons as fixed slots in the RemoteDefinition.** It would set an arbitrary limit, and put one user’s setup in a shared definition.
- **A switch with a scope.** Whether a button changed activity would depend on the current activity, and only global switches would work in Off.
- **A switch as an action inside a sequence.** It would create a circular dependency between the Executor and the Coordinator, and make switches re-entrant.
- **A power override per activity.** The same commands would be entered again in every activity that uses the device, and two activities could disagree about how to turn it off.
- **Adding checks to the user’s actions before running them.** The same action would behave differently in Qlick than in Home Assistant, and Qlick would have to parse the action format.
- **One ready setting per device, shared by all activities.** Changing it in one activity would silently change the others.
- **One user-defined list per activity that mixes devices and actions.** More flexible, but it hides which devices an activity uses, and Home Assistant’s action editor has no step for them.
- **Rolling back after a failed step.** A partial failure is reported and the sequence continues.
- **One runtime class holding config, scripts and listeners.** It assumes a single remote and violates single responsibility.
- **One adapter class for all Home Assistant calls.** It has low cohesion and hides which object depends on what.
- **The Executor and Listener calling Home Assistant’s helpers directly.** It would couple the core to Home Assistant’s internals.
- **A `select` entity for the current activity.** The QlickRemoteEntity already shows and changes it.
- **Entities for the equipment being controlled.** Those are existing Home Assistant devices. Qlick reads their state and calls their services.
- **Configuration stored in entities.** Entities are runtime objects with a registry lifecycle, not persistence.
