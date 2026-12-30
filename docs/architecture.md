# Qlick: Architecture

This document is the guide to how Qlick is structured: the objects, what each is responsible for, the flows between them, and the reasons. It describes the intended structure and does not track what has been built. What Qlick does is in the [feature list](feature-list.md), and the rules for how we build it are in the [standards](standards.md).

If something we want to build doesn’t fit this document, we stop and find out why. Either this document needs to change, or we are building the wrong thing.

## Principles

- **A single entry point per kind of request.** Every press and every activity switch goes through the Coordinator. Every change to a QlickRemote’s configuration goes through the Configurator. Adding, renaming and deleting a remote belong to Home Assistant’s config entries.
- **Side effects are isolated.** Domain logic decides and has no side effects. Every side effect goes through a port and is carried out by an adapter at the boundary.
- **Single source of truth.** Each piece of state is encapsulated in one object, which is its only mutator.
- **Home Assistant’s own formats and helpers.** Actions and triggers are stored in Home Assistant’s formats, and Home Assistant validates and runs them. Where Home Assistant has a standard way to do something, Qlick does it that way, so that it behaves as users expect. Qlick never parses these formats itself.
- **Ports and adapters.** The core declares the interfaces it needs (ports), and the adapters in `ha/` implement them over Home Assistant’s internal helpers. The core works with Home Assistant’s data formats.
- **No third-party add-ons.** HAIR may be a source of triggers, but Qlick never depends on it or calls its code.

## Model

