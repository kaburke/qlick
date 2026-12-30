# Qlick

A Home Assistant integration that turns a physical remote into something you configure in Home Assistant: choose what counts as a press of each button (any Home Assistant trigger, for example a HAIR IR event), and what the button does. A button either runs actions (any Home Assistant action list), which can differ in each activity such as "Watch TV" or "Play Xbox", or switches to an activity.

Qlick uses only built-in Home Assistant features. It needs no other custom integration or add-on. HAIR is only one possible source of trigger events.

## Install

1. Install it, either way:
   - **Marketplace** (Settings, Marketplace): add this repository with "Add from link" or "Custom repositories" in its menu, then download Qlick. Updates are then offered there.
   - **By hand**: copy `custom_components/qlick` into your Home Assistant `config/custom_components/` folder.
2. Restart Home Assistant.
3. Settings, Devices & services, Add integration, Qlick. Choose the remote model and give the remote a name. Repeat for each physical remote. Each one is its own config entry and device.
4. Open **Qlick** in the sidebar (admin users only).

## Use

In the panel, choose a remote. It has three tabs:

- **Activities**: a list of the remote's activities, Off and Help. Open one to set the buttons that switch to it, the devices it turns on, and what it runs when it starts and ends.
- **Actions**: what each button runs, for the activity chosen in **Actions for**, or for **Global (except Off)**.
- **Triggers**: what counts as each button being pressed or held. It is the same in every activity. This is also where you add buttons of your own.

In the last two, choose a button on the image of the remote. How it looks says what is set, and what that means is beside the image. **Show list** shows the buttons in a list instead.

What you edit is not saved until you press Save. In the **Activities** tab, one Save covers everything about the open activity: its buttons, devices and actions. The activity is outlined while it has unsaved changes. In the other two, one Save covers the open button's Press and Hold: if one of them is refused, neither is saved. Adding, renaming, duplicating, reordering or deleting an activity happens at once, and so does adding, renaming or deleting a button. Whatever Home Assistant or Qlick refuses is reported next to it and stays unsaved. If a saved trigger or action stops being valid later (for example a deleted entity), the panel flags it (see "Problems shown in the panel") and the rest keeps working.

Actions run with these variables: `trigger` (from the trigger that fired), `qlick_remote`, `qlick_button`, `qlick_source`.

## Press and Hold

Every button has two parts, **Press** and **Hold**, each with triggers and actions of its own. So holding OK can open a menu, for example, while pressing it still selects.

You don't need to set anything for Hold. Holding a button runs the first of these that has actions:

1. Hold, in the current activity
2. Hold, global
3. Press, in the current activity
4. Press, global

Pressing a button never runs its Hold actions. A switch button does the same for both.

Its trigger decides whether a button is pressed or held, so what you need depends on your remote. Qlick doesn't measure how long you press. If the trigger for Press also fires when you hold the button, both run. [Importing triggers from HAIR](#importing-triggers-from-hair) can set both triggers for you.

A button is **missing a trigger** if it has none at all, or if its Press or its Hold has actions but no trigger. The panel gives it a dashed outline and says which one is missing.

## Suggested actions

To fill in an activity's buttons quickly, choose the activity in **Actions for** in the **Actions** tab, and press **Suggest actions**. For each group of buttons, such as Navigation or Playback, choose the Home Assistant device it controls, or leave it at None. The buttons in the group then have a list of what that device can do, and Qlick fills in what fits, such as "Turn up the volume" for Volume up. Correct any, or choose None, and save.

- The devices listed for a group are those with something for at least one of its buttons: a media player that supports it, a button entity with a matching name, or a `remote` entity whose commands Qlick knows. Qlick knows those of the **Android TV Remote** integration. The activity's own devices come first. The integration is shown after the name, to tell devices with the same name apart.
- A button that already does something in this activity, also through its global action, starts at **Keep existing**. Choose something else to replace it for this activity, or **None** to remove the action it has in this activity. If it also has a global action, that one runs again. Switch buttons can't be changed here.
- They are for pressing the button. What it does when you hold it stays as it is.
- They become ordinary actions, for this activity only. You can change or delete them like any other, and nothing links them to the device afterwards.

Check what you get: a button entity called "Play-Pause" is suggested for both Play and Pause, for example.

## Your own buttons

