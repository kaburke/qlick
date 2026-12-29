# Qlick: Feature List

Draft 3. Features marked **(proposed)** are my suggestions and still need your decision. Everything else has been accepted or comes from your description.

## 1. Purpose

A Home Assistant plugin for managing a home theatre. It maps button presses, from a physical remote or from an on-screen picture of one, to actions. What a button does depends on the current activity, unless the button is set to be global. You can set up several remotes, for example one for the living room and one for the theatre.

## 2. Core concepts

- **Remote definition:** the description of one remote model: its buttons (id, name and group), its image and the position of each button on it. One definition can serve any number of remotes.
- **Remote:** a configured instance of a remote definition, such as “Living room”. Each remote has its own activities, mappings, trigger bindings and current activity, and appears in Home Assistant as a device.
- **Button:** one button of a remote. Most come from the remote definition and are shown as a clickable region on the remote image. I can add others, such as the soft buttons on a touchscreen.
- **Press and Hold:** the two ways to use a button. Each has its own triggers and actions.
- **Activity:** a named mode such as “Watch TV”, “Watch Movie” or “Play Xbox”. Each remote has its own activities, and at most one is current at a time. Each activity has a set of devices, plus optional startup and shutdown actions.
- **Off:** the state of a remote in which no activity is running. It is not an activity: no actions can be assigned to it, and none run in it. Switching to Off ends the current activity.
- **Device:** a piece of equipment, such as a TV, receiver or console, that the plugin can turn on and off. In Home Assistant it is an entity that can be turned on and off, such as a media player or a switch. Several remotes can use the same device.
- **Trigger:** the incoming event that a button is bound to, for example an event from an IR remote integration. Triggers belong to the button’s Press or Hold and are the same in every activity.
- **Action:** what happens when a button fires: a Home Assistant service call, script or scene, or a sequence of these.
- **Switch:** a change of the current activity. A switch is not an action; it has its own rules (section 6).
- **Mapping:** what a button does: either actions or a switch, never both. Each button has at most one mapping.
- **Scope:** where an action list applies: in one activity, or in all of them (global, which doesn’t include Off). One button can have an action list for Press and one for Hold in each scope. A switch has no scope.

## 3. Setup panel

### 3.1 Activities

- Create, copy, rename, reorder and delete a remote’s activities.
- Optional icon for each activity, and for Off and Help. A remote’s own button that switches to one of them has the same icon.

### 3.2 Remotes

- Add a remote from Home Assistant’s device settings: choose a supported remote model, give the remote a name, and optionally an area. The remote then appears as a device.
- Rename or delete a remote in the same place. Deleting a remote removes its configuration.
- One setup panel, opened from Home Assistant’s sidebar, configures the activities, actions and triggers of every remote.
- Import triggers from a HAIR remote, as a one-time fill, not a link. A button can be set to repeat while it is held, or to have a Hold of its own.
- A change is checked when I save it. One that is refused changes nothing.
- Whatever in a remote’s setup isn’t working is reported in the panel, with what it concerns.
- Add, rename, reorder and delete a remote’s own buttons, for buttons that aren’t in its definition.
- Show an interactive image of the chosen remote, or its buttons as a list.

### 3.3 Button mapping

- Click a button on the image to edit its mapping.
- Choose the **trigger**: the event that maps to this button. A button can have several, and they don’t depend on the activity. Any Home Assistant event can be a trigger; IR receivers and ESPHome devices are the main sources.
- Choose the **action** the button performs. An action can be a sequence of several actions with delays, a macro (section 7).
- Choose the action’s **scope**: one activity, or global.
- The same button can have a different action in each activity, and a global fallback.
- Any button can be made a switch button, which switches to an activity or to Off, or is a Help button, instead of running actions. It does the same in every activity and in Off, whether it is pressed or held. Several buttons can switch to the same activity.
- Making a button a switch button removes its actions in every activity.
- Have the plugin suggest actions for an activity’s buttons: for each group of buttons, I choose a Home Assistant device or none, and take the suggestions I want. It is a one-time fill, not a link. A button that already does something keeps it, unless I choose otherwise.
- Buttons that already have a mapping are visibly marked on the image.
- A “listen” mode captures the next real event, so you don’t have to type event names.

### 3.4 Devices

- Pick devices from those already in Home Assistant, rather than defining them again.
- Use each device’s standard power on and off service for its type.
- Equipment that has no such entity, or needs its own power commands, gets one from Home Assistant’s Template switch helper. The plugin has no power override of its own.

### 3.5 Activity devices and actions

- Assign devices to an activity, from those already in Home Assistant.
- Put the devices in the order they are turned on.
- For each device in an activity, set how long it needs to get ready after the plugin turned it on.
- Changing the devices of the current activity turns nothing on or off until the next switch.
- Give the activity startup and shutdown actions. Both are optional.
- Set the input of one of the activity’s devices as a startup action, by choosing from the inputs it has (“Select input”, section 7).

## 4. Remote cards

- There is no separate run mode. The plugin is always active, and trigger events run their mapped actions whether or not any card is open.
- The setup panel configures activities, devices and button mappings (section 3).
- A remote card shows the image of one chosen remote and that remote’s current activity. Tapping a button on the image runs its mapped action, exactly as the matching physical button press (the trigger event) does.
- Hold a button on a remote card to use its Hold. It repeats if the remote definition says that this button does.
- Brief visual feedback on the button when it fires.
- Switch activity directly from a remote card.
- Make the remote on a remote card larger or smaller.
- My own buttons on a remote card show their icon, if they have one.
- Choose how the buttons on a remote card light up.

## 5. Mapping resolution