```mermaid
flowchart TD
    HA1["Home Assistant<br/>fires a trigger"] -->|trigger| L["Listener<br/>registers the triggers,<br/>filters what is not a press"]
    U["Home Assistant<br/>dashboards (with the<br/>runtime card), automations"] -->|"remote.* actions"| N["QlickRemoteEntity<br/>entry point for<br/>remote.* actions"]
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

*Grey: Home Assistant. Dotted: publish/subscribe (Observer). The QlickRemoteEntity subscribes to its QlickRemote. Not drawn: the integration instance, which is the composition root; the TriggerImporter, the ActionSuggester and the QlickRemoteHealthCheck, which the setup panel backend uses; and the adapters in `ha/`.*

## Objects and data structures

A data structure holds values and has no behavior of its own. An object encapsulates a data structure together with the methods that mutate it. Qlick keeps the two apart.

**Domain**

| Name | Kind | Responsible for, and not responsible for |
| --- | --- | --- |
| RemoteDefinition | data structure | The buttons, image and hotspot positions of one remote model, what each button normally does when held, and optionally the region for a QlickRemote’s own buttons. Immutable, and shared by every QlickRemote of that model. |
| QlickRemote | object, aggregate root | The domain model of one remote: its own buttons, trigger bindings, activities, the icons of Off and Help, mappings, current and last used activity, and the switch in progress with its target. These change only through it, and it enforces the invariants across them. Resolves what a press means. Publishes its changes (Observer) and is decoupled from its subscribers. Does no I/O. |
| Activity | data structure, part of the QlickRemote aggregate | Declares the desired state: an ordered list of devices, each with the delay before it is ready, and the startup and shutdown actions. Has no dependency on buttons. |
| Mapping | object, part of the QlickRemote aggregate | What one button does. An interface with two implementations: **SwitchMapping**, which has a target: an activity, Off or, for Help, the current activity, and **ActionMapping**, which has action lists for Press and Hold, by scope. Callers depend on the interface. No reference to a mapping leaves the aggregate. Referential integrity is the QlickRemote’s job. |
| DeviceTracker | object | Reference counting for devices, shared across QlickRemotes: which QlickRemotes claim a device or were the last to let go of it, its believed power state, and whether it is still starting. Nothing else determines whether a device is on or ready. Decides what a switch must turn on and off. Never acts on a device itself, and never corrects drift. |

**Application**

| Name | Kind | Responsible for, and not responsible for |
| --- | --- | --- |
| Coordinator | object | An application service, and the single entry point for run-time requests: a press and a switch. Orchestrates the other objects, runs one switch at a time for each QlickRemote, and interrupts it for a newer one. Holds no domain state and no domain rules. |
| Configurator | object | An application service, and the single entry point for configuration changes. Applies each change atomically, and makes a QlickRemote’s saved configuration live at startup. |
| Listener | object | Translates Home Assistant’s trigger events into presses, and filters out what is not a press. Home Assistant does the matching. |
| Executor | object | The only object that runs action lists. Builds, caches and runs them, and runs the steps of a switch in order. Has no dependency on the Coordinator. |
| InputSelector | object, stateless | An application service behind the “Select input” action. Selects an input unless the media player already reports it. To the Executor, “Select input” is an action like any other. |
| TriggerImporter | object, stateless | An application service. Proposes which button of a trigger source belongs to each button of a QlickRemote, and applies the chosen ones through the Configurator, as ordinary bindings. Has no knowledge of any particular source. |
| ActionSuggester | object, stateless | An application service. Proposes an action for each button of a group from what a Home Assistant device offers, and applies the chosen ones through the Configurator, as ordinary action mappings. Has no knowledge of any particular integration. |
| QlickRemoteHealthCheck | object, stateless | A query service. Reports what in a QlickRemote’s saved configuration isn’t working. Changes nothing and never refuses a change. |

**Boundary**

| Name | Kind | Responsible for, and not responsible for |
| --- | --- | --- |
| Integration instance (`Qlick`) | object | The composition root. Builds the objects, injects their dependencies and owns their lifecycle. |
| Persistence | object | The data store. The unit of persistence is the aggregate: a save replaces everything stored for one QlickRemote. |
| QlickRemoteEntity | object, a Home Assistant entity | The adapter between Home Assistant’s `RemoteEntity` interface and one QlickRemote. Projects the QlickRemote as entity state: the current activity, on or off, which RemoteDefinition it has, and its own buttons, each with its icon if it has one. Delegates requests to the Coordinator. Stateless. |
| Setup panel backend | module | The setup panel’s API, for administrators only. Queries the QlickRemote and the QlickRemoteHealthCheck, and sends changes through the Configurator, imports through the TriggerImporter and suggestions through the ActionSuggester. |
| Remote view | frontend object | Shows the image and maps its regions to buttons, in the runtime card and the setup panel. Depends on the RemoteDefinition. |

What the user calls a remote, such as “Living room”, is three things in Home Assistant: a config entry, a device, and a QlickRemoteEntity on that device. Behind them is one QlickRemote. Where it matters which of these is meant, this document uses the exact name, and “physical remote” for the one in your hand.

## The boundary with Home Assistant

Home Assistant’s helpers for scripts, triggers, registries, storage and panels are internal code, not a published interface, and can change in any release. The adapters in `ha/` isolate Qlick from them, with one module per job.

Each consumer declares the narrow interface it needs (interface segregation), and the implementation is injected through its constructor (dependency inversion). Adapters contain no policy: when to build, cache or discard something is the consumer’s decision.

Code that only needs Home Assistant’s published interfaces, such as the config flow, the entity and the panel’s backend, uses them directly.

## Flows

**Button press.**

1. Home Assistant fires a trigger, and the Listener passes it to the Coordinator if it is a press. The QlickRemoteEntity calls the Coordinator too, also for the runtime card, so every press behaves the same. A hold is a press of its own kind and takes the same path.
2. The Coordinator asks the QlickRemote to resolve the button and whether it was pressed or held. The answer is an action list, a switch or nothing.
3. An action list goes to the Executor. A switch becomes an activity switch.

**Activity switch.** The target of a switch is an activity or Off. A switch to Off is the same flow, with nothing to start. A switch to where the QlickRemote already is starts it again: the same flow, without the shutdown actions. Help is a switch to wherever that is, and never interrupts another switch.

1. The Coordinator interrupts any earlier switch on the same QlickRemote, but lets the shutdown actions of the earlier switch finish. Then the Coordinator tells the QlickRemote that a switch to the target is in progress, and the QlickRemote publishes the change.
2. The Coordinator has the Executor run the shutdown actions of the old activity.
3. The DeviceTracker claims the target’s devices, releases the old activity’s devices, and returns the changes needed.
4. The Coordinator has the Executor turn the devices on and off, and records the results in the DeviceTracker.
5. In a switch to an activity, the Coordinator waits until the target’s devices are ready, and then has the Executor run the startup actions.
6. In a switch to Off, the Coordinator waits until the released devices that no QlickRemote claims are off.
7. The Coordinator activates the target on the QlickRemote, and the QlickRemote ends the switch and publishes the change.
8. The Coordinator saves through Persistence.

**Configuration change.**

1. The Configurator checks the change against the QlickRemote. Nothing changes yet.
2. It makes the change live, through the Listener or the Executor. If Home Assistant refuses, it stops here, and what was live stays in place.
3. It commits the change to the QlickRemote and saves it through Persistence.

Each change covers one part of the configuration, never the whole of it, so two browser tabs can’t overwrite each other’s work.

Deleting the current activity, or the one being started, takes a switch to Off first, so that its shutdown actions run while it still exists. The setup panel backend orchestrates the two. The Configurator and the Coordinator have no dependency on each other.

**Startup.** The integration instance builds the QlickRemote from its RemoteDefinition and what was saved, including the current activity, and has the DeviceTracker claim that activity’s devices. The Configurator then makes the saved triggers and actions live. One that fails is reported and doesn’t stop the others.

**Stopping.** A switch in progress is cancelled, including its shutdown actions, and the current activity does not change. So is turning off a device that is still starting. Then the triggers, the scripts and the claims are released.

## Decisions

| Decision | Reason |
| --- | --- |
| The QlickRemote is the single source of truth for the current activity, and changes it in one place. | No duplicated state to synchronize. The Coordinator owns the switching process, not the state. |
| The QlickRemoteEntity depends on the QlickRemote, never the reverse. Changes flow back through publish/subscribe (Observer). | The domain model has no dependency on its adapters. It works without Home Assistant, and also when the user has disabled the entity. |
| The runtime card depends only on the QlickRemoteEntity and the RemoteDefinition. It reads the entity’s state, and uses its `send_command` action for every button, as scripts and automations do. Only the setup panel has a backend of its own. | One way in for everything that uses a remote, so all of it behaves the same. |
| Off is the state in which no activity is running. It is not an activity, and it is reached by a switch like any other. | As an activity, it would be a special case almost everywhere. As a switch, shutdown actions and power off follow the same rules, and the current activity has only one way to change. |
| Mappings and bindings live on the QlickRemote, not on the Activity. | An Activity must not depend on buttons. A trigger identifies the physical button, and what the button does is the mapping’s job. |
| A button has one mapping, which is action lists or a switch, never a mix. They are two implementations of one interface. | Invalid states are unrepresentable, and polymorphism replaces type checks. The Executor never calls back into the Coordinator, so there is no re-entrancy or deadlock. |
| Whether a button is held is decided by its trigger, or by the runtime card for a touch. The core only knows which of the two, Press or Hold, was used. | Only the source can tell a press from a hold. Any trigger can be used for either. |
| A QlickRemote’s buttons are the union of its RemoteDefinition’s and its own. Only its own can be added, renamed, reordered and deleted. | A definition describes the model, not one user’s remote, so it stays immutable and shared. |
| Buttons and activities have a fixed id and an editable name. | References survive a rename. |
| Deleting an activity or a button also deletes what refers to it. | Referential integrity. |
| A device is a Home Assistant entity that can be turned on and off. | An entity id identifies a device across activities and QlickRemotes. Equipment without one gets it from Home Assistant’s Template switch helper, defined once. |
| The DeviceTracker is shared across QlickRemotes. | Devices can be shared, and no QlickRemote needs to know about the others. |
| Who turned a device on is not tracked. | The outcome depends only on the activity, so a missed command is corrected the next time the activity is left. |
| The DeviceTracker’s records are not saved. After a restart, devices of the current activity that can’t report their state are taken to be on. | The others are read from their entities. |
| Switches on one QlickRemote never overlap. A newer one interrupts the one in progress, except for its shutdown actions, and the current activity is committed last. | The user’s last choice is what counts. Shutdown actions run once and completely. No intermediate state is visible as the current activity. There is no rollback or compensation. |
| Switches on different QlickRemotes are not serialized against each other. | One remote never waits for another. If two switch at the same moment and share a device, it can end up in the wrong power state, which is accepted as rare. |
| An activity has a list of devices and two optional action lists, in a fixed order around the power steps. | The power steps depend on what is on and on what other activities and QlickRemotes need, so Qlick works them out. |
| “Select input” is a Home Assistant action, not a feature of the action lists. | The user chooses it, so nothing is hidden, and the action lists stay in Home Assistant’s format. |
| Help is a switch, not an action. | It changes devices, so it goes through the Coordinator, and it also works in Off. As an action, it would make the Executor depend on the Coordinator. |
| The current activity is saved by Qlick, at the end of each switch, with the configuration but separate from it. | There is one saved copy, it is up to date after a crash, and it doesn’t depend on the entity, which the user can disable. |
| A trigger source is a port. For each of its buttons, its adapter offers complete sets of triggers: for a press only, for a press that repeats while held, and for a press with a separate hold, whichever of these the source supports. HAIR is the first source. | Only the adapter can know what a press is in its source, and which triggers belong together. The TriggerImporter stays the same for every source. |
| What a device offers is read through a port. Where Home Assistant can’t tell which commands a `remote` entity accepts, the adapter knows them for the integrations that Qlick supports. | Only the integration determines its commands, and Home Assistant has no standard way to list them. The ActionSuggester stays the same for every integration. |
| One Home Assistant config entry per QlickRemote, holding only its model and name. | Each one can be reloaded, disabled or removed on its own. |
| Remotes are added in Home Assistant’s device settings, and configured in Qlick’s own panel. | Adding fits Home Assistant’s own pattern. The panel is one place to configure every remote. |

## Rejected alternatives

- **The Coordinator owns the current activity.** It is part of the QlickRemote’s state, and the Coordinator has none.
- **The QlickRemoteEntity owns or restores the current activity.** It would persist the same state twice, and Home Assistant’s copy can be out of date after a crash.
- **Soft buttons as fixed slots in the RemoteDefinition.** It would set an arbitrary limit, and put one user’s setup in a shared definition.
- **A hold as an extra button that belongs to another one.** It would need an id, a name and a relation of its own, for something that is part of the button.
- **Passing “down” and “up” on to the device.** Every “down” would depend on an “up” that may never arrive, and only some devices understand them.
- **A switch with a scope.** Whether a button changed activity would depend on the current activity, and only global switches would work in Off.
- **A switch as an action inside a sequence.** It would create a circular dependency between the Executor and the Coordinator, and make switches re-entrant.
- **A power override per activity.** The same commands would be entered again in every activity that uses the device, and two activities could disagree about how to turn it off.
- **Adding checks to the user’s actions before running them.** The same action would behave differently in Qlick than in Home Assistant, and Qlick would have to parse the action format.
- **One user-defined list per activity that mixes devices and actions.** More flexible, but it hides which devices an activity uses, and Home Assistant’s action editor has no step for them.
- **One runtime class holding config, scripts and listeners.** It assumes a single remote and violates single responsibility.
- **One adapter class for all Home Assistant calls.** It has low cohesion and hides which object depends on what.
- **A `select` entity for the current activity.** The QlickRemoteEntity already shows and changes it.
- **Entities for the equipment being controlled.** Those are existing Home Assistant devices.
- **Configuration stored in entities.** Entities are runtime objects with a registry lifecycle, not persistence.