If your remote has buttons that Qlick doesn't list, such as the soft buttons on a touchscreen, add them with **New button** in the **Triggers** tab. They are listed under **Added buttons** and work like any other button. Each name can be used once per remote. You can rename or delete the buttons you added, with the **⋮** menu beside each one, but not the ones that come with the remote model. Drag one by its handle to change the order, which is also their order on the [remote card](#the-remote-card). Deleting a button deletes its triggers and what it does.

## Activities

Create activities in the **Activities** tab, and choose the buttons that start each one. A switch button does the same in every activity and in Off, and runs no actions. Making a button a switch button deletes its actions when you save, so the panel says so beside the button and asks before it saves.

Each activity in the list has a **⋮** menu to rename, duplicate or delete it. A duplicate has the same devices, "When it starts" and "When it ends" actions, and button actions, and you can change it without changing the original. No button switches to it until you choose one. Drag an activity by its handle to change the order. An activity can have an icon, and so can Off and Help. The buttons that switch to one of them have the same icon.

Any other button runs the action set for the current activity, or else its global one.

**A remote is in Off when no activity is running, and no actions run in Off.** Only switch buttons work then. So add at least one button to an activity, and one to Off to end the activity.

**If you update from 0.2.8 or earlier**, your buttons stop running their actions until you create an activity and start it. The settings themselves are kept.

**If you update from 0.3.0**, each remote starts in Off once. A button that switched in only one activity, or that had both a switch and actions, loses what it did, because that is no longer possible. The Home Assistant log names each one.

The last switch wins. If you press Off, or another activity, while a switch is running, what is left of it is skipped and the new one starts. Only the "When it ends" actions of the activity you leave always finish first. Pressing the button of an activity that is still starting changes nothing. Until a switch has finished, the remote's action buttons do nothing.

Pressing Off again, when the remote is already in Off, turns off any devices that are still on from the last activity.

### Starting an activity again, and Help

If something didn't work when an activity started, such as a TV that missed its command, press the activity's button again. That starts the activity again:

- Devices the activity needs that aren't on are turned on.
- Devices that are still on from the last activity are turned off.
- Qlick waits until the devices are ready, and runs the "When it starts" actions again. The "When it ends" actions don't run.

An automation that uses `remote.turn_on` with the current activity does the same. If an automation can run while its activity is already on, and shouldn't start it again, give it a condition on the `current_activity` attribute.

A **Help** button does this for whatever activity is on, so nobody has to remember which one it is. In Off, it does the same as pressing Off again. While a switch is running, it does nothing.

Choose the button in **Help**, below Off in the **Activities** tab. It works in every activity and in Off, and has no actions of its own. No button is chosen for you, not even the one labelled Help.

Qlick can only see what an entity knows. If an entity can't tell whether its device is on, the device is taken to be as Qlick last left it, so no command is sent to it. The same goes for any device in the first 30 seconds after Qlick turned it on or off (see [Devices](#devices)). After a restart of Home Assistant, Qlick no longer knows which devices were left over from the last activity, until the next switch.

### When an activity starts and ends

Each activity can have actions of its own for **When it starts** and **When it ends**. A switch always runs in this order:

1. The old activity's "When it ends" actions.
2. The devices the new activity needs are turned on, in the order you listed them, and the ones it doesn't need are turned off.
3. Qlick waits until the devices the new activity needs are ready.
4. The new activity's "When it starts" actions.

A step that fails is written to the Home Assistant log and the rest still runs. Nothing is undone. These actions can take as long as you like, but the switch only finishes when they do. If you interrupt an activity while it starts, its "When it ends" actions run only if its "When it starts" actions had begun. "When it ends" actions can't be interrupted. If they are stuck, reload the remote in Settings, Devices & services, Qlick: the steps that are left don't run, and the current activity doesn't change.

### Setting an input

Below the "When it starts" actions, **Add input change** adds a **Select input** step: choose one of the activity's media players and one of the inputs it lists. The step is named after them, such as "Set Amplifier to CD", and the name follows your changes unless you type your own. Some media players only list them while they are on.

Select input does nothing if the media player reports that it is already on that input. If the input isn't known, or the media player only assumes its state, the command is sent. It is an ordinary Home Assistant action (`qlick.select_input`), so you can use it for buttons, and in automations and scripts, too.

## Devices

Give each activity the devices it needs, in the **Activities** tab. A device is a Home Assistant entity that can be turned on and off, such as a media player, a remote or a switch.