When a button fires, the plugin decides what to do from the button’s mapping and that remote’s current activity:

1. If the button is a switch button, start its switch, whatever the current activity, and also in Off.
2. Otherwise, in Off or during a switch, do nothing.
3. Otherwise, if the button is held and has a Hold action list for the current activity, or else a global one, run that.
4. Otherwise, if it has a Press action list for the current activity, or else a global one, run that.
5. Otherwise, do nothing.

So in Off only switch buttons work, which is how a physical button starts an activity.

A restart or reload of Home Assistant or the plugin never counts as a press, so it never runs an action.

## 6. Activity switching

Switching activity turns devices on and off and runs the activities’ shutdown and startup actions.

- Activities define the desired state. What state the devices were in before doesn’t matter.
- When an activity starts, every device assigned to it that is not already on is turned on, in the order I listed them; a device already on is not power cycled.
- Leaving an activity turns off its devices, whoever turned them on, except those that the next activity or another remote’s current activity needs.
- The last switch wins. A new switch interrupts the one in progress and skips what is left of it, except that shutdown actions always finish first.
- An interrupted activity’s shutdown actions run only if its startup actions had begun.
- I can switch at any time, even while a device is still starting. The device ends up on if the new activity needs it, and off if it doesn’t.
- Selecting the current activity starts it again, without its shutdown actions: devices that aren’t on are turned on, devices still on from the last activity are turned off, and the startup actions run. Selecting the activity that the remote is already switching to does nothing. Selecting the activity that the remote is leaving switches back to it.
- Selecting Off again turns off any devices that are still on from the last activity, even one that was interrupted.
- Help does the same as selecting the current activity again or, in Off, as selecting Off again. During a switch, it does nothing.
- Switching to Off ends the current activity in the same way, with nothing to start. It affects only its own remote, and there is no switch that ends the activities of several remotes.
- While a switch runs, the remote shows that it is switching, and the target activity becomes current when the switch ends.
- A remote shows as on as soon as an activity starts, and off only when the switch to Off has finished.
- Devices with no state feedback, such as IR-controlled equipment, work too: the plugin goes by the last command it sent. After a restart, those of the current activity are assumed to be on.

### 6.1 Order of changes

Shutdown actions run when an activity is exited, and startup actions when one is entered. Switching from activity A to B runs these steps in order:

1. A’s shutdown actions.
2. Devices that B needs are turned on, and devices that B doesn’t need are turned off.
3. The devices that B needs become ready.
4. B’s startup actions, so they can set inputs or volume on devices that are ready.

If a step fails, the switch continues with the remaining steps. Nothing is rolled back, and the failure is reported. A device that doesn’t respond can’t hold up a switch forever. Startup and shutdown actions are the user’s own and can take as long as they like.

Reloading, disabling or deleting the remote in Home Assistant cancels a running switch: the remaining steps don’t run, and the activity doesn’t change.

## 7. Actions

- Call any Home Assistant service, with parameters.
- Run a script or activate a scene.
- “Select input”, an action of the plugin’s own: selects an input on a media player, unless the media player reports that it is already set. If the input isn’t known or is only assumed, the command is sent. It works in any Home Assistant automation or script too.
- An action sequence (a macro): several actions run in order, with optional delays between them. Buttons, startup actions and shutdown actions can all use sequences. A sequence contains actions only; it cannot contain a switch.

## 8. Remote definitions

- Each remote definition consists of an image (SVG), a list of its buttons, each with an id, a name, a group and what it normally does when held, and their positions on the image. It can also name the area, such as a touchscreen, where a remote’s own buttons go.
- Buttons I added to a remote myself have no position on the image. They are shown with it, in the setup panel and on the remote card.
- One definition serves any number of remotes. A remote’s activities, mappings and bindings are stored separately from the definition.
- Adding a new remote model means adding a new definition, with no code changes.
- The first supported remote is the Logitech Harmony One. Its definition is built by hand during development.
- A simple way to define other remotes will be worked out later. Using external tools is acceptable.

## 9. State and platform

- Each remote is a Home Assistant device. Its current activity is exposed as an entity, so automations and dashboards can read and change it. It is kept through a restart, a crash or a power cut.
- Turning a remote on without naming an activity starts the last one used, even if it was interrupted, or else the first.
- Configuration is done through the Home Assistant UI, with no YAML required.
- Automations and scripts can press or hold a button on a remote, with the same result as the physical button.
- Automations can react to a button press or a change of activity on a remote.
- Installable through the Home Assistant Marketplace (the former HACS).

## 10. Explicitly not planned

- Dependence on other activity or remote integrations.
- Built-in knowledge of specific device brands: devices are turned on and off through their Home Assistant entities.
- A different action for double-pressing a button, or for letting go of it.
- Remembering per-activity state, such as the last volume, for now.
- Identifying raw IR signals. IR remotes use a separate integration such as HAIR to turn signals into triggers. Any source that produces a Home Assistant trigger works.
- Sharing one mapping between several remotes.
- Keeping track of which soft buttons a physical remote is showing. The plugin can’t see that, and a trigger already identifies the button.
- Device states finer than on and off, such as an input or a volume. The plugin doesn’t keep track of them. Use startup actions for those.
- Automatically correcting devices changed outside the plugin.

## 11. Future features

- Define a remote once: create a remote’s button list and trigger bindings from an existing Home Assistant device, such as a remote defined in HAIR, so it doesn’t have to be defined twice.
- Create a remote’s own buttons from HAIR triggers that match none of its buttons.
- **(proposed)** Copy a remote’s setup to another remote of the same model.

## 12. Open questions

- How will definitions for remotes other than the Harmony One be authored? Deferred until the first definition is built.
