# Qlick: Backlog

Dec 21, 2026

A short technical spike and seven iterations take the plugin from a working, activity-aware remote to full home theatre control, and each iteration ends with something you can install and use. Section numbers refer to the Feature List.

## How we work

- Stories are in priority order, and we always build from the top.
- Each iteration ends with something installable that you try on your real setup.
- After each iteration we can reorder, add, drop or split the stories that haven’t started.
- A story that turns out too big gets split before we build it.
- We use only Home Assistant’s built-in features, with no third-party add-ons.
- Actions and triggers use Home Assistant’s own formats, so anything that works in a script or an automation works here.

## Iteration 0: Technical spike

A time-boxed experiment of a couple of sessions. It produces a short findings note, not features. We write a tiny test integration with a small card, you install it, and we see what Home Assistant does in your version. Where the developer docs already answer a question, the spike only confirms it. The spike has run, and the results are in the table below.

| # | Question | Why it matters | Result on Home Assistant 2026.12.3 |
| --- | --- | --- | --- |
| K1 | Can we build and run a script from an action list kept in our own storage, using Home Assistant’s script runner? | Mappings and activity actions depend on it. | Yes. Validate the stored list, build a `Script`, run it, and unload it when the mapping changes. It is not registered, so it is not in the scripts list. A stored `button.press` action ran. |
| K2 | Can we register triggers from stored trigger configurations, using Home Assistant’s trigger helper? | Button bindings depend on it. | Yes, with one extra step. The editor stores `trigger:`, so we first pass it through Home Assistant’s trigger schema, which turns it into the `platform` form the helper reads. A press of the real remote button then fired the trigger and ran the script. |
| K3 | Can Home Assistant’s action and trigger editors be embedded in our own card, saving to our storage? | Setup depends on it. | Yes. Both editors work in our card, including the target pickers. The card must hand each new value back to the editor, or edits don’t show. One open item: some labels in the target picker dialog were blank. |
| K4 | Can the integration serve its own card, so one install brings both? | Iteration 1 depends on it. | Yes. The card is served and loaded by the integration alone. |

## Iteration 1: Your physical remote runs actions

The plugin reacts to your remotes’ button events and runs the action you mapped to each button. You can add more than one remote from the start. Setup is a plain, list-based setup panel in Home Assistant’s sidebar, with Home Assistant’s own action and trigger editors inside it, and no image yet. Activities come in iteration 2, and the image in iteration 5 reuses the same editing panel.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S1 | I can install the plugin through the Home Assistant Marketplace and add it from the Home Assistant UI. | 9 | Done |
| S2 | My settings are saved in Home Assistant’s storage with a version number, so later updates can migrate them. | 9 | Done |
| S36 | I can add a remote from Home Assistant’s device settings by choosing a model and a name, and it appears as a device. I can rename or delete it there. | 3.2, 9 | Done |
| S37 | A Qlick entry in Home Assistant’s sidebar opens a setup panel, where I choose which remote to configure. | 3.2 | Done |
| S5 | The setup panel lists the remote’s buttons with ids and labels, and opens an editing panel for the button I select. | 8, 3.3 | Done |
| S6 | In that panel, I can bind a trigger to a button, choosing it with Home Assistant’s trigger editor. | 3.3 | Done |
| S7 | In that panel, I can give a button an action list, using Home Assistant’s action editor and script format, with several steps and delays, as a global mapping. | 3.3, 7 | Done |
| S10 | When a physical button fires on a remote, the plugin runs that button’s global mapping on that remote, else nothing. All presses go through one “button pressed” entry point that later cards reuse. | 5, 4 | Done |
| S11 | Mappings are checked when I save them, so errors show up at setup rather than on a button press. | 3.3 | Done |
| S42 | When HAIR is installed, I can import triggers from one of its remotes: Qlick proposes which HAIR trigger belongs to each button, I correct the matches, and the triggers are saved as ordinary bindings. It is a one-time fill, not a link. | new | Done |
| S43 | When a saved trigger or action isn’t working as set up, the setup panel flags it on its button and lists it by category: something it refers to is missing, Home Assistant refuses it, or the button isn’t on the remote. Clicking a line opens the button. A restart or reload never runs an action. | new | Done |

## Iteration 2: Your remote works by activity