- **Starting an activity** turns on its devices that aren't already on, in the order listed. Drag a device by its handle to change the order.
- **Leaving an activity** turns off the devices the next one doesn't need, also those that were already on before the activity started.
- **A device used by several remotes** is turned off only when no remote's current activity needs it.
- **A command that fails, or takes longer than 10 seconds,** is written to the Home Assistant log, and the switch carries on.
- **After Home Assistant restarts,** the current activity's devices are assumed to be on if their entities can't tell, so the next switch turns them off if they aren't needed.
- **Changing an activity's devices** turns nothing on or off until the next switch.

For each device, choose when it is **ready** after Qlick turned it on. The "When it starts" actions wait for that:

- **at once**, which is what a device starts with.
- **after a delay**, from 1 to 300000 milliseconds.

If a device still isn't on after its delay, Qlick turns it on once more and waits again. If that doesn't help either, Qlick writes it to the log and carries on. This only works if the entity knows the device's real state, and only with a delay longer than 30 seconds, for the reason below.

All devices are waited for at the same time, and a device that was already on and ready isn't waited for. If you switch while a device is still starting, it keeps the time it has left: an activity that needs it waits for that, and otherwise it is turned off once it is ready, because many devices ignore commands while they start. Switching to Off finishes only after that, but an activity doesn't wait for devices it doesn't need. A device you add to an activity starts with a copy of its setting in another activity of the same remote.

Many devices report their new state a few seconds late, so for 30 seconds after turning one on or off, Qlick assumes that it worked. After that, it goes by what the entity shows.

If an entity is unavailable, Qlick goes by what it last did. It also does that for an entity that only assumes its state, as most infrared ones do, until it has seen that entity show "off": some never show anything but "on". If you then use the device's own power button, Qlick doesn't know. That matters most for equipment with one power command for both on and off.

**Equipment without such an entity**, or that needs its own power commands: in Settings, Devices & services, Helpers, create a **Template** switch and give it your on and off actions. Leave its state empty if the equipment gives no feedback.

Each remote also has a `remote` entity, for dashboards and automations:

- `remote.turn_on` starts an activity, given by name or id in `activity`. With none given, it starts the last one used, even if it was interrupted, or else the first.
- `remote.turn_off` switches to Off, which ends the current activity.
- `remote.send_command` presses buttons, given by id (for example `vol_up`) in `command`, just like the physical buttons. With `hold_secs` above 0, it holds them, for their [Hold](#press-and-hold) actions. How long makes no difference.

The entity is on from the moment an activity starts, and off when the switch to Off has finished. Its `switching` attribute is true while a switch is running, and `current_activity` changes when the switch has finished.

The current activity is kept through a restart, a crash or a power cut.

## The remote card

The remote card puts a remote on a dashboard, to use like the real one. Edit the dashboard, press **Add card**, search for **Qlick remote** and choose the remote. If it isn't there right after installing or updating Qlick, reload the page.

- **Tap a button** to do what the button on the remote does. A tap just beside a button counts for it too.
- **Hold a button** for half a second to use its [Hold](#press-and-hold). A volume, channel, page or arrow button starts sooner, and repeats until you let go. Each repeat waits until the last one is done.
- **The line above the remote** shows the current activity, Off, or Switching… while a switch is running.
- **The magnifying glasses** make the remote smaller or larger. The size is remembered on the device you use.
- **Your own buttons** are on the remote's touchscreen, in the order they have in Qlick. If there are too many, the arrows beside it turn the pages. Without any, the touchscreen is left out. One that switches to an activity, Off or Help shows its icon, if you gave it one.

In the card's settings you choose how its buttons light up: the colour and the strength of the glow, and the look of your own buttons. With a lit edge they glow like the other buttons, and with a lit surface the strength sets how bright they are. Each card has its own settings.

To start an activity from the card, tap the button that switches to it. If the remote has no button to spare, add one of your own and choose it for the activity. It needs no trigger to work on the card.

Everyone who can open the dashboard can use the card, not only administrators.

## Importing triggers from HAIR

If HAIR is installed, an **Import triggers from HAIR** button appears in the **Triggers** tab. Name your HAIR triggers like Qlick's buttons ("Play", "Volume up", "5" or "Five"). Choose the HAIR remote and Qlick matches triggers to buttons by name. Buttons you added yourself are matched too. A button that already has a trigger starts at **Keep existing**; choose another trigger to replace what it has, or **None** to remove it. Correct any match, then import. Each import saves ordinary triggers, like any you set by hand. Qlick reads HAIR's entities from Home Assistant's registries and never changes anything in HAIR.

Beside each HAIR trigger, choose what the button responds to:

- **Press**: pressing it runs its actions once, as soon as HAIR hears it.
- **+ Repeat**: it also runs them again and again while you hold it. The volume, channel, page and arrow buttons start with this. Don't choose it for a switch button: holding that could start its activity again and again.
- **+ Hold**: holding it is separate, so it can run [other actions](#press-and-hold). OK starts with this. A press only counts when you let go, so it is a little slower than with the other two.

For a button that already has triggers, choose its HAIR trigger again to get the choice. **+ Repeat** and **+ Hold** need HAIR 1.6.0 or newer. With some remotes and receivers, HAIR only hears that a button was held when you let it go, so it can't repeat; HAIR's documentation describes a hold receiver for those.

These are the triggers that an import sets. You can change them in the **Triggers** tab:

| Choice | Press | Hold |
|---|---|---|
| Press | A state trigger on the HAIR trigger's `<name> - Signal` event entity | None |
| + Repeat | The same | "Button held" on its `<name> - Button` entity, with an interval of 50 milliseconds |
| + Hold | "Button pressed" on its `<name> - Button` entity | "Button held" on the same entity, without an interval |

Repeats run one after the other, so if an action takes longer than the interval, the rest still run after you let go. Then choose a longer interval.

## What counts as a press

A state trigger fires for any change of its entity. Qlick ignores the changes that are not presses: the entity appearing, becoming unavailable, coming back from unavailable (which is what restoring state after a restart or reload looks like), going to unknown, or being removed. Other kinds of trigger are not filtered.

## Problems shown in the panel

When something is wrong, the panel lists one line per button and category at the top, for example "Menu: missing entity in trigger", and the button's label in the Actions or Triggers tab turns red with a warning icon. Click a line to open that button. An activity's own actions are checked too, for example "Watch TV, when it starts: missing entity in action". The details are in the editor, so the lines only name the category:

| Line | Meaning |
|---|---|
| missing entity / device / area / floor / label in trigger or action | Home Assistant accepted the configuration, but something it refers to is not there. It is a warning: the button is still active, but it will not do what you meant. |
| bad trigger / bad action | Home Assistant refuses the saved configuration when Qlick starts, so it is not active. |
| bad Hold trigger, missing entity in Hold action, and so on | The same, for the button's Hold. |
| not on this remote | The button is not in the remote's definition file, so it is not active. |
| repeats while held, but it is an Activity button | The button is a switch button and has a "Button held" trigger with an interval, so holding it can start its activity again and again. Remove that trigger, or its interval. |

What Qlick checks is what Home Assistant itself reports that a trigger or action refers to (the same lists it uses for scripts), looked up in the state machine and the device, area, floor and label registries. An entity is missing when it has no state, which is the case when it is deleted or disabled; an entity that is unavailable still has a state and is not flagged. Templates are not checked.

**A button with no red label has had nothing found. It is not a promise that it works.** Qlick does not check, for example, a misspelled key, a service that does not exist, a trigger on the wrong entity, or whether a device accepts the command.

## Where things are stored

- That a remote exists (its model and name): Home Assistant's own config entries.
- Each remote's own buttons, activities with their devices and actions, triggers, actions and switches, and its current activity: `.storage/qlick`, keyed by the config entry id. Deleting a remote in Home Assistant deletes its section. Disabling a remote keeps it. An older Qlick cannot read this file once a newer one has updated it, so make a backup before you update if you might go back.

## Adding a remote model

Add a JSON file to `custom_components/qlick/remotes/` with `id`, `name`, `groups` and `buttons` (see `harmony_one.json`), then restart. Give a button that normally repeats while held, such as volume, `"repeats": true`. Give one that normally does something else when it is held, such as OK, `"holds": true`. An import starts from these, and the remote card repeats the first kind.

## Tests

`python -m pytest tests` (Python, with stand-ins for Home Assistant) and `node tests/test_panel.js`, `node tests/test_panel_image.js` and `node tests/test_card.js` (the panel and the remote card in headless Chromium with a fake backend and fake editors). None of them run inside a real Home Assistant.

## Status

Version 0.5.1 runs on Home Assistant 2026.12.3 with a Harmony One: installing and updating through the Marketplace, activities, switch buttons, actions for each activity, buttons of your own, keeping the current activity through a restart, turning devices on and off, two remotes that share a device, and using the `remote` entity to start and end an activity and to press buttons. Not yet verified there: the order and readiness of devices, an activity's own actions, Select input, and that a user who is not an administrator does not see the panel.
