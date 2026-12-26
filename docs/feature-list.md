# Qlick: Feature List

Draft 3. Features marked **(proposed)** are my suggestions and still need your decision. Everything else has been accepted or comes from your description.

## 1. Purpose

A Home Assistant plugin for managing a home theatre. It maps button presses, from a physical remote or from an on-screen picture of one, to actions. What a button does depends on the current activity, unless the button is set to be global. You can set up several remotes, for example one for the living room and one for the theatre.

## 2. Core concepts

- **Remote definition:** the description of one remote model: its buttons (id, name and group), its image and the position of each button on it. One definition can serve any number of remotes.
- **Remote:** a configured instance of a remote definition, such as “Living room”. Each remote has its own activities, mappings, trigger bindings and current activity, and appears in Home Assistant as a device.
- **Button:** one button of a remote. Most come from the remote definition and are shown as a clickable region on the remote image. I can add others, such as the soft buttons on a touchscreen.
- **Activity:** a named mode such as “Watch TV”, “Watch Movie” or “Play Xbox”. Each remote has its own activities, and at most one is current at a time. Each activity has a set of devices, plus optional startup and shutdown actions.
- **Off:** the state of a remote in which no activity is running. It is not an activity: no actions can be assigned to it, and none run in it. Switching to Off ends the current activity.
- **Device:** a piece of equipment, such as a TV, receiver or console, that the plugin can turn on and off. In Home Assistant it is an entity that can be turned on and off, such as a media player or a switch. Several remotes can use the same device.
- **Trigger:** the incoming event that a button is bound to, for example an event from an IR remote integration. Triggers belong to the button and are the same in every activity.
- **Action:** what happens when a button fires: a Home Assistant service call, script or scene, or a sequence of these.
- **Switch:** a change of the current activity. A switch is not an action; it has its own rules (section 6).
- **Mapping:** what a button does: either actions or a switch, never both. Each button has at most one mapping.
- **Scope:** where an action list applies: in one activity, or in all of them (global, which doesn’t include Off). One button can have an action list in each scope. A switch has no scope.

## 3. Setup panel

### 3.1 Activities

- Create, rename, reorder and delete a remote’s activities.
- Optional icon for each activity.

### 3.2 Remotes

- Add a remote from Home Assistant’s device settings: choose a supported remote model, give the remote a name, and optionally an area. The remote then appears as a device.
- Rename or delete a remote in the same place. Deleting a remote removes its configuration.
- A Qlick entry in Home Assistant’s sidebar opens the setup panel. I choose a remote there, then configure it in three tabs:
  - **Activities:** a list of the activities and Off, and everything about the one I open: the buttons that switch to it, its devices, startup actions and shutdown actions.
  - **Actions:** the action list of each button, for the activity chosen under “Actions for”, or for “Global (except Off)”.
  - **Triggers:** the triggers of each button, and the import from HAIR.
- Add, rename and delete a remote’s own buttons, for buttons that aren’t in its definition.
- Show an interactive image of the chosen remote.

### 3.3 Button mapping

- Click a button on the image to open its mapping editor.
- Choose the **trigger**: the event that maps to this button. A button can have several, and they don’t depend on the activity. Any Home Assistant event can be a trigger; IR receivers and ESPHome devices are the main sources.
- Choose the **action** the button performs. An action can be a sequence of several actions with delays, a macro (section 7).
- Choose the action’s **scope**: one activity, or global.
- The same button can have a different action in each activity, and a global fallback.
- Any button can be made a switch button, which switches to an activity or to Off instead of running actions. It does the same in every activity and in Off. Several buttons can switch to the same activity.
- Making a button a switch button removes its actions in every activity, so the panel asks first.
- Buttons that already have a mapping are visibly marked on the image.
- A “listen” mode captures the next real event, so you don’t have to type event names.
- A test button runs an action from the editor.

### 3.4 Devices

- Pick devices from those already in Home Assistant, rather than defining them again.
- Use each device’s standard power on and off service for its type.
- Equipment that has no such entity, or needs its own power commands, gets one from Home Assistant’s Template switch helper. The plugin has no power override of its own.

### 3.5 Activity devices and actions

- Assign devices to an activity, from those already in Home Assistant.
- Put the devices in the order they are turned on.
- For each assigned device, choose when it is ready after the plugin turned it on:
  - at once (the default)
  - when Home Assistant reports that it is on. Only offered if its entity knows its real state.
  - after a delay, in milliseconds
- A device added to an activity starts with a copy of the setting it has in another activity of the same remote. The settings are not linked.
- Edit the activity’s startup and shutdown actions, each a sequence of actions with optional delays. Both are optional. In the panel, a list with actions starts open and an empty one starts closed.
- Above the startup actions, a shortcut adds a “Select input” step (section 7): I choose one of the activity’s devices and one of its inputs.

## 4. Remote cards

- There is no separate run mode. The plugin is always active, and trigger events run their mapped actions whether or not any card is open.
- The setup panel configures activities, devices and button mappings (section 3).
- A remote card shows the image of one chosen remote and that remote’s current activity. Tapping a button on the image runs its mapped action, exactly as the matching physical button press (the trigger event) does.
- Brief visual feedback on the button when it fires.
- Switch activity directly from a remote card.

## 5. Mapping resolution

When a button fires, the plugin decides what to do from the button’s mapping and that remote’s current activity:

1. If the button is a switch button, start its switch, whatever the current activity, and also in Off.
2. Otherwise, in Off or during a switch, do nothing.
3. Otherwise, if the button has an action list for the current activity, run it.
4. Otherwise, if it has a global action list, run that.
5. Otherwise, do nothing.

So in Off only switch buttons work, which is how a physical button starts an activity.

## 6. Activity switching

Switching activity turns devices on and off and runs the activities’ exit and entry actions. The devices, their assignments and the actions are all configured in the setup panel (section 3).

- Activities define the desired state. When an activity starts, every device assigned to it that is not already on is turned on; a device already on is left alone.
- When switching activities, a device that the previous activity turned on and the new activity doesn’t need is turned off.
- A device that both activities use stays on, with no off and on cycle.
- The plugin records which devices it turned on, and only turns those off. A device that was already on before the activity started is never turned off by the plugin. The record is kept in memory. After a restart of Home Assistant, the current activity’s devices are assumed to be on and turned on by the plugin.
- Re-selecting the current activity does nothing.
- A device’s state is read from its entity where the entity knows it. For devices with no state feedback, such as IR-controlled equipment, the plugin uses dead reckoning: if the plugin turned it on, it is assumed to be on.
- Devices are turned on in the order I listed them, for example TV first, then receiver.
- Switching to Off ends the current activity: its shutdown actions run, and the devices the plugin turned on are turned off. It affects only its own remote, and there is no switch that ends the activities of several remotes.
- Several remotes can use the same device. A device is turned off only when no remote’s current activity needs it, and the record of what the plugin turned on is shared by all remotes.
- A switch is its own kind of request, separate from button actions. Anything that should happen during a switch goes in the activities’ startup and shutdown actions.
- Switches on one remote run one at a time. While a switch runs, the remote shows that it is switching, and the target activity becomes current when the sequence ends.
- The plugin observes device states but does not correct changes made outside the plugin, such as a device someone turned on by hand.

### 6.1 Order of changes

Shutdown actions run when an activity is exited, and startup actions when one is entered. Switching from activity A to B runs these steps in order:

1. A’s shutdown actions.
2. Devices that only A needed are turned off.
3. Devices that B needs are turned on.
4. The devices just turned on become ready. They are waited for together, so this takes as long as the slowest one. A device that doesn’t report that it is on within 2 minutes is logged, and the switch continues.
5. B’s startup actions, so they can set inputs or volume on devices that are ready.

If a startup or shutdown action or a power command fails, the switch continues with the remaining steps. A power command that takes longer than 10 seconds counts as failed. Startup and shutdown actions have no time limit. Nothing is rolled back, and the failure is reported.

Reloading, disabling or deleting the remote in Home Assistant cancels a running switch: the remaining steps don’t run, and the activity doesn’t change.

## 7. Actions

- Call any Home Assistant service, with parameters.
- Run a script or activate a scene.
- “Select input”, an action of the plugin’s own: selects an input on a media player, unless the media player reports that it is already set. If the input isn’t known or is only assumed, the command is sent. It works in any Home Assistant automation or script too.
- An action sequence (a macro): several actions run in order, with optional delays between them. Buttons, startup actions and shutdown actions can all use sequences. A sequence contains actions only; it cannot contain a switch.

Switching the current activity is not an action. A button has either actions or a switch (section 6).

## 8. Remote definitions

- Each remote definition consists of an image (SVG), a list of its buttons, each with an id, a name and a group, and their positions on the image.
- One definition serves any number of remotes. A remote’s activities, mappings and bindings are stored separately from the definition.
- Adding a new remote model means adding a new definition, with no code changes.
- The first supported remote is the Logitech Harmony One. Its definition is built by hand during development.
- A simple way to define other remotes will be worked out later. Using external tools is acceptable.

## 9. State and platform

- Each remote is a Home Assistant device. Its current activity is exposed as an entity, so automations and dashboards can read and change it. It is kept through a restart, a crash or a power cut.
- Configuration is done through the Home Assistant UI, with no YAML required.
- **(proposed)** Automations and scripts can press a button on a remote, with the same result as the physical button.
- Installable through the Home Assistant Marketplace (the former HACS).

## 10. Explicitly not planned

- Dependence on other activity or remote integrations.
- Built-in knowledge of specific device brands: devices are turned on and off through their Home Assistant entities.
- Separate triggers for hold and double-press. For now, a button press is a button press.
- Remembering per-activity state, such as the last volume, for now.
- Identifying raw IR signals. IR remotes use a separate integration such as HAIR to turn signals into triggers. Any source that produces a Home Assistant trigger works.
- Sharing one mapping between several remotes.
- Device states finer than on and off, such as an input or a volume. The plugin doesn’t keep track of them. Use startup actions for those.
- Automatically correcting devices changed outside the plugin.

## 11. Future features

- A “help” action that troubleshoots when devices are not in the correct state.
- Define a remote once: create a remote’s button list and trigger bindings from an existing Home Assistant device, such as a remote defined in HAIR, so it doesn’t have to be defined twice.
- Create a remote’s own buttons from HAIR triggers that match none of its buttons.
- **(proposed)** Copy a remote’s setup to another remote of the same model.

## 12. Open questions

- How will definitions for remotes other than the Harmony One be authored? Deferred until the first definition is built.