Each remote has activities, and a button can do something different in each one.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S3 | In the setup panel, I can create, rename and delete activities for a remote. | 3.1 | Done |
| S4 | Each remote’s current activity is an entity I can change from automations and dashboards, and it is restored after a restart. | 9, 6 | Done |
| S39 | Automations and scripts can press a button on a remote. Came with the `remote` entity (S4), as `remote.send_command`. | 9 | Done |
| S8 | I can give the same button a different action in each activity, and a press runs the current activity’s action list, else the global one. In Off (no activity running), no actions run. | 3.3, 5 | Done |
| S9 | I can make any button a switch button, to an activity or to Off, instead of giving it actions. It does the same in every activity and in Off, and several buttons can switch to the same activity. Until iteration 3, a switch only sets the current activity. | 3.3, 5 | Done |
| S26 | Re-selecting the current activity does nothing. | 6 | Done |
| S44 | The setup panel has three tabs: Activities (with the buttons that switch to each), Actions and Triggers. | 3.2 | Done |
| S45 | After a crash or power cut, each remote comes back in the activity it was last switched to. | 9 | Done |
| S46 | I can add, rename and delete a remote’s own buttons, such as the soft buttons on a touchscreen, and use them like any other button. | 3.2 | Done |

## Iteration 3: Devices power on and off with the activity

Choosing an activity gets your equipment into the right state, without you touching a power button.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S20 | I can pick devices from Home Assistant, as entities that can be turned on and off, and assign them to activities. | 3.4, 3.5 | Done |
| S41 | Switching is atomic: switches on one remote run one at a time, in the order they were pressed, and the activity changes only when the switch ends. Until then, the remote’s action buttons do nothing. | 5, 6 | Done |
| S21 | Starting an activity turns on its devices that aren’t already on. | 6 | Done |
| S22 | Switching turns off devices the previous activity turned on and the new one doesn’t need. Shared devices stay on. | 6 | Done |
| S38 | A device used by several remotes is turned off only when no remote’s current activity needs it. | 6 | Done |
| S23 | Devices with no state feedback are tracked by dead reckoning, and the others use their entity’s state. | 6 | Done |
| S24 | After a Home Assistant restart, the restored activity’s devices are assumed to be on, so the next switch turns off the right ones. | 6 | Done |

## Iteration 4: Startup, shutdown and ordering

Switching activities can run your own actions before and after the device changes, in a defined order.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S29 | I can drag an activity’s devices into the order they are turned on. | 3.5, 6 | Done |
| S50 | For each device in an activity, I can choose when it is ready after being turned on: at once, when Home Assistant reports it is on, or after a delay in milliseconds. The startup actions wait for that. | 3.5, 6.1 | Done |
| S27 | Each activity can have startup and shutdown action lists, with several steps and delays of any length. | 3.5 | Done |
| S28 | Switching runs shutdown actions, then power off, then power on, then startup actions, and continues if one fails. Nothing is rolled back, and the failure is reported. | 6.1 | Done |
| S49 | A “Select input” action does nothing if the media player already reports that input. When I set up an activity, I can choose from its devices and their inputs. | 3.5, 7 | Done |
| S48 | Reloading, disabling or deleting a remote cancels a running switch instead of waiting for it. | 6.1 | Done |
| S51 | A new switch interrupts the one in progress. | 6 | Done |
| S52 | Leaving an activity turns off all its devices that nothing else needs, whoever turned them on. | 6 | Done |
| S53 | For each device in an activity, I only set a delay. This replaces the choices in S50. | 3.5 | Done |
| S54 | A device that didn’t come on is turned on once more before the startup actions run. | 6.1 | Done |
| S55 | In the Triggers and Actions tabs, I can always see what Save covers and whether anything is unsaved, the same way as in the Activities tab. | 3.2, 3.3 | Done |
| S56 | On a phone, choosing a button in the Triggers and Actions tabs opens it in place of the list, the same way as in the Activities tab. | 3.2, 3.3 | Done |

## Iteration 5: Setting up an activity is quick

