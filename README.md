# Qlick

A Home Assistant integration that turns a physical remote into something you configure in Home Assistant: pick a remote, pick one of its buttons, choose what counts as a press (any Home Assistant trigger, for example a HAIR IR event), and choose what it does (any Home Assistant action list, or a switch to another activity). A button can do something different in each activity, such as "Watch TV" or "Play Xbox".

Qlick uses only built-in Home Assistant features. It needs no other custom integration or add-on. HAIR is only one possible source of trigger events.

## Install

1. Install it, either way:
   - **Marketplace** (Settings, Marketplace): add this repository with "Add from link" or "Custom repositories" in its menu, then download Qlick. Updates are then offered there.
   - **By hand**: copy `custom_components/qlick` into your Home Assistant `config/custom_components/` folder.
2. Restart Home Assistant.
3. Settings, Devices & services, Add integration, Qlick. Choose the remote model and give the remote a name. Repeat for each physical remote. Each one is its own config entry and device.
4. Open **Qlick** in the sidebar (admin users only).

## Use

In the panel, choose a remote, choose a button, then set:

- **Trigger**: what counts as that button being pressed.
- **Action**: what it does when pressed: run an action, or switch to an activity or to Off.

Nothing is saved until you press Save. A trigger or action Home Assistant refuses is reported next to its editor and nothing changes. If a saved trigger or action stops being valid later (for example a deleted entity), the panel flags it (see "Problems shown on the buttons") and the rest keeps working.

Actions run with these variables: `trigger` (from the trigger that fired), `qlick_remote`, `qlick_button`, `qlick_source`.

## Activities

Create a remote's activities with **New**, beside **Actions for** at the top of the panel. **Actions for** also chooses what you are editing: what a button does in one activity, or globally. A press does what the current activity has for the button, or else what is set globally.

**A remote is in Off when no activity is running, and no actions run in Off.** Only a button that switches to an activity, set globally, works then. So give at least one button such a switch, and one that switches to Off to end the activity.

**If you update from 0.2.8 or earlier**, your buttons stop running their actions until you create an activity and start it. The settings themselves are kept.

For now, switching only changes which actions the buttons run. It does not turn devices on or off yet.

Each remote also has a `remote` entity, for dashboards and automations:

- `remote.turn_on` starts an activity, given by name or id in `activity`. With none given, it starts the last one used, or else the first.
- `remote.turn_off` switches to Off, which ends the current activity.
- `remote.send_command` presses buttons, given by id (for example `vol_up`) in `command`, just like the physical buttons.

The current activity is restored after a restart.

## Importing triggers from HAIR

If HAIR is installed, an **Import triggers from HAIR** button appears beside the remote. Name your HAIR triggers like Qlick's buttons ("Play", "Volume up", "5" or "Five"). Choose the HAIR remote and Qlick matches triggers to buttons by name. Correct any match, then import. Each import binds a button to the HAIR trigger's `<name> - Signal` event entity with a plain state trigger, and saves it like any trigger you set by hand. Qlick reads HAIR's entities from Home Assistant's registries and never changes anything in HAIR.

## What counts as a press

A state trigger fires for any change of its entity. Qlick ignores the changes that are not presses: the entity appearing, becoming unavailable, coming back from unavailable (which is what restoring state after a restart or reload looks like), going to unknown, or being removed. Other kinds of trigger are not filtered.

## Problems shown on the buttons

When something is wrong, the panel lists one line per button and category at the top, for example "Menu: missing entity in trigger", and the button's "trigger" or "action" label turns red with a warning icon. Click a line to open that button. The details are in the editor, so the lines only name the category:

| Line | Meaning |
|---|---|
| missing entity / device / area / floor / label in trigger or action | Home Assistant accepted the configuration, but something it refers to is not there. It is a warning: the button is still active, but it will not do what you meant. |
| bad trigger / bad action | Home Assistant refuses the saved configuration when Qlick starts, so it is not active. |
| switches to an activity that was deleted | The button does nothing until you choose another activity or an action. |
| not on this remote | The button is not in the remote's definition file, so it is not active. |

What Qlick checks is what Home Assistant itself reports that a trigger or action refers to (the same lists it uses for scripts), looked up in the state machine and the device, area, floor and label registries. An entity is missing when it has no state, which is the case when it is deleted or disabled; an entity that is unavailable still has a state and is not flagged. Templates are not checked.

**A button with no red label has had nothing found. It is not a promise that it works.** Qlick does not check, for example, a misspelled key, a service that does not exist, a trigger on the wrong entity, or whether a device accepts the command.

## Where things are stored

- That a remote exists (its model and name): Home Assistant's own config entries.
- Each remote's activities, triggers and actions: `.storage/qlick`, keyed by the config entry id. Deleting a remote in Home Assistant deletes its section. Disabling a remote keeps it. An older Qlick cannot read this file once a newer one has updated it, so make a backup before you update if you might go back.

## Adding a remote model

Add a JSON file to `custom_components/qlick/remotes/` with `id`, `name`, `groups` and `buttons` (see `harmony_one.json`), then restart.

## Tests

`python -m pytest tests` (Python, with stand-ins for Home Assistant) and `node tests/test_panel.js` (the panel in headless Chromium with a fake backend and fake editors). Neither runs inside a real Home Assistant.

## Status

Version 0.2.8 installs from the Marketplace and runs on Home Assistant 2026.12.3. Activities are newer than that release and have not been tried on a full installation yet. Not yet verified on a real Home Assistant: updating through the Marketplace, two remotes at once, and that a user who is not an administrator does not see the panel.
