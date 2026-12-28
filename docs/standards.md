# Qlick: Standards

How we build any part of Qlick. A rule belongs here if it applies to something we haven’t built yet. What the parts are and how they depend on each other is in the [architecture](architecture.md), which also comes first if the two disagree.

## Panel

- Use Home Assistant’s own components, and keep its look and feel.
- Work the way Home Assistant does in the same situation, unless there is a reason not to.
- One Save for each thing being edited. It is always clear what that Save covers and whether anything is unsaved.
- Never drop unsaved changes without asking.
- Ask before deleting something the user made, at the moment it is deleted. Until then, show beside it what will happen.
- Show an error next to what caused it, and keep what the user entered.

## Code

- An object for something with state and a lifetime. A pure function for a transformation.
- Explain a limit, a workaround or a surprising choice in a comment beside it: why it is there, not only what it does.
- Warn about something that may be wrong. Refuse only what can’t work.
- A change to the shape of stored data comes with a migration and a test that loads the old shape.
- The version is written only in `manifest.json`.

## Documents

| Document | What it is for | What doesn’t belong in it |
| --- | --- | --- |
| [Feature list](feature-list.md) | What Qlick does and won’t do, as its user would describe it | How it is done. If we could change it and still have the same feature, leave it out. |
| [Architecture](architecture.md) | The parts, what each is responsible for, how they depend on each other, and why | Anything that could change without moving a responsibility or a dependency |
| [Backlog](backlog.md) | What is left to do, in order, and a record of what was done | Layout and mechanics |
| Standards | Rules for whatever we build next | Decisions about one particular thing |
| [README](../README.md) | Help for the person using Qlick | Anything only a developer needs |

- State each thing once, in the document it belongs to.
- Numbers such as time limits and defaults are in the code. The README mentions one only if a user would notice it.