A new activity takes a few choices instead of many edits, and “Help” gets devices into the right state when something goes wrong.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S58 | I can copy an activity, with its devices and actions, and change what differs. | 3.1 | Done |
| S32 | I can reorder activities. | 3.1 | Done |
| S33 | A Help button starts the current activity again, to put right what didn’t work. | 3.3, 6 | Done |
| S57 | Qlick suggests actions for the buttons of an activity. For each group of buttons I choose a device or leave it blank, I untick what I don’t want, and the rest are saved as ordinary actions. | 3.3 | Done |
| S60 | Choosing the current activity again starts it again, as Help does. | 6 | Done |
| S61 | Suggesting actions and importing triggers work the same way: by group, with a choice for every button. | 3.2, 3.3 | Done |
| S62 | When suggesting actions and importing triggers, I can see at a glance which choice belongs to which button and what will change, remove what a button has, and tell devices with the same name apart. | 3.2, 3.3 | Done |
| S63 | When I import triggers, I can have buttons such as volume repeat while I hold them. The import isn’t tied to HAIR, so another source can be added. | 3.2 | Done |

## Iteration 6: The Harmony One on screen

You see your remote as an image, set it up by clicking buttons, and tap the image to trigger actions.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S13 | The Harmony One has an image and a list of button positions, built by hand. | 8 | Done |
| S14 | A remote card shows the image and the current activity, or “Switching...” during a switch, and tapping a button runs its mapped action. | 4 | Done |
| S15 | The setup panel lets me click a button on the image and edit its trigger, action and scope. | 3.2, 3.3 | Done |
| S17 | Buttons that have a mapping are marked on the image. | 3.3 | Done |
| S18 | I can switch activity from the remote card. | 4 | Done |
| S59 | I can give each activity an icon. | 3.1 | Done |
| S19 | A button briefly shows feedback when it fires. | 4 | Done |
| S64 | I can reorder a remote’s own buttons. | 3.2 | Done |
| S65 | I can switch between the image and the list of buttons in the setup panel. | 3.2 | Done |
| S66 | My own buttons are on the remote card, in the order I gave them. | 4, 8 | Done |
| S67 | I can use the remote card comfortably on a phone, and make the remote larger or smaller. | 4 | Done |
| S68 | I can hold a button such as volume on the remote card, and it repeats. | 4 | Done |
| S69 | I can give Off and Help an icon, as I can an activity. | 3.1 | Done |
| S70 | My own buttons on the remote card look illuminated, and show their icon if they have one. A button has the icon of the activity it switches to, or of Off or Help. | 3.1, 4 | Done |
| S71 | I can choose how the buttons on a remote card light up. | 4 | Done |

## Iteration 7: Holding a button does something else

Holding a button can run other actions than pressing it, without using up another button.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S72 | I can give a button other actions for holding it, in one activity or globally. Without them, holding does the same as pressing. | 3.3, 5 | Done |
| S73 | I can see which buttons lack a trigger that they need, for Press or for Hold. | 3.3 | Done |
| S74 | When I import triggers, I can choose for each button whether it repeats or has a Hold of its own. | 3.2 | Done |
| S75 | I can hold a button on the remote card, with the same result as on the physical remote. | 4 | Done |
| S76 | Automations and scripts can hold a button on a remote. | 9 | Done |
| S77 | Help also puts right a device whose entity only assumes its state, once that entity has shown that it keeps track. | 6 | Done |

## Iteration 8: Closer to the equipment

Suggestions reach more of a device, and the image looks more like the real remote.

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S78 | Suggested actions include the commands of a `remote` entity, for integrations whose commands Qlick knows. The first is Android TV Remote. | 3.3 | Needs testing |
| S79 | On the image, I can tell volume from channel, and keys that are one piece on the real remote look like one. | 8 | Needs testing |

## Later, not yet scheduled

| # | Story | Feature List | Status |
| --- | --- | --- | --- |
| S16 | A “listen” mode captures the next real event or state change and fills in the trigger when I map a button. | 3.3 | Not started |
| S34 | I can define remotes other than the Harmony One, with a simple way to author them. | 8 | Not started |
| S35 | I can create a remote from an existing Home Assistant device, such as a remote defined in HAIR, so its buttons and triggers are filled in and I don’t define it twice. | 11 | Not started |
| S47 | The HAIR import can create a button for a HAIR trigger that matches none of the remote’s buttons, with that trigger already set. | 11 | Not started |
| S40 | (proposed) I can copy a remote’s setup to another remote of the same model. | 11 | Not started |
| S12 | The plugin fires events for button presses and activity changes, each naming its remote, which I can use in my own automations and see in Developer Tools. Open: one `event` entity with all button types, or one per button. | 9 | Not started |
