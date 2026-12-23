# Qlick: Architecture

Dec 22, 2026

Qlick lets you set up several remotes in Home Assistant, each with its own activities and button mappings. A button press resolves to an action list or an activity switch, and a Coordinator sequences the work. This document records the objects, what each is responsible for, the two flows, the decisions and what each iteration builds. It replaces the single-remote design of v0.1.0.

## Model

```mermaid
flowchart TD
    HA1["Home Assistant<br/>fires a trigger"] -->|trigger| L["Listener<br/>registers the triggers"]
    L -->|press| C["Coordinator<br/>press: resolve, then run<br/>switch: plan, then run<br/>holds no state"]
    A["Adapters<br/>card API, remote entity"] -->|"press, switch"| C
    C -->|"resolve, activate"| R["Remote<br/>mappings and activity"]
    C -->|device plan| D["DeviceTracker<br/>believed device power"]
    C -->|steps| E["Executor<br/>runs steps one at a time"]
    E -->|actions| HA2["Home Assistant<br/>runs the action steps"]
    P["Persistence<br/>saves and loads config"]
    classDef later stroke-dasharray: 5 5
    class A,D later
    classDef ha fill:#eee,stroke:#999
    class HA1,HA2 ha
```

*Every entry point calls the Coordinator; only the Executor runs actions. Dashed: built in iterations 3 and 4. Grey: Home Assistant. This diagram is redrawn from the labels of the original in the Claude Doc, which is not part of this export; Persistence's connections are not drawn here (the Configurator saves through it).*

The Listener and the adapters call the Coordinator. The Coordinator reads the Remote, plans with the DeviceTracker and hands an ordered list to the Executor. The integration instance builds all of them and wires them together.

## Objects and data structures

A data structure holds values and has no behavior of its own. An object encapsulates a data structure together with the methods that mutate it. Qlick keeps the two apart.

| Name | Kind | Holds | Responsible for, and not responsible for |
| --- | --- | --- | --- |
| RemoteDefinition | data structure | Buttons (id, name, group), the image, the hotspot positions | Static. One definition serves any number of remotes. |
| Remote | object | Its buttons, activities, mappings (per activity plus global, keyed by button), trigger bindings, current activity | Owns the invariants. `resolve(button)` returns an action list, a switch or nothing. `activate(activity)` is the only way the current activity changes. Does no I/O. |
| Activity | data structure, held by a Remote | Devices (optional power override, order, delay), startup actions, shutdown actions | Describes what the activity needs. Knows nothing about the remote’s buttons. |
| Mapping | data structure, held by a Remote | Either an action list or a switch to an activity | Never a mix of the two. A sequence contains actions only. |
| Listener | object | One detach handle per (remote, button) | Registers each binding with Home Assistant’s trigger helper. Each callback closes over (remote, button) and calls `coordinator.press`. Is told when bindings change. Home Assistant does the matching. |
| Coordinator | object, no state | Nothing | The single entry point. `press(remote, button, context)` and `switch(remote, target)`. Sequences the other objects. |
| Executor | object | The step it is running | Runs an ordered list of steps, one at a time. The only place actions touch the outside world. Never calls the Coordinator. |
| Configurator | object, no state | The problems found when saved settings were made live | Added in iteration 1. Applies one configuration change in order: check it against the Remote, make it live (the Listener registers triggers, the Executor builds the script), commit it to the Remote, save it through Persistence. A refused change leaves all four untouched. Also makes a remote’s saved settings live when it starts. Called by the setup panel’s backend API. |
| DeviceTracker | object | Believed power state per device, shared across remotes | `changes_for(desired)` returns the device changes needed. Fed by observation where a device entity exists, by dead reckoning otherwise. Observes only; never corrects drift. |
| Persistence | object | Nothing | Saves and loads the remotes’ configuration. The backing store sits behind this boundary and is decided later. |
| Adapters | objects | Cached values | The `remote` entity per Remote, the backend API for the setup panel and the runtime card, and any press events. Thin; they call the Coordinator. Entity properties return cached values and do no I/O. |
| Integration instance | object | The other objects | The composition root. Builds and wires the objects and owns their lifecycle. |
| Remote view | frontend object | The image | Lives in the JavaScript frontend: the runtime card, and the setup panel once it shows the image. Maps image regions to the Remote’s button ids, so it depends on the Remote’s button list. |

Mappings and bindings live on the Remote, not on the Activity, because an Activity must not depend on a remote’s buttons. Activities are per remote. Devices can be shared between remotes.

## Flows

**Button press.**

1. Home Assistant fires a trigger bound to a (remote, button). The Listener’s callback calls `coordinator.press(remote, button, context)`.
2. The Coordinator asks `remote.resolve(button)`.
3. Nothing resolves: it stops.
4. An action list resolves: it goes to `executor.run`.
5. A switch resolves: it becomes `coordinator.switch(remote, target)`.

**Activity switch.**

1. The Coordinator asks the Remote for its current activity. If it equals the target, nothing happens.
2. It asks the DeviceTracker for the device changes needed to reach the target’s devices.
3. It builds one ordered list: the old activity’s shutdown actions, the power steps, then the new activity’s startup actions (order as in Feature List 6.1).
4. The Remote shows a “switching” status while the Executor runs the list.
5. A failed step does not stop the list or roll anything back. The failure is reported.
6. The Coordinator records the result in the DeviceTracker, then calls `remote.activate(target)`. The current activity changes last.

Switches on one remote run one at a time. A switch is not an action: anything that should happen during one goes in the activity’s startup and shutdown lists, so the Executor never calls back into the Coordinator.

## Decisions

| Decision | Reason |
| --- | --- |
| The Remote owns its current activity, and `activate` is the only mutator. | The current activity is the Remote’s state. The Coordinator owns the switching process, not the state. |
| Mappings and bindings live on the Remote. | An Activity must not depend on a remote’s buttons. |
| A mapping is an action list or a switch, never a mix. | The Coordinator has two operations, `press` and `switch`, and the Executor never calls back into it, so there is no re-entrancy or deadlock. |
| The Listener is separate from the Remote. | Separation of concerns. The Remote does no I/O. |
| The Coordinator holds no state and is the single entry point. | The Listener, the card and the `remote` entity all reach the same two operations. |
| The DeviceTracker is shared across remotes and only observes. | Devices can be shared. A device turns off only when no remote’s current activity needs it. Drift is not corrected. |
| A switch commits the activity last, shows “switching”, does not roll back, runs one at a time per remote, and re-selecting the current activity does nothing. | A failure is reported and the sequence continues. Presses during a switch are not specially handled. |
| Remotes are added from Home Assistant’s device settings. Each is an HA device. | It fits Home Assistant’s own pattern. The setup panel in the sidebar configures everything inside a remote. |
| Objects for stateful, long-lived things; pure functions for stateless transformations; Home Assistant callbacks stay closures. | Matches how Home Assistant integrations are written. |
| Multi-remote from iteration 1, no migrations. | Nothing is released, so there are no installs to carry forward. |
| Each Remote has a Home Assistant `remote` entity, a thin adapter over the Coordinator. | Activities go through `turn_on` and button presses through `send_command`, so scripts, automations and the runtime card all use the same calls. The setup panel keeps its own backend API. |
| One Home Assistant config entry per remote, holding its model and name. Each remote’s configuration is kept in a Store file, keyed by remote id. The integration instance is built once in async_setup, and each entry registers its Remote with it. | Setup, unload and removal hooks are documented for each entry, and each remote can be reloaded, removed or disabled on its own. Removing an entry must also delete that remote’s data from the Store file, because Home Assistant does not. |
| Setup is a custom panel with its own entry in Home Assistant’s sidebar. You choose a remote there, then define its activities and button triggers and mappings. | One place to configure every remote, instead of one card per remote on a dashboard. The panel is not tied to a single remote. |

## Rejected alternatives

- **Activity holds the mappings.** It would need to know the remote’s buttons.
- **The Coordinator owns the current activity.** It is the Remote’s state.
- **A switch as an action inside a sequence.** The Executor would have to call back into the Coordinator.
- **Rolling back after a failed step.** A partial failure is reported and the sequence continues.
- **One runtime class holding config, scripts and listeners (v0.1.0).** It assumes a single remote and carries too many responsibilities.
- **Entities for the equipment being controlled.** Those are existing Home Assistant devices. Qlick reads their state and calls their services.
- **Configuration stored in entities.** Entities are runtime objects with a registry lifecycle, not persistence.

## Build order

| Iteration | Builds |
| --- | --- |
| 1 | RemoteDefinition, Remote, Persistence, Listener, `Coordinator.press`, Executor, the backend API for the setup panel, and the setup panel itself, where I choose a remote to configure. Multi-remote from the start. A press runs the button’s global mapping. |
| 2 | Activities: the Remote’s current activity, per-activity mappings, switch mappings (which only set the current activity for now) and the `remote` entity adapter. |
| 3 | The Remote view (the interactive image) and listen mode. |
| 4 and 5 | DeviceTracker, the full `Coordinator.switch`, device power management, startup and shutdown lists. Notes only; not final. |

Iteration 1 reuses what v0.1.0 proved: the model rules, the Home Assistant calls in `ha_adapter` (trigger validation and attachment, the Script runner), the Harmony One definition (40 buttons), the setup card (reused in the panel) and the tests. v0.1.0 itself has not been verified on a real Home Assistant.

## Open decisions

| Question | Current lean |
| --- | --- |
| How are button presses exposed as events? | Undecided, and not needed yet (S12 is in Later): one `event` entity with all button types, or one per button. |
| Keep a `select` entity beside the `remote` entity? | No. |
| Where are dead-reckoning updates written to the DeviceTracker? | The Coordinator, from the Executor’s report. |
| What does a switch mapping do in iteration 2, before the DeviceTracker exists? | It can only set the current activity. To confirm. |
| Do Home Assistant’s action and trigger editors work inside a custom panel? | Expected yes. Spike K3 proved them inside a dashboard card, not a panel. Verify early in iteration 1. |
