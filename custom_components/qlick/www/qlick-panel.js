/* Qlick setup panel.
 * Plain JavaScript, no build step. A page in Home Assistant's sidebar: choose a
 * remote, then one of three tabs. Activities: a list of what the remote can switch to,
 * and everything about the one that is open: the buttons that do it, the devices it
 * needs, and what runs when it starts and ends. Actions: what each button does, in one
 * activity or globally. Triggers: what counts as pressing and as holding a button, which is
 * the same in every activity, and the buttons you add to the remote yourself. In these two,
 * you choose a button on the image of the remote (qlick-remote-view.js), or in a list, and
 * it has a part for Press and one for Hold. The trigger and action editors are Home
 * Assistant's own (ha-selector). What you edit is a draft until you press Save. In the
 * Activities tab, one Save covers everything about the open activity. In the others, it
 * covers the open button's triggers or its actions, for Press and Hold. The bar around Save
 * says which.
 */

// With the version of this script, so that the two always fit together (see there).
const remoteView = import(`./qlick-remote-view.js${new URL(import.meta.url).search}`);
remoteView.catch(() => {}); // _loadImage says so

const TAG = "qlick-panel";
const GLOBAL = "global"; // the scope used when the current activity has nothing for a button
const GLOBAL_NAME = "Global (except Off)";
// The target of a Help button, where another switch button has an activity id or null (Off).
const HELP = "@current";
const HELP_TEXT = `Help starts the current activity again: it turns on what isn't on, turns off what isn't needed, and runs the "When it starts" actions again. In Off, it turns off what is still on.`;
// What you can do with a button. Each has its own triggers and actions (GESTURES in const.py).
const GESTURES = { press: "Press", hold: "Hold" };
// What an imported button can respond to (Choice in trigger_import.py): in short, and in full.
const CHOICES = { press: ["Press", "Press"], repeat: ["+ Repeat", "Press, repeating while held"], hold: ["+ Hold", "Press, and a separate hold"] };
const TABS = [["activities", "Activities"], ["actions", "Actions"], ["triggers", "Triggers"]];
// The kinds of entity an activity can turn on and off.
const DEVICE_DOMAINS = ["media_player", "remote", "switch", "input_boolean", "light", "fan", "climate", "humidifier"];
// When a device is ready after Qlick turned it on. A number of milliseconds is "delay".
const READY = { at_once: "At once", delay: "After a delay" };
// The two action lists of an activity.
const PHASES = { startup: "When it starts", shutdown: "When it ends" };
// What one Save covers: the parts of an activity. Off and Help have only their icon and buttons.
const PARTS = ["icon", "buttons", "devices", ...Object.keys(PHASES)];
const FIRST_DELAY = 5000; // ms; what a delay starts from when you choose it
const LAST_REMOTE_KEY = "qlick.lastRemote";
const BUTTON_VIEW_KEY = "qlick.buttonView"; // "image" or "list"
const NO_ICON = "mdi:play-circle"; // what is shown for an activity, Off or Help without an icon
const ASIDE = { width: 200, gap: 16 }; // px; the least room for what is beside the image
// What the image shows, by tab: [mark, words]. See markKey in qlick-remote-view.js.
const PROBLEM = [{ state: "bad" }, "Problem"];
const UNSAVED = [{ unsaved: true }, "Unsaved changes"];
const LEGEND = {
  actions: [[{ state: "set" }, "Action set"], [{ state: "global" }, "Runs its global action"], [{}, "Nothing set"],
    [{ state: "switch", icon: NO_ICON }, "Switches to an activity, Off or Help"], [{ untriggered: true }, "Missing a trigger"], PROBLEM, UNSAVED],
  triggers: [[{}, "Trigger set"], [{ untriggered: true }, "Missing a trigger"], PROBLEM, UNSAVED],
};

const STYLE = `
  :host { display: block; min-height: 100%; background: var(--primary-background-color); color: var(--primary-text-color); }
  header {
    display: flex; align-items: center; gap: 12px; padding: 0 16px; height: 56px; box-sizing: border-box;
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, var(--text-primary-color, #fff));
  }
  header h1 { margin: 0; font-size: 1.25em; font-weight: 400; }
  main { padding: 16px; max-width: 1200px; margin: 0 auto; box-sizing: border-box; }
  h3 { margin: 0 0 8px; font-size: 1em; font-weight: 500; }
  h4 { margin: 12px 0 4px; font-size: 0.8em; font-weight: 500; text-transform: uppercase;
       letter-spacing: 0.04em; color: var(--secondary-text-color); }
  .note { color: var(--secondary-text-color); font-size: 0.9em; }
  .pick { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 16px; }
  .pick label { font-weight: 500; }
  /* The same height in the Actions and Triggers tabs, so that what is below stays in place. */
  .bar > :is(button, select) { box-sizing: border-box; height: 33px; }
  select, input {
    font: inherit; padding: 6px 8px; border-radius: 8px; min-width: 200px;
    border: 1px solid var(--divider-color); background: var(--card-background-color);
    color: var(--primary-text-color);
  }
  .tabs { display: flex; gap: 4px; margin-bottom: 16px; border-bottom: 1px solid var(--divider-color); }
  .tabs button { background: none; color: var(--secondary-text-color); border-radius: 0; padding: 8px 16px;
    border-bottom: 2px solid transparent; margin-bottom: -1px; }
  .tabs button[aria-selected="true"] { color: var(--primary-color); border-bottom-color: var(--primary-color); font-weight: 500; }
  .swbtn { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 3px 4px 3px 10px; border-radius: 8px;
    background: color-mix(in srgb, var(--primary-color) 20%, transparent); }
  .swbtn .remove { background: none; color: inherit; padding: 0 6px; font-size: 1.1em; line-height: 1.2; }
  .split { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 16px; align-items: start; }
  .back { display: none; margin-bottom: 12px; }
  :host([narrow]) .split { grid-template-columns: minmax(0, 1fr); }
  /* A list and what is open beside it each scroll by themselves, so that both stay in view, and
     so does Save. They end where the window ends (_fitLists), but are never too low to use. */
  :host(:not([narrow])) :is(.alist, .buttons, .detail, .editor) { position: sticky; top: 16px; align-self: start; box-sizing: border-box; overflow-y: auto;
    max-height: max(240px, calc(100vh - var(--list-top, 0px) - 16px)); }
  /* A narrow screen shows the list, or what was chosen in it. */
  :host([narrow][detail]) :is(.alist, .buttons, .listonly, .import), :host([narrow]:not([detail])) :is(.detail, .editor) { display: none; }
  :host([narrow]) .back { display: inline-block; }
  .aitem { display: flex; align-items: center; margin-bottom: 8px; border: 1px solid var(--divider-color); border-radius: 8px; }
  .aitem .open { flex: 1; display: flex; align-items: center; gap: 12px; min-width: 0; padding: 8px 12px; text-align: start; background: none; color: inherit; overflow-wrap: anywhere; }
  .aitem .naming { flex: 1; min-width: 0; margin: 0; padding: 8px 12px; }
  .alist .naming { margin-bottom: 8px; }
  .item .more { margin: -4px 0; } /* as high as the buttons without a menu */
  .more { flex: none; --ha-icon-button-size: 36px; color: var(--secondary-text-color); }
  .aitem.sel { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  /* The highlight says what is open beside the list. On a narrow screen nothing is. */
  :host([narrow]) :is(.aitem, .item).sel { border-color: var(--divider-color); background: none; }
  .aitem .open ha-icon { flex: none; color: var(--secondary-text-color); }
  .aitem .name { display: block; font-weight: 500; }
  .aitem .note { display: block; }
  .aitem.bad .name { color: var(--error-color, #db4437); }
  .detail > h3 { margin: 0; font-size: 1.25em; overflow-wrap: anywhere; }
  .naming { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .naming input { flex: 1; min-width: 120px; }
  .part { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--divider-color); }
  .part h4 { margin: 0 0 8px; }
  .part .step { margin: 12px 0 8px; }
  .gesture { margin-top: 16px; }
  .gesture h4 { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 2px; font-size: 1.15em;
    text-transform: none; letter-spacing: 0; color: var(--primary-text-color); }
  .gesture ha-selector { display: block; margin-top: 8px; }
  .editor :is(h3, h4) .chip { font-weight: 400; }
  button.link { background: none; color: var(--primary-color); padding: 0; }
  .sw { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
  .dev { display: grid; grid-template-columns: 24px minmax(0, 1fr) 200px 136px 56px; gap: 8px; align-items: start; margin-bottom: 8px; }
  .handle { cursor: grab; color: var(--secondary-text-color); }
  .dev .handle { margin-top: 16px; }
  .aitem .handle { flex: none; margin-inline: 8px -4px; }
  .item .handle { flex: none; margin: 6px 2px 0 -2px; } /* level with the menu, which takes 36px */
  .buttonshead { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
  .buttonshead h3 { flex: 1; margin: 0; }
  /* The image, and what is not on it: beside it if there is room, or else below. */
  .imagebox { display: flex; flex-wrap: wrap; justify-content: center; gap: ${ASIDE.gap}px; }
  .imagebox .remoteview { flex: none; }
  .aside { flex: 1; min-width: ${ASIDE.width}px; }
  .aside h4:first-child { margin-top: 0; }
  .legend { display: grid; gap: 4px; font-size: 0.9em; color: var(--secondary-text-color); }
  .legend > span { display: flex; align-items: center; gap: 6px; }
  .legend .sample { flex: none; }
  .iconpart { max-width: 320px; margin-top: 12px; }
  .dev .seconds { margin-top: 19px; overflow-wrap: anywhere; }
  .dev:not(.delayed) .ms, .dev:not(.delayed) .seconds { visibility: hidden; }
  :host([narrow]) .dev { grid-template-columns: 24px 140px minmax(0, 1fr); margin-bottom: 16px; }
  :host([narrow]) .dev .picker, :host([narrow]) .dev .when { grid-column: 2 / -1; }
  :host([narrow]) .dev .ms { grid-column: 2; }
  :host([narrow]) .dev:not(.delayed) .ms, :host([narrow]) .dev:not(.delayed) .seconds { display: none; }
  .inputform { margin-top: 8px; padding: 12px; border: 1px solid var(--divider-color); border-radius: 8px; }
  .inputform ha-select { flex: 1; min-width: 140px; max-width: 260px; }
  .addinput { margin-top: 8px; }
  .card.dirty { border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
  .savebar { position: sticky; bottom: 0; z-index: 1; display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
    margin: 20px -16px -16px; padding: 12px 16px; border-top: 1px solid var(--divider-color); border-radius: 0 0 11px 11px;
    background: var(--card-background-color); }
  /* In a card that scrolls, 0 is above its padding. */
  :host(:not([narrow])) :is(.detail, .editor) .savebar { bottom: -16px; }
  .card.dirty .savebar { border-top-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, var(--card-background-color)); }
  .savebar .what { flex: 1; min-width: 140px; overflow-wrap: anywhere; }
  :host([narrow]) .savebar .what { flex-basis: 100%; }
  .phasebox { padding-bottom: 8px; }
  .phasebox .row { margin: 8px 0; }
  .card { background: var(--card-background-color); border-radius: 12px; padding: 16px;
          box-shadow: var(--ha-card-box-shadow, none); border: 1px solid var(--divider-color); }
  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
  :host([narrow]) .grid { grid-template-columns: minmax(0, 1fr); }
  section { min-width: 0; }
  .item {
    display: flex; align-items: center; gap: 6px; padding: 4px 8px; margin-bottom: 4px;
    border: 1px solid var(--divider-color); border-radius: 8px; cursor: pointer;
  }
  .item.sel { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  /* The labels go below the name if they don't fit beside it. The handle and the menu stay at
     the first line. */
  .item .words { flex: 1; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; min-width: 0; }
  .item .name { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
  .item .labels { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; min-width: 0; }
  .item .labels .chip { white-space: normal; overflow-wrap: anywhere; }
  .item :is(.handle, .more) { align-self: flex-start; }
  .item:has(.more) .words { box-sizing: border-box; min-height: 36px; padding-block: 8px; }
  .chip {
    font-size: 0.75em; padding: 1px 6px; border-radius: 10px; white-space: nowrap;
    background: var(--secondary-background-color); color: var(--secondary-text-color);
  }
  .chip.bad { background: color-mix(in srgb, var(--error-color, #db4437) 18%, transparent); color: var(--error-color, #db4437);
    display: inline-flex; align-items: center; gap: 2px; font-weight: 500; }
  .chip.bad ha-icon { --mdc-icon-size: 14px; width: 14px; height: 14px; }
  .chip.shared { background: none; border: 1px dashed var(--divider-color); }
  .chip.bound { background: color-mix(in srgb, var(--primary-color) 20%, transparent); color: var(--primary-text-color); }
  button {
    background: var(--primary-color); color: var(--text-primary-color, #fff);
    border: none; border-radius: 8px; padding: 6px 14px; font: inherit; cursor: pointer;
  }
  button.secondary { background: var(--secondary-background-color); color: var(--primary-text-color); }
  button:disabled { opacity: 0.5; cursor: default; }
  .row { display: flex; gap: 8px; margin-top: 16px; align-items: center; flex-wrap: wrap; }
  .error { color: var(--error-color, #db4437); font-size: 0.9em; margin-top: 6px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .banner.link { cursor: pointer; }
  .banner.link:hover, .banner.link:focus-visible { background: var(--secondary-background-color); outline: none; }
  .banner { margin-bottom: 12px; padding: 8px 12px; border-radius: 8px;
    border: 1px solid var(--error-color, #db4437); font-size: 0.9em; overflow-wrap: anywhere; }
  .empty { padding: 24px 0; }
  a { color: var(--primary-color); }
  .import { margin-bottom: 16px; }
  /* Buttons and what to fill in for each one: a box for each group, in two columns if there
     is room (see _fillColumns). */
  .fcols { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr)); gap: 12px; align-items: start; margin-top: 12px; }
  .fcol { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .fgroup { padding-bottom: 6px; border: 1px solid var(--divider-color); border-radius: 12px; }
  .frow, .fhead { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 8px; align-items: center;
    box-sizing: border-box; min-height: 40px; padding: 3px 12px; }
  .fgroup .fhead { min-height: 48px; margin-bottom: 6px; border-bottom: 1px solid var(--divider-color); }
  .fhead h4 { margin: 0; }
  .fhead.source { max-width: 480px; margin-top: 8px; }
  .frow.change select { border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
  :is(.frow, .fhead) > span { overflow-wrap: anywhere; }
  :is(.frow, .fhead) select { min-width: 0; width: 100%; box-sizing: border-box; }
  /* Outside the border, which says whether the row changes something. */
  :is(.frow, .fhead) select:focus-visible { outline: 1px solid var(--secondary-text-color); outline-offset: 3px; }
  .frow .error { margin: 0; grid-column: 1 / -1; }
  /* What a button responds to is beside its dropdown, or below if a column is narrow. */
  .fgroup { container-type: inline-size; }
  .frow.sided { grid-template-columns: minmax(0, 2fr) minmax(0, 3fr) 192px; }
  .side { display: flex; justify-content: flex-end; }
  .side:empty { display: none; }
  .side .why { flex: 1; font-size: 0.85em; line-height: 1.25; }
  .seg { display: flex; height: 31px; border: 1px solid var(--divider-color); border-radius: 8px; overflow: hidden; }
  .seg label { position: relative; display: flex; cursor: pointer; }
  .seg label + label { border-inline-start: 1px solid var(--divider-color); }
  .seg input { position: absolute; inset: 0; width: 100%; height: 100%; min-width: 0; margin: 0; opacity: 0; cursor: pointer; }
  .seg span { display: flex; align-items: center; padding: 0 9px; font-size: 13px; white-space: nowrap; color: var(--secondary-text-color); }
  .seg label:hover span { color: var(--primary-text-color); }
  .seg input:checked + span { background: var(--primary-color); color: var(--text-primary-color, #fff); font-weight: 500; }
  .seg:has(:focus-visible) { outline: 1px solid var(--secondary-text-color); outline-offset: 3px; }
  @container (max-width: 479px) {
    .frow.sided { grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); }
    .frow.sided .side { grid-column: 1 / -1; margin-bottom: 8px; }
    .seg { height: 36px; }
    .seg span { padding: 0 14px; }
  }
  [hidden] { display: none !important; }
`;

const h = (tag, props = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) {
    if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
};

const same = (a, b) => JSON.stringify(a ?? []) === JSON.stringify(b ?? []);
// What is chosen for a button to remove what it has. "" is to leave it as it is.
const REMOVE = "@remove";
const moved = (list, from, to) => {
  const out = [...list];
  out.splice(to, 0, ...out.splice(from, 1));
  return out;
};
const copy = (v) => JSON.parse(JSON.stringify(v ?? []));
// Something for each gesture: {press: ..., hold: ...}.
const perGesture = (make) => Object.fromEntries(Object.keys(GESTURES).map((gesture) => [gesture, make(gesture)]));

const remember = (key, value) => {
  try {
    window.localStorage.setItem(key, value);
  } catch (_) {
    /* storage can be unavailable; remembering is only a convenience */
  }
};
const recall = (key) => {
  try {
    return window.localStorage.getItem(key);
  } catch (_) {
    return null;
  }
};

class QlickPanel extends HTMLElement {
  constructor() {
    super();
    this._root = this.attachShadow({ mode: "open" });
    this._remotes = [];
    this._remoteId = null;
    this._cfg = null;
    this._button = null;
    // The open button's triggers or actions, whichever the open tab is about, by gesture.
    this._draft = perGesture(() => []);
    this._saved = perGesture(() => []);
    this._errors = perGesture(() => "");
    this._refused = false; // whether the last Save was, and nothing was edited since
    this._general = ""; // the error at the top of the page
    this._status = "";
    this._busy = false;
    this._built = false;
    this._narrow = false;
    this._source = [];
    this._imp = null;
    this._sug = null; // the suggested actions, while their box is shown: see _toggleSuggest
    this._tab = "activities";
    this._scope = GLOBAL;
    this._naming = null;
    this._activityId = null; // the activity that is open in the Activities tab; null is Off, and HELP is Help
    this._detail = false; // on a narrow screen: whether it is shown instead of the list
    this._edit = null; // the open activity while it is edited: see _openActivity
    this._input = null; // the "Add input change" form, while it is shown
    this._image = null; // the image of the open remote: see _loadImage
    this._asList = recall(BUTTON_VIEW_KEY) === "list"; // whether the buttons are shown as a list
    this._devRows = new Map(); // its device rows, by entity id, kept so that they don't lose focus
    this._onResize = () => this._fitImage();
  }

  connectedCallback() {
    window.addEventListener("resize", this._onResize);
  }

  disconnectedCallback() {
    window.removeEventListener("resize", this._onResize);
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) {
      this._built = true;
      this._build();
    }
    const kept = [...Object.values(this._parts || {}).flatMap((parts) => Object.values(parts).map((part) => part.editor)), this._iconSel, this._loader, this._menu,
      ...Object.values(this._phaseSels || {}), ...[...this._devRows.values()].map((row) => row.ms)];
    for (const el of kept) if (el) el.hass = hass;
  }

  set narrow(value) {
    this._narrow = value;
    this.toggleAttribute("narrow", !!value);
    if (this._menu) this._menu.narrow = value;
    this._markImage();
    this._fitImage();
  }

  set route(value) {
    this._route = value;
  }

  set panel(value) {
    this._panel = value;
  }

  // -- state helpers ---------------------------------------------------------

  _dirty() {
    return this._buttonDirty() || this._activityDirty();
  }

  // Whether the open activity has unsaved changes, or one part of it has.
  _activityDirty(part) {
    if (!this._edit) return false;
    return (part ? [part] : PARTS).some((p) => !same(this._edit.draft[p], this._edit.saved[p]));
  }

  // Whether the open button has unsaved changes, or one gesture of it has.
  _buttonDirty(gesture) {
    return (gesture ? [gesture] : Object.keys(GESTURES)).some((g) => !same(this._draft[g], this._saved[g]));
  }

  _buttonDef() {
    return (this._cfg?.remote?.buttons || []).find((b) => b.id === this._button);
  }

  _errorText(err) {
    return err?.message || err?.code || JSON.stringify(err);
  }

  // Ask with Home Assistant's own dialog. The page goes on while it is open, so whoever asks
  // waits for the answer, and then looks again at what may have changed. A second question
  // meanwhile, such as from a double click, counts as a no.
  async _ask({ title, text, yes, no, destructive = false }) {
    if (this._asking) return false;
    this._asking = true;
    try {
      const { showConfirmationDialog } = await this._cardHelpers();
      return !!(await showConfirmationDialog(this, { title, text, confirmText: yes, dismissText: no, destructive }));
    } catch (err) {
      console.warn("Qlick: could not open Home Assistant's dialog", err);
      return window.confirm(`${title}\n\n${text}`);
    } finally {
      this._asking = false;
    }
  }

  // Say that something is done, for a few seconds, as Home Assistant does.
  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  async _canLeave() {
    return !this._dirty() || this._ask({ title: "Unsaved changes", text: "If you leave, your changes are lost.", yes: "Leave", no: "Stay" });
  }

  // -- building --------------------------------------------------------------

  async _build() {
    this._root.innerHTML = "";
    this._root.append(h("style", {}, STYLE));
    this._els = {
      menuHold: h("span"),
      select: h("select", { onChange: () => this._onPickRemote() }),
      model: h("span", { class: "note" }),
      pick: h("div", { class: "pick", hidden: true }),
      tabs: h("div", { class: "tabs", role: "tablist", hidden: true },
        TABS.map(([id, name]) => h("button", { role: "tab", "data-tab": id, onClick: () => this._goTo({ tab: id }) }, name))),
      acts: h("div", { class: "acts split", hidden: true }),
      bar: h("div", { class: "pick bar", hidden: true }),
      empty: h("div", { class: "empty", hidden: true }),
      importBtn: h("button", { class: "secondary importbtn", hidden: true, onClick: () => this._toggleImport() }, "Import triggers from HAIR"),
      imp: h("div", { class: "card import", hidden: true }),
      sug: h("div", { class: "card import suggest", hidden: true }),
      banner: h("div", { class: "banner", hidden: true }),
      problems: h("div"),
      content: h("div", { hidden: true }),
      bhead: h("h3", {}, "Buttons"),
      viewBtn: h("button", { class: "secondary viewbtn", onClick: () => this._switchView() }),
      bnote: h("div", { class: "note", hidden: true }),
      blist: h("div"),
      ename: h("span", { class: "name" }, "Editor"),
      echip: h("span"),
      emsg: h("div", { class: "note" }, "Choose a button to set what it does."),
      eform: h("div", { hidden: true }),
      actHead: h("h4"),
      actNote: h("div", { class: "note" }, "They run in any activity that has no actions of its own for this button."),
      triggers: h("div", { class: "triggerbox" }),
      actions: h("div", { class: "actionbox" }),
      switchNote: h("div", { class: "switches" }),
      saveBar: this._makeSaveBar("button", () => this._save(), () => this._revert()),
    };
    const e = this._els;
    e.empty.append(
      h("p", {}, "No remotes are set up yet."),
      h(
        "p",
        { class: "note" },
        "Add one in ",
        h("a", { href: "/config/integrations/integration/qlick" }, "Settings, Devices & services, Qlick"),
        ", then come back here."
      )
    );
    e.pick.append(h("label", { for: "remote" }, "Remote"), e.select, e.model);
    e.select.id = "remote";
    e.actions.append(e.actHead, e.actNote);
    e.eform.append(e.triggers, e.actions, e.switchNote, e.saveBar);
    e.content.append(
      h(
        "div",
        { class: "grid" },
        h("section", { class: "card buttons" }, h("div", { class: "buttonshead" }, e.bhead, e.viewBtn), e.bnote, e.blist),
        h("section", { class: "card editor" }, this._backButton("All buttons"), h("h3", {}, e.ename, " ", e.echip), e.emsg, e.eform)
      )
    );
    this._root.append(
      h("header", {}, e.menuHold, h("h1", {}, "Qlick")),
      h("main", {}, e.banner, e.pick, e.tabs, e.empty, e.problems, e.acts, e.bar, e.imp, e.sug, e.content)
    );
    const above = new ResizeObserver(() => this._fitLists());
    for (const el of [e.banner, e.pick, e.tabs, e.problems, e.bar, e.imp, e.sug]) above.observe(el);
    new ResizeObserver(() => this._fitImage()).observe(e.blist);
    this._addMenuButton();
    await this._ensureEditors();
    this._cardHelpers().catch(() => {}); // so that the first question opens at once
    this._parts = { triggers: this._makeParts({ trigger: {} }), actions: this._makeParts({ action: {} }) };
    for (const [kind, parts] of Object.entries(this._parts)) e[kind].append(...Object.values(parts).map((part) => part.el));
    this._makeActivityEditors();
    await this._loadRemotes();
  }

  // The sidebar button that opens Home Assistant's menu on a narrow screen.
  _addMenuButton() {
    if (!customElements.get("ha-menu-button")) return;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this._els.menuHold.append(this._menu);
  }

  // Make sure Home Assistant has loaded the editors we embed. A custom panel does not
  // get them for free, so try the ways Home Assistant itself loads them.
  // Home Assistant loads the text of its editors per page. A full reload of this page
  // would otherwise leave them without labels, so ask for what they use.
  async _loadEditorText() {
    const hass = this._hass;
    const calls = [
      () => hass.loadFragmentTranslation?.("config"),
      () => hass.loadBackendTranslation?.("triggers"),
      () => hass.loadBackendTranslation?.("conditions"),
      () => hass.loadBackendTranslation?.("services"),
      () => hass.loadBackendTranslation?.("selector"),
    ];
    await Promise.allSettled(calls.map((call) => Promise.resolve().then(call)));
  }

  // Load one of Home Assistant's own pages, for what comes with it.
  async _loadPage(component_name) {
    const resolver = document.createElement("partial-panel-resolver");
    const routes = resolver._getRoutes?.([{ component_name, url_path: "qlick-preload" }]);
    await routes?.routes?.["qlick-preload"]?.load?.();
  }

  // What Home Assistant offers to custom cards. It comes with its dashboards, which are not
  // loaded yet if this page was opened directly.
  async _cardHelpers() {
    if (!window.loadCardHelpers) await this._loadPage("lovelace");
    return window.loadCardHelpers();
  }

  async _ensureEditors() {
    await this._loadEditorText();
    if (!customElements.get("ha-selector")) {
      try {
        const helpers = await window.loadCardHelpers?.();
        if (helpers) {
          const card = await helpers.createCardElement({ type: "entities", entities: [] });
          await card?.constructor?.getConfigElement?.();
        }
      } catch (err) {
        console.warn("Qlick: could not preload the editors with the card helpers", err);
      }
    }
    if (!customElements.get("ha-selector")) {
      try {
        await customElements.whenDefined("partial-panel-resolver");
        await this._loadPage("config");
      } catch (err) {
        console.warn("Qlick: could not preload the editors with the config panel", err);
      }
    }
    try {
      await Promise.race([
        customElements.whenDefined("ha-selector"),
        new Promise((_, reject) => setTimeout(() => reject(new Error("timed out")), 5000)),
      ]);
    } catch (err) {
      this._setGeneral(`Home Assistant's editors did not load (${err.message}). Refresh the page.`);
    }
  }

  _makeSelector(label, selector, onValue) {
    const el = document.createElement("ha-selector");
    el.hass = this._hass;
    el.selector = selector;
    el.label = label;
    el.required = false;
    el.value = [];
    el.addEventListener("value-changed", (ev) => {
      ev.stopPropagation();
      const value = ev.detail?.value ?? [];
      // The editors are controlled: they only redraw when we hand the value back.
      el.value = value;
      onValue(copy(value));
    });
    // After a delete, Home Assistant's editors say "Successfully deleted", with an Undo that
    // the page around them has to carry out. Here nothing is deleted until Save, and Revert
    // brings it back. Their other messages, such as errors, have no such button.
    el.addEventListener("hass-notification", (ev) => {
      if (ev.detail?.action) ev.stopPropagation();
    });
    return el;
  }

  // Always give an editor a copy, and keep a copy of what it reports. Home Assistant's action
  // editor writes into the list it shows, without an event: it adds an empty `data` to an
  // action, for example. In our own draft, that would look like an edit by the user.
  _load(el, value) {
    el.value = copy(value);
  }

  // The parts of the button that is open: for each gesture a heading, what is the case, and
  // an editor. What is in the editor is a draft until Save.
  _makeParts(selector) {
    return perGesture((gesture) => {
      const editor = this._makeSelector("", selector, (value) => {
        this._draft[gesture] = value;
        this._errors[gesture] = "";
        this._refused = false;
        this._status = "";
        this._renderEditorState();
      });
      const part = { editor, chip: h("span"), note: h("div", { class: "note" }), error: h("div", { class: "error" }) };
      part.el = h("div", { class: "part gesture", "data-gesture": gesture }, h("h4", {}, GESTURES[gesture], part.chip), part.note, editor, part.error);
      return part;
    });
  }

  // -- talking to Qlick --------------------------------------------------------

  async _loadRemotes() {
    let result;
    try {
      result = await this._hass.callWS({ type: "qlick/remotes/list" });
    } catch (err) {
      this._setGeneral(`Could not reach Qlick: ${this._errorText(err)}`);
      return;
    }
    this._remotes = result.remotes || [];
    const e = this._els;
    e.empty.hidden = this._remotes.length > 0;
    e.pick.hidden = this._remotes.length === 0;
    e.tabs.hidden = this._remotes.length === 0;
    if (!this._remotes.length) return;
    e.select.replaceChildren(...this._remotes.map((r) => h("option", { value: r.id }, r.name)));
    const wanted = recall(LAST_REMOTE_KEY);
    const start = this._remotes.find((r) => r.id === wanted) || this._remotes[0];
    e.select.value = start.id;
    await this._openRemote(start.id);
    await this._refreshSource();
  }

  async _openRemote(id) {
    this._setGeneral("");
    try {
      this._cfg = await this._hass.callWS({ type: "qlick/remote/get", remote_id: id });
    } catch (err) {
      this._setGeneral(`Could not load that remote: ${this._errorText(err)}`);
      return false;
    }
    this._remoteId = id;
    this._closeImport();
    this._closeSuggest();
    remember(LAST_REMOTE_KEY, id);
    await this._loadImage();
    this._button = null;
    this._scope = GLOBAL;
    this._naming = null;
    this._detail = false;
    this._loadDraft();
    this._openActivity(this._activities()[0]?.id ?? null);
    const meta = this._remotes.find((r) => r.id === id);
    this._els.model.textContent = meta?.model_name || "";
    this._renderAll();
    return true;
  }

  async _onPickRemote() {
    const id = this._els.select.value;
    if (id === this._remoteId) return;
    if (!(await this._canLeave())) {
      this._els.select.value = this._remoteId;
      return;
    }
    if (!(await this._openRemote(id))) this._els.select.value = this._remoteId;
  }

  async _call(msg) {
    this._setGeneral("");
    try {
      this._cfg = await this._hass.callWS({ ...msg, remote_id: this._remoteId });
      return true;
    } catch (err) {
      this._setGeneral(this._errorText(err));
      return false;
    }
  }

  _setGeneral(text) {
    this._general = text;
    if (!this._els) return;
    this._els.banner.textContent = text;
    this._els.banner.hidden = !text;
  }

  // -- importing triggers from HAIR ---------------------------------------------------

  async _refreshSource() {
    try {
      this._source = (await this._hass.callWS({ type: "qlick/import/remotes" })).remotes || [];
    } catch (err) {
      this._source = [];
    }
    this._els.importBtn.hidden = this._source.length === 0;
    if (!this._source.length) this._closeImport();
  }

  _closeImport() {
    this._imp = null;
    if (this._els) this._els.imp.hidden = true;
  }

  async _toggleImport() {
    if (this._imp) {
      this._closeImport();
      return;
    }
    if (!(await this._canLeave())) return;
    await this._refreshSource();
    if (!this._source.length) return;
    this._imp = { sourceId: this._source[0].id, picks: {}, choices: {}, message: "", failed: {} };
    await this._proposeImport();
  }

  async _proposeImport() {
    const imp = this._imp;
    imp.message = "";
    imp.failed = {};
    try {
      const { matches } = await this._hass.callWS({
        type: "qlick/import/propose", remote_id: this._remoteId, source_id: imp.sourceId,
      });
      // Start from what matched by name. Leave buttons that already have a trigger alone.
      imp.picks = {};
      for (const [button, found] of Object.entries(matches || {})) {
        if (!this._hasTrigger(button)) imp.picks[button] = found;
      }
    } catch (err) {
      imp.picks = {};
      imp.message = this._errorText(err);
    }
    this._renderImport();
  }

  _renderImport() {
    const imp = this._imp;
    if (!imp) {
      this._els.imp.hidden = true;
      return;
    }
    const source = this._importSource();
    const remoteSel = h("select", { class: "source-remote", onChange: (ev) => { imp.sourceId = ev.target.value; this._proposeImport(); } },
      this._source.map((r) => h("option", { value: r.id }, r.name)));
    remoteSel.value = source.id;
    const options = source.buttons.map((b) => h("option", { value: b.id }, b.name));
    this._renderFill(this._els.imp, imp, {
      title: "Import triggers from HAIR",
      intro: "Pick a HAIR remote. Qlick matches its triggers to this remote's buttons by name. Check the matches, and correct any. Every button responds to a press. With + Repeat, it runs its actions again and again while you hold it. With + Hold, holding it can run other actions, and a press only counts when you let go. Nothing changes until you press Import.",
      verb: "Import",
      save: () => this._runImport(),
      close: () => this._closeImport(),
      parts: [
        h("div", { class: "fhead source" }, h("span", {}, "HAIR remote"), remoteSel),
        this._fillColumns(() => null, (b) => {
          const has = this._hasTrigger(b.id);
          return this._fillRow(imp, b, options, has, has, () => this._choiceBox(b));
        }),
      ],
    });
  }

  _importSource() {
    return this._source.find((r) => r.id === this._imp.sourceId) || this._source[0];
  }

  // What a button will respond to, out of what the source offers for the one that is picked:
  // what was chosen, or else what is normal for the button.
  _choice(button) {
    const imp = this._imp;
    const offered = this._importSource().buttons.find((b) => b.id === imp.picks[button.id])?.choices || [];
    const wanted = imp.choices[button.id] ?? (button.repeats ? "repeat" : button.holds ? "hold" : "press");
    return { offered, choice: offered.includes(wanted) ? wanted : offered[0] };
  }

  _choiceBox(button) {
    const { offered, choice } = this._choice(button);
    if (offered.join() === "press") return h("span", { class: "note why" }, "Press only: HAIR doesn't support holding for this button.");
    if (offered.length < 2) return null;
    return h("div", { class: "seg", role: "radiogroup", "aria-label": `${button.label}: what it responds to` },
      offered.map((value) => {
        const [text, title] = CHOICES[value];
        return h("label", { title }, h("input", { type: "radio", name: `choice-${button.id}`, value, "aria-label": title, checked: value === choice,
          onChange: () => { this._imp.choices[button.id] = value; } }), h("span", {}, text));
      }));
  }

  // -- filling in many buttons at once: the import and the suggested actions ----------------

  // Every group with all of its buttons, in two columns that are as equal as they can be
  // without changing the order. That depends on the remote only, so that nothing moves when
  // something is chosen.
  _fillColumns(headOf, rowOf) {
    const { groups, buttons } = this._cfg.remote;
    const filled = groups.map((group) => ({ group, own: buttons.filter((b) => b.group === group.id) })).filter(({ own }) => own.length);
    const count = (list) => list.reduce((n, { own }) => n + own.length, 0);
    const uneven = (at) => Math.abs(count(filled.slice(0, at)) - count(filled.slice(at)));
    let split = filled.length;
    for (let at = filled.length - 1; at > 0; at--) if (uneven(at) <= uneven(split)) split = at;
    const column = (list) => h("div", { class: "fcol" }, list.map(({ group, own }) => h("div", { class: "fgroup" },
      h("div", { class: "fhead" }, h("h4", {}, group.label), headOf(group)), own.map(rowOf))));
    return h("div", { class: "fcols" }, column(filled.slice(0, split)), column(filled.slice(split)));
  }

  // One button and what to fill in: one of the options, or nothing (""). For a button that
  // `has` something already, nothing means that it keeps that, and if that is `removable`
  // here, there is a choice for it. Without any choice, it only says what the button has.
  // A row that will change something is marked. `extra` gives what belongs to the choice, if
  // anything, and is asked again when that changes.
  _fillRow(state, button, options, has, removable, extra) {
    if (!options.length && !removable) return this._textRow(button, has ? "Keep existing" : "None");
    const mark = () => {
      row.classList.toggle("change", !!state.picks[button.id]);
      if (extra) side.replaceChildren(...[extra()].filter(Boolean));
    };
    const select = h("select", { "data-button": button.id, "aria-label": button.label, onChange: (ev) => {
      state.picks[button.id] = ev.target.value;
      mark();
      this._renderFillBar(state);
    } }, h("option", { value: "" }, has ? "Keep existing" : "None"),
    removable ? h("option", { value: REMOVE }, "None") : null, options.map((o) => o.cloneNode(true)));
    select.value = state.picks[button.id] || "";
    const error = state.failed[button.id];
    const side = extra ? h("span", { class: "side" }) : null;
    const row = h("div", { class: side ? "frow sided" : "frow" }, h("span", { class: "lbl" }, button.label), select, side, error ? h("span", { class: "error" }, error) : null);
    mark();
    return row;
  }

  _textRow(button, text) {
    return h("div", { class: "frow" }, h("span", { class: "lbl" }, button.label), h("span", { class: "note" }, text));
  }

  _picked(state) {
    return Object.fromEntries(Object.entries(state.picks).filter(([, v]) => v));
  }

  // The box, with the bar that has its Save button in view while the page scrolls.
  _renderFill(box, state, { title, intro, parts, verb, save, close }) {
    state.verb = verb;
    state.bar = h("div", { class: "savebar" }, h("span", { class: "what" }, h("b", {}, title)),
      h("button", { class: "secondary cancel", onClick: close }, "Cancel"), h("button", { class: "go", onClick: save }));
    box.replaceChildren(...[
      h("h3", {}, title), h("div", { class: "note" }, intro),
      state.message ? h("div", { class: "error" }, state.message) : null, ...parts, state.bar,
    ].filter(Boolean));
    box.hidden = false;
    this._renderFillBar(state);
  }

  _renderFillBar({ bar, verb, picks }) {
    const n = Object.values(picks).filter(Boolean).length;
    bar.lastChild.textContent = `${verb} ${n} change${n === 1 ? "" : "s"}`;
    bar.lastChild.disabled = n === 0 || this._busy;
  }

  // Send what was chosen. What is refused stays chosen, with the reason beside it. Returns
  // how many were saved if that was all of them. `toSend` makes what is sent of a choice.
  async _sendFill(state, msg, done, render, toSend = (button, value) => value) {
    const picks = this._picked(state);
    const sent = Object.fromEntries(Object.entries(picks).map(([b, v]) => [b, v === REMOVE ? null : toSend(b, v)]));
    this._busy = true;
    this._renderFillBar(state);
    let saved = null;
    try {
      const { failed, ...cfg } = await this._hass.callWS({ ...msg, remote_id: this._remoteId, picks: sent });
      this._cfg = cfg;
      state.failed = failed || {};
      state.picks = Object.fromEntries(Object.entries(picks).filter(([b]) => state.failed[b]));
      const bad = Object.keys(state.picks).length;
      const good = Object.keys(picks).length - bad;
      state.message = bad ? `${done} ${good}. ${bad} could not be; see below.` : "";
      if (!bad) saved = good;
      this._loadDraft();
      this._renderAll();
    } catch (err) {
      state.message = this._errorText(err);
    }
    this._busy = false;
    if (saved === null) render();
    return saved;
  }

  async _runImport() {
    const imp = this._imp;
    if (!imp || this._busy) return;
    const n = await this._sendFill(imp, { type: "qlick/import/apply", source_id: imp.sourceId }, "Imported", () => this._renderImport(),
      (id, picked) => ({ source_button: picked, choice: this._choice(this._cfg.remote.buttons.find((b) => b.id === id)).choice }));
    if (n === null) return;
    this._closeImport();
    this._setGeneral("");
    this._toast(`Imported ${n} change${n === 1 ? "" : "s"} from HAIR.`);
  }

  // -- suggesting actions for the buttons of an activity ------------------------------

  _closeSuggest() {
    this._sug = null;
    if (this._els) this._els.sug.hidden = true;
  }

  async _toggleSuggest() {
    if (this._sug) {
      this._closeSuggest();
      return;
    }
    if (!(await this._canLeave())) return;
    this._loadDraft();
    this._renderEditorState();
    const scope = this._scope;
    this._setGeneral("");
    try {
      const { groups, devices } = await this._hass.callWS({ type: "qlick/suggestions/propose", remote_id: this._remoteId, activity_id: scope });
      if (this._scope !== scope || this._tab !== "actions") return;
      // Every group starts blank: nothing is suggested until a device is chosen for it.
      this._sug = { groups, devices, chosen: {}, picks: {}, message: "", failed: {} };
      this._renderSuggest();
    } catch (err) {
      this._setGeneral(this._errorText(err));
    }
  }

  // Whether a press does something in the activity: an action of its own, or a global one.
  // What is suggested is for a press.
  _hasAction(button) {
    return [this._scope, GLOBAL].some((scope) => this._actionsOf(button, "press", scope)?.length);
  }

  // Choose a device for a group, and start from what fits its buttons best. A button that
  // does something already keeps that.
  _chooseDevice(group, id) {
    const { chosen, picks, failed } = this._sug;
    chosen[group.id] = id;
    const matches = group.devices.find((d) => d.id === id)?.matches || {};
    for (const b of this._cfg.remote.buttons.filter((x) => x.group === group.id)) {
      if (picks[b.id] !== REMOVE) picks[b.id] = this._hasAction(b.id) ? "" : matches[b.id] || "";
      delete failed[b.id];
    }
    this._renderSuggest();
    this._els.sug.querySelector(`[data-group="${group.id}"]`).focus();
  }

  _renderSuggest() {
    const sug = this._sug;
    const deviceName = ({ name, integration }) => (integration ? `${name} (${integration})` : name);
    const deviceOf = (id) => {
      const group = sug.groups.find((g) => g.id === id);
      if (!group) return null; // it has only switch buttons
      if (!group.devices.length) return h("span", { class: "note" }, "No matching device");
      const select = h("select", { "data-group": group.id, "aria-label": `Device for ${group.label}`, onChange: (ev) => this._chooseDevice(group, ev.target.value) },
        h("option", { value: "" }, "None"), group.devices.map((d) => h("option", { value: d.id }, deviceName(sug.devices[d.id]))));
      select.value = sug.chosen[group.id] || "";
      return select;
    };
    // The choices of a device under their headings, in the order they came.
    const optionsOf = (id) => {
      const choices = sug.devices[sug.chosen[id]]?.choices || [];
      return [...new Set(choices.map((c) => c.under))].map((under) => h("optgroup", { label: under },
        choices.filter((c) => c.under === under).map((c) => h("option", { value: c.id }, c.label))));
    };
    const rowOf = (b) => (this._isSwitch(b.id) ? this._textRow(b, this._switchText(b.id))
      : this._fillRow(sug, b, optionsOf(b.group), this._hasAction(b.id), !!this._actionsOf(b.id, "press", this._scope)?.length));
    this._renderFill(this._els.sug, sug, {
      title: `Suggest actions for ${this._activityName(this._scope)}`,
      intro: "Choose a device for a group of buttons, and Qlick fills in what fits. Check it, and correct any. Nothing changes until you press Save.",
      verb: "Save",
      save: () => this._runSuggest(),
      close: () => this._closeSuggest(),
      parts: [this._fillColumns((group) => deviceOf(group.id), rowOf)],
    });
  }

  async _runSuggest() {
    const sug = this._sug;
    if (!sug || this._busy || !(await this._canLeave()) || sug !== this._sug) return;
    const scope = this._scope;
    const n = await this._sendFill(sug, { type: "qlick/suggestions/apply", activity_id: scope }, "Saved", () => this._renderSuggest());
    if (n === null) return;
    this._closeSuggest();
    this._setGeneral("");
    this._toast(`Saved ${n} change${n === 1 ? "" : "s"} for ${this._activityName(scope)}.`);
  }

  // -- activities ------------------------------------------------------------------

  _activities() {
    return this._cfg?.activities || [];
  }

  _activityName(id) {
    return this._activities().find((a) => a.id === id)?.name || id;
  }

  // What a gesture on a button runs in one scope: an action list, or undefined.
  _actionsOf(button, gesture, scope) {
    return this._cfg?.mappings?.[button]?.actions?.[gesture]?.[scope];
  }

  _triggersOf(button, gesture) {
    return this._cfg?.bindings?.[button]?.[gesture];
  }

  _hasTrigger(button) {
    return Object.keys(GESTURES).some((gesture) => this._triggersOf(button, gesture)?.length);
  }

  // Which trigger a button is missing, in a few words, or "". It is missing one if it has none
  // at all, or if a gesture has actions, in any scope, but no trigger. Any trigger makes a
  // switch button switch.
  _missing(button) {
    if (!this._hasTrigger(button)) return "no trigger";
    const lists = this._cfg.mappings?.[button]?.actions || {};
    const gesture = Object.keys(GESTURES).find((g) => !this._triggersOf(button, g)?.length && Object.values(lists[g] || {}).some((list) => list.length));
    return gesture ? this._missingFor(gesture) : "";
  }

  _missingFor(gesture) {
    return `no ${GESTURES[gesture]} trigger`;
  }

  // What a button switches to: an activity id, null for Off, or HELP.
  _targetOf(button) {
    return this._cfg.mappings[button].switch;
  }

  // The name of what a button switches to: an activity, Off (null) or Help.
  _targetName(target) {
    return target === null ? "Off" : target === HELP ? "Help" : this._activityName(target);
  }

  // The icon that the user chose for it, if any.
  _chosenIcon(target) {
    const { icons = {} } = this._cfg;
    return target === null ? icons.off : target === HELP ? icons.help : this._activity(target)?.icon;
  }

  _targetIcon(target) {
    return this._chosenIcon(target) || NO_ICON;
  }

  // What a switch button does, in a few words.
  _switchText(button) {
    const target = this._targetOf(button);
    return target === HELP ? "Help" : `switches to ${this._targetName(target)}`;
  }

  // Whether a button is a switch button, which runs no actions.
  _isSwitch(button) {
    const mapping = this._cfg?.mappings?.[button];
    return !!mapping && Object.hasOwn(mapping, "switch");
  }

  _activity(id) {
    return this._activities().find((a) => a.id === id);
  }

  _state(entityId) {
    return this._hass.states?.[entityId];
  }

  _entityName(entityId) {
    return this._state(entityId)?.attributes?.friendly_name || entityId;
  }

  // -- the devices of the open activity -----------------------------------------------

  // The parts that are kept while the tab is drawn again, so that they don't lose their
  // place: the list that is dragged, and the editors of the two action lists.
  _makeActivityEditors() {
    this._actList = h("div");
    this._actSortable = this._makeSortable(this._actList, (from, to) => this._moveActivity(from, to));
    this._ownList = h("div");
    this._ownSortable = this._makeSortable(this._ownList, (from, to) => this._moveButton(from, to));
    this._iconSel = this._makeSelector("Icon", { icon: {} }, (value) => this._editPart("icon", () => (typeof value === "string" ? value : "")));
    this._iconPart = h("div", { class: "iconpart" }, this._iconSel, h("div", { class: "error", "data-error": "icon" }));
    this._devList = h("div", { class: "devlist" });
    this._sortable = this._makeSortable(this._devList, (from, to) => this._editPart("devices", (devices) => moved(devices, from, to)));
    this._addDevice = this._entityPicker((id) => {
      this._addDevice.value = "";
      if (id) this._editPart("devices", (devices) => [...devices, this._newDevice(id)]);
    });
    this._addDevice.addButton = true;
    this._addDevice.addButtonLabel = "Add device";
    this._phaseSels = {};
    this._panels = {};
    for (const phase of Object.keys(PHASES)) {
      this._phaseSels[phase] = this._makeSelector("", { action: {} }, (edited) => {
        const value = this._renameInputSteps(edited, this._edit.draft[phase]);
        this._load(this._phaseSels[phase], value);
        this._editPart(phase, () => value, false);
      });
      const panel = document.createElement("ha-expansion-panel");
      panel.dataset.phase = phase;
      panel.outlined = true;
      panel.leftChevron = true;
      this._panels[phase] = panel;
    }
    // Home Assistant only loads its entity picker and select when one of its selectors
    // needs them. These two are never shown.
    this._loader = h("div", { hidden: true },
      this._makeSelector("", { entity: {} }, () => {}),
      this._makeSelector("", { select: { mode: "dropdown", options: [] } }, () => {}));
    for (const el of this._loader.children) el.value = undefined;
    this._root.append(this._loader);
  }

  // Home Assistant's own way to change the order of a list, by the handle of each entry.
  _makeSortable(list, onMove) {
    const el = document.createElement("ha-sortable");
    el.handleSelector = ".handle";
    el.append(list);
    el.addEventListener("item-moved", (ev) => {
      ev.stopPropagation();
      onMove(ev.detail.oldIndex, ev.detail.newIndex);
    });
    return el;
  }

  _handle() {
    return h("ha-icon", { class: "handle", icon: "mdi:drag-horizontal-variant", title: "Drag to change the order" });
  }

  _entityPicker(onPick) {
    const el = document.createElement("ha-entity-picker");
    el.includeDomains = DEVICE_DOMAINS;
    el.addEventListener("value-changed", (ev) => {
      ev.stopPropagation();
      onPick(ev.detail?.value);
    });
    return el;
  }

  _haSelect(label, options, value, onPick) {
    const el = document.createElement("ha-select");
    Object.assign(el, { label, options, value });
    el.addEventListener("selected", (ev) => {
      ev.stopPropagation();
      el.value = ev.detail.value;
      onPick(ev.detail.value);
    });
    return el;
  }

  // A device starts with a copy of what it has here, or else in another activity.
  _newDevice(id) {
    const all = [this._edit.saved, ...this._activities()].flatMap((a) => a.devices || []);
    return { entity_id: id, ready: all.find((d) => d.entity_id === id)?.ready ?? "at_once" };
  }

  _renderDevices() {
    const { devices } = this._edit.draft;
    const ids = devices.map((d) => d.entity_id);
    for (const id of this._devRows.keys()) if (!ids.includes(id)) this._devRows.delete(id);
    const rows = devices.map((device) => {
      const id = device.entity_id;
      if (!this._devRows.has(id)) this._devRows.set(id, this._makeDeviceRow(id));
      const row = this._devRows.get(id);
      row.picker.excludeEntities = ids.filter((other) => other !== id);
      this._showReady(row, device.ready);
      return row.el;
    });
    // Leave the list alone if it is right already, so that nothing in it loses focus.
    if (rows.length !== this._devList.children.length || rows.some((el, i) => el !== this._devList.children[i])) {
      this._devList.replaceChildren(...rows);
    }
    this._addDevice.excludeEntities = ids;
  }

  // One device: drag it, swap or remove it, and choose when it is ready.
  _makeDeviceRow(id) {
    const picker = this._entityPicker((chosen) => this._editPart("devices", (devices) => devices.flatMap((d) =>
      (d.entity_id !== id ? [d] : chosen ? [this._newDevice(chosen)] : []))));
    picker.value = id;
    const setReady = (ready, redraw) => this._editPart("devices",
      (devices) => devices.map((d) => (d.entity_id === id ? { entity_id: id, ready } : d)), redraw);
    const choices = Object.entries(READY).map(([value, label]) => ({ value, label }));
    const when = this._haSelect("Ready", choices, "", (value) => setReady(value === "delay" ? FIRST_DELAY : value, true));
    const ms = this._makeSelector("Delay", { number: { min: 1, max: 300000, step: 1, mode: "box", unit_of_measurement: "ms" } },
      (value) => { // an empty field is not a delay, so it is refused when saving
        setReady(Number(value) || 0, false);
        this._showSeconds(row, Number(value) || 0);
      });
    const row = { picker, when, ms, seconds: h("span", { class: "note seconds" }) };
    picker.className = "picker";
    when.className = "when";
    ms.className = "ms";
    row.el = h("div", { class: "dev", "data-device": id },
      this._handle(), picker, when, ms, row.seconds);
    return row;
  }

  _showReady(row, ready) {
    const delayed = typeof ready === "number";
    row.when.value = delayed ? "delay" : ready;
    row.el.classList.toggle("delayed", delayed);
    row.ms.value = delayed ? ready : undefined;
    this._showSeconds(row, ready);
  }

  _showSeconds(row, ms) {
    row.seconds.textContent = typeof ms === "number" ? `= ${ms / 1000} s` : "";
  }

  _label(button) {
    return this._cfg.remote.buttons.find((b) => b.id === button)?.label || button;
  }

  // Whether a button has actions, in any activity. They are deleted if it becomes a switch button.
  _hasActions(button) {
    return !!this._cfg.mappings?.[button]?.actions;
  }

  // Choose a button for the open activity, for Off or for Help.
  _addSwitch(button) {
    this._editPart("buttons", (buttons) => this._inOrder([...buttons, button]));
  }

  // -- the open activity ----------------------------------------------------------------

  // Open an activity, Off (null) or Help, and start from what is saved. A list with actions
  // is shown, and an empty one is closed.
  _openActivity(id) {
    this._activityId = id;
    this._input = null;
    this._devRows.clear();
    const saved = this._savedParts(id);
    this._edit = { saved, draft: copy(saved), errors: {}, status: "" };
    for (const phase of Object.keys(PHASES)) {
      this._load(this._phaseSels[phase], this._edit.draft[phase]);
      this._panels[phase].expanded = saved[phase].length > 0;
    }
  }

  _savedParts(id) {
    const activity = this._activity(id);
    const devices = (activity?.devices || []).map((d) => ({ entity_id: d.entity_id, ready: d.ready ?? "at_once" }));
    return { icon: this._chosenIcon(id) ?? "", buttons: this._switchButtons(id).map((b) => b.id), devices, startup: copy(activity?.startup), shutdown: copy(activity?.shutdown) };
  }

  // Buttons in the order of the remote, so that the order of choosing makes no difference.
  _inOrder(ids) {
    return this._cfg.remote.buttons.map((b) => b.id).filter((id) => ids.includes(id));
  }

  _editPart(part, change, redraw = true) {
    this._edit.draft[part] = change(this._edit.draft[part]);
    this._edit.errors[part] = "";
    this._edit.status = "";
    if (redraw) this._renderAll();
    else this._renderSaving();
  }

  // Save every part that changed. A part that is refused stays unsaved and says why, and
  // the others are saved.
  async _saveActivity() {
    if (this._busy) return;
    const id = this._activityId;
    const edit = this._edit;
    const names = edit.draft.buttons.filter((b) => this._hasActions(b)).map((b) => this._label(b));
    const listed = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
    if (names.length) {
      const go = await this._ask({ title: "Delete actions?", text: `Saving deletes the actions of ${listed}, in every activity.`, yes: "Save", destructive: true });
      if (!go || this._busy || edit !== this._edit) return;
    }
    this._busy = true;
    edit.errors = {};
    this._renderSaving();
    for (const part of PARTS.filter((p) => this._activityDirty(p))) {
      const wanted = copy(edit.draft[part]);
      let ok = true;
      for (const msg of this._messages(id, part, wanted)) ok = ok && await this._call(msg);
      edit.saved[part] = this._savedParts(id)[part];
      if (!ok) edit.errors[part] = this._general;
      else if (same(edit.draft[part], wanted)) edit.draft[part] = copy(edit.saved[part]); // not edited meanwhile
    }
    this._setGeneral("");
    this._busy = false;
    if (!Object.values(edit.errors).some(Boolean)) edit.status = "Saved.";
    this._loadDraft();
    this._renderAll();
  }

  // What to send to save one part of an activity.
  _messages(id, part, wanted) {
    if (part === "icon") return [{ type: "qlick/icon/set", target: id, icon: wanted || null }];
    if (part === "devices") return [{ type: "qlick/devices/set", activity_id: id, devices: wanted }];
    if (part !== "buttons") return [{ type: "qlick/activity_actions/set", activity_id: id, phase: part, actions: wanted }];
    const saved = this._edit.saved.buttons;
    return [
      ...saved.filter((b) => !wanted.includes(b)).map((button) => ({ type: "qlick/switch/clear", button })),
      ...wanted.filter((b) => !saved.includes(b)).map((button) => ({ type: "qlick/switch/set", button, target: id })),
    ];
  }

  // Everything that changes with the draft and is not an editor.
  _renderSaving() {
    const { draft, errors, status } = this._edit;
    const dirty = this._activityDirty();
    const name = this._targetName(this._activityId);
    this._els.acts.lastChild.classList.toggle("dirty", dirty);
    for (const el of this._els.acts.querySelectorAll("[data-error]")) el.textContent = errors[el.dataset.error] || "";
    for (const phase of Object.keys(PHASES)) {
      const count = draft[phase].length;
      const notes = [...this._phaseProblems(this._activityId, phase).map((p) => p.text), this._activityDirty(phase) ? "unsaved changes" : ""];
      this._panels[phase].header = count ? `${count} action${count === 1 ? "" : "s"}` : "No actions";
      this._panels[phase].secondary = notes.filter(Boolean).join(", ") || undefined;
    }
    const mark = this._els.acts.querySelector(".aitem.sel .unsaved");
    if (mark) mark.hidden = !dirty;
    const state = this._busy ? "Saving..." : Object.values(errors).some(Boolean) ? "Not everything could be saved. See above."
      : dirty ? "Unsaved changes" : status;
    this._saveBar ||= this._makeSaveBar("activity", () => this._saveActivity(),
      () => { this._openActivity(this._activityId); this._renderAll(); });
    this._showSaveBar(this._saveBar, name, state, this._activity(this._activityId) ? "Save activity" : `Save ${name}`, dirty);
  }

  // What Save covers, whether that is saved, and Save itself. The same in every tab.
  _makeSaveBar(kind, onSave, onRevert) {
    return h("div", { class: "savebar" }, h("span", { class: "what" }, h("b"), h("span", { class: "note" })),
      h("button", { class: `secondary revert${kind}`, onClick: onRevert }, "Revert"),
      h("button", { class: `save${kind}`, onClick: onSave }));
  }

  _showSaveBar(bar, name, state, label, dirty) {
    const [what, revert, save] = bar.children;
    what.firstChild.textContent = name;
    what.lastChild.textContent = state ? ` \u2013 ${state}` : "";
    save.textContent = label;
    save.disabled = revert.disabled = !dirty || this._busy;
  }

  _phaseProblems(id, phase) {
    return (this._cfg.problems || []).filter((p) => p.where === `activities.${id}.${phase}`);
  }

  // An action list, in Home Assistant's own expandable section and editor. The editor
  // stays where it is, and only what is below it is drawn again.
  _phasePanel(phase) {
    const panel = this._panels[phase];
    let box = panel.querySelector(".phasebox");
    if (!box) panel.append(box = h("div", { class: "phasebox" }, this._phaseSels[phase], h("div"), h("div", { class: "error", "data-error": phase })));
    if (phase === "startup") box.children[1].replaceChildren(...[this._inputForm()].filter(Boolean));
  }

  // A button that opens a small form, which adds a "Select input" step to the list. Only
  // for media players, from the inputs they list.
  _inputForm() {
    const players = this._edit.draft.devices.map((d) => d.entity_id).filter((id) => id.startsWith("media_player."));
    if (!players.length) return null;
    const show = (form) => { this._input = form; this._phasePanel("startup"); };
    if (!this._input) {
      const add = h("ha-button", { class: "addinput", size: "s", appearance: "filled", onClick: () => show({ player: "", name: "" }) },
        h("ha-icon", { slot: "start", icon: "mdi:plus" }), "Add input change");
      return add;
    }
    const form = this._input;
    const names = (id) => this._state(id)?.attributes?.source_list || [];
    const add = h("button", { class: "secondary doaddinput", onClick: () => {
      const step = { action: "qlick.select_input", data: { entity_id: form.player, input: form.name } };
      step.alias = this._inputStepName(step);
      this._input = null;
      this._editPart("startup", (actions) => [...actions, step]);
      this._load(this._phaseSels.startup, this._edit.draft.startup);
    } }, "Add to the list");
    const none = h("div", { class: "note" }, "It lists no inputs now. Some devices only do while they are on.");
    const input = this._haSelect("Input", [], form.name, (value) => { form.name = value; update(); });
    const player = this._haSelect("Device", players.map((id) => ({ value: id, label: this._entityName(id) })), form.player,
      (value) => { Object.assign(form, { player: value, name: "" }); update(); });
    const update = () => {
      input.options = names(form.player).map((name) => ({ value: name, label: name }));
      input.value = form.name;
      none.hidden = !form.player || input.options.length > 0;
      add.disabled = !form.player || !form.name;
    };
    update();
    player.className = "player";
    input.className = "input";
    return h("div", { class: "inputform" }, h("div", {}, "Switch a device to an input"),
      h("div", { class: "row" }, player, input), none,
      h("div", { class: "row" }, add, h("button", { class: "secondary canceladdinput", onClick: () => show(null) }, "Cancel")));
  }

  // Home Assistant's action editor shows a step's name in its row, and otherwise only the
  // action's own name, never which device and input were chosen.
  _inputStepName(step) {
    const { entity_id: player, input } = step.data || {};
    return `Set ${player ? this._entityName(player) : "\u2026"} to ${input || "\u2026"}`;
  }

  // After an edit, bring the names that Qlick gave up to date. A name is Qlick's if it is
  // what the step would have been called before the edit, so one the user typed stays.
  _renameInputSteps(edited, before) {
    const isInput = (step) => step?.action === "qlick.select_input";
    const ours = new Set();
    const collect = (node) => {
      if (!node || typeof node !== "object") return;
      if (isInput(node) && node.alias === this._inputStepName(node)) ours.add(node.alias);
      Object.values(node).forEach(collect);
    };
    const rename = (node) => {
      if (!node || typeof node !== "object") return node;
      if (Array.isArray(node)) return node.map(rename);
      if (isInput(node)) return ours.has(node.alias) ? { ...node, alias: this._inputStepName(node) } : node;
      return Object.fromEntries(Object.entries(node).map(([key, value]) => [key, rename(value)]));
    };
    collect(before);
    return ours.size ? rename(edited) : edited;
  }

  // Start naming an activity or button: a new one (add), a new name for the one with this
  // id (rename), or the copy of it (copy).
  _startNaming(kind, does = "add", id = null, value = "") {
    this._naming = { kind, does, id, value, error: "" };
    this._renderNaming();
    if (does === "copy") this._root.querySelector(".naming input")?.select();
  }

  _stopNaming() {
    this._naming = null;
    this._renderNaming();
  }

  _renderNaming() {
    this._renderActivities();
    this._renderBar();
    this._renderButtons();
    this._renderEditorState();
    this._root.querySelector(".naming input")?.focus();
  }

  // Whether this activity or button is being renamed or copied, or a new one is being added
  // (no id). The field for its name is there.
  _isNaming(kind, id = null) {
    return this._naming?.kind === kind && this._naming.id === id;
  }

  async _saveName() {
    const naming = this._naming;
    if (!naming || this._busy) return;
    this._busy = true;
    const { kind, does, id, value: name } = naming;
    const before = this._cfg.own_buttons || [];
    const activities = this._activities().map((a) => a.id);
    const about = id ? { [kind === "button" ? "button" : "activity_id"]: id } : {};
    const ok = await this._call({ type: `qlick/${kind}/${does}`, ...about, name });
    this._busy = false;
    if (!ok) {
      naming.error = this._general;
      this._setGeneral("");
      this._renderNaming();
      return;
    }
    this._naming = null;
    // Open a new button, so its trigger can be set next.
    const added = kind === "button" && does === "add" && this._cfg.own_buttons.find((b) => !before.includes(b));
    if (added) {
      this._button = added;
      this._detail = true;
      this._loadDraft();
    }
    const opened = kind === "activity" && does !== "rename" && this._activities().find((a) => !activities.includes(a.id));
    if (opened) {
      this._openActivity(opened.id);
      this._detail = true;
    }
    this._renderAll();
    if (added || opened) this._showChosen();
  }

  // The new activity, or the copy of this one, is opened. So what is being edited now has to
  // be saved or dropped first.
  async _newActivity(source) {
    if (!(await this._canLeave())) return;
    this._openActivity(this._activityId);
    this._renderAll();
    if (source) this._startNaming("activity", "copy", source.id, `${source.name} (Duplicate)`);
    else this._startNaming("activity");
  }

  async _newButton() {
    if (!(await this._canLeave())) return;
    this._loadDraft();
    this._closeImport();
    this._startNaming("button");
  }

  async _deleteButton(button) {
    if (this._busy) return;
    if (!(await this._ask({ title: `Delete "${button.label}"?`, text: "This deletes the button, its triggers and what it does.", yes: "Delete", destructive: true }))) return;
    if (this._busy) return;
    this._busy = true;
    const ok = await this._call({ type: "qlick/button/delete", button: button.id });
    this._busy = false;
    if (ok) this._naming = null;
    if (ok && this._button === button.id) {
      this._button = null;
      this._detail = false;
      this._loadDraft();
    }
    this._renderAll();
  }

  _moveActivity(from, to) {
    const { activities } = this._cfg;
    return this._saveOrder({ activities: moved(activities, from, to) }, { type: "qlick/activity/move", activity_id: activities[from].id, position: to });
  }

  _moveButton(from, to) {
    const { own_buttons: own, remote } = this._cfg;
    const order = moved(own, from, to);
    const buttons = [...remote.buttons.filter((b) => !own.includes(b.id)), ...order.map((id) => remote.buttons.find((b) => b.id === id))];
    return this._saveOrder({ own_buttons: order, remote: { ...remote, buttons } }, { type: "qlick/button/move", button: own[from], position: to });
  }

  // Saved at once. The new order is shown before the answer, so that nothing jumps back.
  async _saveOrder(change, msg) {
    if (this._busy) {
      this._renderAll();
      return;
    }
    this._busy = true;
    const before = this._cfg;
    this._cfg = { ...before, ...change };
    this._renderAll();
    if (!(await this._call(msg))) this._cfg = before;
    this._busy = false;
    this._renderAll();
  }

  async _deleteActivity(activity) {
    if (this._busy) return;
    if (!(await this._ask({ title: `Delete "${activity.name}"?`, text: "This deletes the activity, its actions and the switches to it.", yes: "Delete", destructive: true }))) return;
    if (this._busy) return;
    this._busy = true;
    const ok = await this._call({ type: "qlick/activity/delete", activity_id: activity.id });
    this._busy = false;
    if (ok && this._scope === activity.id) this._scope = GLOBAL;
    if (ok) this._naming = null;
    if (ok && this._activityId === activity.id) {
      this._openActivity(this._activities()[0]?.id ?? null);
      this._detail = false;
    }
    this._loadDraft();
    this._renderAll();
  }

  // -- selection -----------------------------------------------------------------

  // Problems can appear while the panel is open (an entity is deleted or disabled), so
  // ask for the current ones. Only the problems are replaced, never an edit in progress.
  async _refreshProblems() {
    try {
      const fresh = await this._hass.callWS({ type: "qlick/remote/get", remote_id: this._remoteId });
      this._cfg.problems = fresh.problems || [];
    } catch (err) {
      /* keep what is shown; the next action reports a real failure */
    }
  }

  _pickButton(id) {
    return this._goTo({ button: id });
  }

  // Every change of tab, button, scope or activity comes through here, so an unsaved
  // edit is never dropped without asking.
  async _goTo({ tab = this._tab, button: chosen, scope = this._scope, activity }) {
    const button = chosen === undefined ? this._button : chosen;
    const target = activity === undefined ? this._activityId : activity;
    const moves = tab !== this._tab || button !== this._button || scope !== this._scope || target !== this._activityId;
    if (moves && !(await this._canLeave())) {
      this._renderBar();
      return false;
    }
    if (activity !== undefined || chosen !== undefined) this._detail = true;
    else if (tab !== this._tab) this._detail = false;
    await this._refreshProblems();
    if (moves) {
      if (tab !== this._tab) this._closeImport();
      if (tab !== this._tab || scope !== this._scope) this._closeSuggest();
      this._naming = null;
      this._tab = tab;
      this._button = button;
      this._scope = scope;
      this._loadDraft();
      this._openActivity(target);
    }
    this._renderAll();
    if (moves) this._showChosen();
    return true;
  }

  // How far down the lists start, which depends on what is above them.
  _fitLists() {
    const box = this._tab === "activities" ? this._els.acts : this._els.content;
    if (box.hidden) return;
    this._listTop = Math.round(box.getBoundingClientRect().top - this.getBoundingClientRect().top);
    this.style.setProperty("--list-top", `${this._listTop}px`);
    this._fitImage();
  }

  // Beside the list: bring what was just opened into view, in the list and next to it.
  _showChosen() {
    if (this._narrow) return;
    for (const card of this._root.querySelectorAll(".detail, .editor")) card.scrollTop = 0;
    this._revealChosen("nearest");
    if (this._els.tabs.getBoundingClientRect().top < 0) this._els.tabs.scrollIntoView();
  }

  _revealChosen(block) {
    const row = this._root.querySelector(this._tab === "activities" ? ".aitem.sel" : ".item.sel");
    if (row) row.scrollIntoView({ block });
    else if (this._tab !== "activities" && this._button && this._showsImage()) this._image.view.reveal(this._button, block);
  }

  _loadDraft() {
    this._errors = perGesture(() => "");
    this._refused = false;
    this._status = "";
    const kind = this._kind();
    this._saved = perGesture((g) => copy(kind === "triggers" ? this._triggersOf(this._button, g) : this._actionsOf(this._button, g, this._scope)));
    this._draft = copy(this._saved);
    for (const [gesture, { editor }] of Object.entries(this._parts?.[kind] || {})) this._load(editor, this._draft[gesture]);
  }

  // What the open tab edits of a button.
  _kind() {
    return this._tab === "triggers" ? "triggers" : "actions";
  }

  _revert() {
    this._loadDraft();
    this._renderEditorState();
  }

  // -- saving --------------------------------------------------------------------

  // Save Press and Hold together. If one is refused, it says why, and neither is saved.
  async _save() {
    if (this._busy || !this._button) return;
    this._busy = true;
    this._errors = perGesture(() => "");
    this._refused = false;
    this._status = "";
    this._setGeneral("");
    this._renderEditorState();
    const kind = this._kind();
    const wanted = Object.fromEntries(Object.keys(GESTURES).filter((g) => this._buttonDirty(g)).map((g) => [g, copy(this._draft[g])]));
    try {
      this._cfg = await this._hass.callWS({ type: kind === "triggers" ? "qlick/binding/set" : "qlick/actions/set", remote_id: this._remoteId,
        button: this._button, ...(kind === "actions" ? { scope: this._scope } : {}), [kind]: wanted });
      Object.assign(this._saved, wanted);
      this._status = "Saved.";
    } catch (err) {
      // The code says which one was refused. Anything else is about the button as a whole.
      const gesture = Object.keys(GESTURES).find((g) => err?.code === `invalid_${g}`);
      if (gesture) this._errors[gesture] = this._errorText(err);
      else this._setGeneral(this._errorText(err));
      this._refused = true;
    }
    this._busy = false;
    this._renderAll();
  }

  // -- drawing ---------------------------------------------------------------------

  _renderAll() {
    if (!this._cfg) return;
    const e = this._els;
    for (const tab of e.tabs.children) tab.setAttribute("aria-selected", String(tab.dataset.tab === this._tab));
    const opens = this._detail && !this.hasAttribute("detail");
    this.toggleAttribute("detail", this._detail);
    const onActivities = this._tab === "activities";
    e.acts.hidden = !onActivities;
    e.content.hidden = onActivities;
    this._renderProblems();
    this._renderActivities();
    this._renderBar();
    this._renderButtons();
    this._renderEditorState();
    this._fitLists();
    if (opens && this._narrow) e.tabs.scrollIntoView(); // the list may have been scrolled far down
  }

  // On a narrow screen: from what was chosen back to the list, where it was chosen.
  _backButton(label) {
    return h("button", { class: "secondary back", onClick: () => {
      this._detail = false;
      this._renderAll();
      this._revealChosen("center");
    } }, `\u2039 ${label}`);
  }

  // What the button list and the editor below it are about.
  _renderBar() {
    const bar = this._els.bar;
    bar.hidden = this._tab === "activities";
    bar.classList.toggle("listonly", this._tab === "triggers"); // the scope is also about the button
    if (this._tab !== "actions") {
      bar.replaceChildren(
        this._isNaming("button")
          ? this._nameRow()
          : h("button", { class: "secondary newbutton", onClick: () => this._newButton() }, "New button"),
        this._els.importBtn);
      return;
    }
    const select = h("select", { id: "scope", onChange: (ev) => this._goTo({ scope: ev.target.value }) },
      h("option", { value: GLOBAL }, GLOBAL_NAME),
      ...this._activities().map((a) => h("option", { value: a.id }, a.name)));
    select.value = this._scope;
    bar.replaceChildren(h("label", { for: "scope" }, "Actions for"), select, ...(this._scope === GLOBAL ? [] : [
      h("button", { class: "secondary suggestbtn listonly", onClick: () => this._toggleSuggest() }, "Suggest actions")]));
  }

  // The activities, Off and Help on the left, and the open one on the right.
  _renderActivities() {
    if (!this._edit || (![null, HELP].includes(this._activityId) && !this._activity(this._activityId))) this._openActivity(this._activities()[0]?.id ?? null);
    // Off and Help stay last, so they are not in the part that can be dragged.
    this._actList.replaceChildren(...this._activities().map((a) => h("div", {}, this._activityItem(a.id))));
    const list = h("section", { class: "card alist" },
      h("h3", {}, `Activities on ${this._cfg.name}`),
      this._actSortable, this._activityItem(null), this._activityItem(HELP),
      this._isNaming("activity") ? this._nameRow()
        : h("div", { class: "row" }, h("button", { class: "new", onClick: () => this._newActivity() }, "New activity")));
    const box = this._els.acts;
    if (!box.firstChild) box.append(list, h("section", { class: "card detail" }));
    else {
      const scrolled = box.firstChild.scrollTop;
      box.firstChild.replaceWith(list);
      list.scrollTop = scrolled;
    }
    this._renderDetail(box.lastChild);
    this._renderSaving();
  }

  _switchButtons(target) {
    return this._cfg.remote.buttons.filter((b) => this._isSwitch(b.id) && this._targetOf(b.id) === target);
  }

  // The menu of one entry in a list, as in Home Assistant's own lists.
  _moreMenu(name, choices) {
    const button = h("ha-icon-button", { slot: "trigger" }, h("ha-icon", { icon: "mdi:dots-vertical" }));
    button.label = `More for ${name}`;
    return h("ha-dropdown", { class: "more", placement: "bottom-end",
      onClick: (ev) => ev.stopPropagation(), // in a list of buttons, a click opens the button
      "onWa-select": (ev) => choices[ev.detail.item.value].run() },
    button, Object.entries(choices).map(([value, { icon, danger }]) =>
      h("ha-dropdown-item", { value, variant: danger ? "danger" : null }, h("ha-icon", { slot: "icon", icon }), value)));
  }

  // One activity, Off (null) or Help, at a glance.
  _activityItem(target) {
    const activity = this._activity(target);
    const buttons = this._switchButtons(target).map((b) => b.label);
    const devices = activity?.devices?.length || 0;
    const bad = !!activity && Object.keys(PHASES).some((phase) => this._phaseProblems(target, phase).length);
    const box = h("div", { class: `aitem ${target === this._activityId ? "sel" : ""} ${bad ? "bad" : ""}`.trim(), "data-target": target ?? "off" });
    const renaming = !!activity && this._isNaming("activity", target) && this._naming.does === "rename";
    if (renaming) {
      box.append(this._nameRow());
      return box;
    }
    if (activity && this._activities().length > 1) box.append(this._handle());
    box.append(h("button", { class: "open", "aria-current": String(target === this._activityId), onClick: () => this._goTo({ activity: target }) },
      h("ha-icon", { icon: this._targetIcon(target) }), h("span", {},
      h("span", { class: "name" }, this._targetName(target)),
      h("span", { class: "note" }, buttons.length ? `Button${buttons.length === 1 ? "" : "s"}: ${buttons.join(", ")}` : "No button"),
      activity ? h("span", { class: "note" }, `${devices || "No"} device${devices === 1 ? "" : "s"}`) : null,
      target === this._activityId ? h("span", { class: "note unsaved", hidden: true }, "Unsaved changes") : null)));
    if (!activity) return box;
    box.append(this._moreMenu(activity.name, {
      Rename: { icon: "mdi:rename-box", run: () => this._startNaming("activity", "rename", target, activity.name) },
      Duplicate: { icon: "mdi:content-duplicate", run: () => this._newActivity(activity) },
      Delete: { icon: "mdi:delete", danger: true, run: () => this._deleteActivity(activity) },
    }));
    return this._isNaming("activity", target) ? [box, this._nameRow()] : box; // its copy is being named
  }

  // Everything about the open activity, in the order it happens. Off and Help have only
  // their icon and their buttons.
  _renderDetail(box) {
    const activity = this._activity(this._activityId);
    const target = this._activityId;
    const parts = [
      this._backButton("All activities"),
      h("h3", {}, this._targetName(target)),
      this._iconPart,
      h("div", { class: "part" },
        h("h4", {}, activity ? "Buttons that start this activity" : target === HELP ? "Buttons for Help" : "Buttons that switch to Off"),
        h("div", { class: "note" }, target === HELP ? "They work in every activity and in Off, and run no actions of their own."
          : "They work whatever the remote is doing, and run no actions."),
        this._buttonsOf(target), h("div", { class: "error", "data-error": "buttons" })),
    ];
    this._iconSel.value = this._edit.draft.icon || undefined;
    if (!activity) {
      parts.push(h("div", { class: "part note" }, target === HELP ? HELP_TEXT : "Switching to Off ends the current activity. Until another one starts, only the buttons that start an activity work."));
      this._renderSaving(); // makes the bar the first time
      this._keepIn(box, [...parts, this._saveBar]);
      return;
    }
    this._renderDevices();
    this._starts ||= h("div", { class: "part" }, h("h4", {}, PHASES.startup), h("div", { class: "step" }), this._sortable, this._addDevice, h("div", { class: "error", "data-error": "devices" }),
      h("div", { class: "step" }, "2. Once they are ready, run these actions"), this._panels.startup);
    this._ends ||= h("div", { class: "part" }, h("h4", {}, PHASES.shutdown),
      h("div", { class: "step" }, "1. Run these actions"), this._panels.shutdown,
      h("div", { class: "step" }, "2. Turn off the devices the next activity doesn't need, if Qlick turned them on"));
    this._starts.querySelector(".step").textContent = this._edit.draft.devices.length ? "1. Turn on these devices, in this order" : "1. Turn on devices";
    for (const phase of Object.keys(PHASES)) this._phasePanel(phase);
    this._renderSaving(); // makes the bar the first time
    this._keepIn(box, [...parts, this._starts, this._ends, this._saveBar]);
  }

  // Draw a box again, without taking out the parts at its end that are the same: an editor
  // that is taken out loses its focus and whatever is open in it.
  _keepIn(box, parts) {
    const kept = parts.filter((el) => el.parentNode === box);
    for (const el of [...box.children]) if (!kept.includes(el)) el.remove();
    parts.forEach((el, i) => { if (box.children[i] !== el) box.insertBefore(el, box.children[i] || null); });
  }

  // The buttons that switch to an activity or to Off (null), or that are for Help.
  _buttonsOf(target) {
    const does = target === HELP ? "is for Help" : `switches to ${this._targetName(target)}`;
    const { groups = [], buttons = [] } = this._cfg.remote || {};
    const { draft, saved } = this._edit;
    // One that is taken off here can be chosen again.
    const free = buttons.filter((b) => !draft.buttons.includes(b.id) && (!this._isSwitch(b.id) || saved.buttons.includes(b.id)));
    return h("div", { class: "sw" },
      buttons.filter((b) => draft.buttons.includes(b.id)).map((b) => h("span", { class: "swbtn", "data-switch": b.id },
        b.label,
        this._hasTrigger(b.id) ? null : this._missingChip("no trigger"),
        this._cfg.repeating?.includes(b.id) ? h("span", { class: "chip shared", title: "Holding it can start this again and again. Its trigger is in the Triggers tab." }, "repeats while held") : null,
        this._hasActions(b.id) ? h("span", { class: "chip shared", title: "When you save, in every activity" }, "actions will be deleted") : null,
        h("button", { class: "remove", title: "Remove", "aria-label": `Remove ${b.label}, which ${does}`,
          onClick: () => this._editPart("buttons", (ids) => ids.filter((id) => id !== b.id)) }, "\u00d7"))),
      h("select", { "aria-label": `Choose a button that ${does}`, onChange: (ev) => this._addSwitch(ev.target.value) },
        h("option", { value: "" }, "Choose a button"),
        groups.map((g) => h("optgroup", { label: g.label },
          free.filter((b) => b.group === g.id).map((b) => h("option", { value: b.id }, b.label))))));
  }

  _nameRow() {
    const { kind, does, value, error } = this._naming;
    const button = kind === "button";
    return h("div", { class: "naming" },
      h("input", { value, "aria-label": button ? "Button name" : "Activity name", placeholder: button ? "Netflix" : "Watch TV", maxlength: 60,
        onInput: (ev) => { this._naming.value = ev.target.value; },
        onKeydown: (ev) => {
          if (ev.key === "Enter") this._saveName();
          else if (ev.key === "Escape") this._stopNaming();
        } }),
      h("button", { class: "ok", onClick: () => this._saveName() }, { add: "Add", rename: "Rename", copy: "Duplicate" }[does]),
      h("button", { class: "secondary cancel", onClick: () => this._stopNaming() }, "Cancel"),
      error ? h("span", { class: "error" }, error) : null);
  }

  // Says which trigger is missing: see _missing.
  _missingChip(text) {
    const title = text === "no trigger" ? "Pressing it on the remote does nothing until it has a trigger"
      : "It has actions that the remote can't start, because they have no trigger";
    return h("span", { class: "chip shared", title }, text);
  }

  _renderProblems() {
    const problems = this._cfg.problems || [];
    const buttons = this._cfg.remote?.buttons || [];
    this._els.problems.replaceChildren(
      ...problems.map((p) => {
        const phase = PHASES[p.kind];
        const def = phase ? this._activity(p.scope) : buttons.find((b) => b.id === p.button);
        const where = p.scope && p.scope !== GLOBAL ? ` in ${this._activityName(p.scope)}` : "";
        const line = phase
          ? `${this._activityName(p.scope)}, ${phase.toLowerCase()}: ${p.text}`
          : `${def ? def.label : p.button}${where}: ${p.text}`;
        if (!def) return h("div", { class: "banner", "data-problem": p.category }, line);
        const open = async () => {
          if (phase) {
            if (!(await this._goTo({ tab: "activities", activity: p.scope }))) return;
            this._panels[p.kind].expanded = true;
            this._panels[p.kind].scrollIntoView({ block: "nearest" });
          }
          else if (p.kind === "trigger") await this._goTo({ tab: "triggers", button: p.button });
          else await this._goTo({ tab: "actions", button: p.button, scope: p.scope || this._scope });
        };
        return h("div", {
          class: "banner link", role: "button", tabindex: "0", "data-problem": p.category,
          onClick: open,
          onKeydown: (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(); } },
        }, line);
      })
    );
  }

  // -- the buttons, on the image or in a list ----------------------------------------------

  // The image of the open remote. Without it, the panel works too, with the list.
  async _loadImage() {
    const model = this._cfg.remote.id;
    if (this._image?.model === model) return;
    this._image = null;
    this._els.bnote.hidden = true;
    try {
      const { RemoteView, sampleKey, loadDefinition } = await remoteView;
      const view = new RemoteView(await loadDefinition(model), { flat: true, press: (id) => this._pickButton(id) });
      const aside = h("div", { class: "aside" });
      this._image = { model, view, sampleKey, aside, box: h("div", { class: "imagebox" }, view.element, aside) };
    } catch (err) {
      this._els.bnote.textContent = `The image could not be shown: ${err.message}.`;
      this._els.bnote.hidden = false;
    }
  }

  _showsImage() {
    return !!this._image && !this._asList;
  }

  _switchView() {
    this._asList = !this._asList;
    remember(BUTTON_VIEW_KEY, this._asList ? "list" : "image");
    this._renderButtons();
    this._renderEditorState();
    this._fitImage();
    this._revealChosen("nearest");
  }

  // What a button does in the open tab and scope. Its row and its key on the image both show
  // this. `state` is one of the image's and `words` say it in full. `labels` are for the row,
  // one for each gesture that has something. `missing` is the trigger that isn't there.
  _look(id) {
    const missing = this._missing(id);
    if (this._tab !== "triggers" && this._isSwitch(id)) {
      const words = this._switchText(id);
      return { state: "switch", words, labels: [{ text: words, cls: "", problems: [] }], missing, icon: this._targetIcon(this._targetOf(id)) };
    }
    const label = (text, cls, where) => ({ text, cls, problems: (this._cfg.problems || []).filter((p) => p.where === where).map((p) => p.text) });
    const labelOf = (gesture) => {
      if (this._tab === "triggers") return this._triggersOf(id, gesture)?.length ? label(gesture, "bound", `bindings.${id}.${gesture}`) : null;
      const scope = [this._scope, GLOBAL].find((s) => this._actionsOf(id, gesture, s)?.length);
      if (!scope) return null;
      const own = scope === this._scope;
      return label(own ? gesture : `global ${gesture}`, own ? "bound" : "shared", `mappings.${scope}.${id}.${gesture}`);
    };
    const labels = Object.keys(GESTURES).map(labelOf).filter(Boolean);
    const problems = labels.flatMap((l) => l.problems);
    const state = labels.some((l) => l.cls === "bound") ? "set" : labels.length ? "global" : "";
    const words = this._tab === "triggers" ? (state ? "A trigger is set" : "No trigger is set")
      : { set: "An action is set", global: "Runs its global action", "": "No action is set" }[state];
    return problems.length ? { state: "bad", words: problems.join("; "), labels, missing } : { state, words, labels, missing };
  }

  _renderButtons() {
    const { bhead, viewBtn, blist } = this._els;
    const { groups, buttons } = this._cfg.remote;
    const own = this._cfg.own_buttons || [];
    bhead.textContent = `Buttons on ${this._cfg.name}`;
    viewBtn.hidden = !this._image;
    viewBtn.textContent = this._asList ? "Show image" : "Show list";
    const rows = (ids) => buttons.filter((b) => ids.includes(b.id)).map((b) => this._buttonRow(b));
    this._ownList.replaceChildren(...rows(own));
    if (!this._showsImage()) {
      blist.replaceChildren(...groups.flatMap((group) => {
        const ids = buttons.filter((b) => b.group === group.id).map((b) => b.id);
        if (!ids.length) return [];
        return [h("h4", {}, group.label), ...(own.includes(ids[0]) ? [this._ownSortable] : rows(ids))];
      }));
      return;
    }
    const { box, aside, sampleKey } = this._image;
    const ownGroup = groups.find((g) => buttons.some((b) => b.group === g.id && own.includes(b.id)));
    aside.replaceChildren(...(ownGroup ? [h("h4", {}, ownGroup.label), this._ownSortable] : []), h("h4", {}, "On the image"),
      h("div", { class: "legend" }, (LEGEND[this._tab] || []).map(([mark, words]) => h("span", {}, sampleKey(mark), words))));
    // It stays where it is, so that a key keeps its focus.
    if (box.parentNode !== blist) blist.replaceChildren(box);
  }

  _buttonRow(b) {
    if (this._isNaming("button", b.id)) return h("div", { class: "item", "data-button": b.id }, this._nameRow());
    const { labels, missing } = this._look(b.id);
    const own = this._tab === "triggers" && (this._cfg.own_buttons || []).includes(b.id);
    const chosen = this._button === b.id;
    return h("div", { class: `item ${chosen ? "sel" : ""}`, "data-button": b.id, onClick: () => this._pickButton(b.id) },
      own && this._cfg.own_buttons.length > 1 ? this._handle() : null,
      h("span", { class: "words" }, h("span", { class: "name" }, b.label), h("span", { class: "labels" },
        chosen ? h("span", { class: "note unsaved", hidden: true }, "Unsaved changes") : null,
        labels.map(({ text, cls, problems }) => (problems.length
          ? h("span", { class: "chip bad", title: problems.join("; "), "data-problem": text }, h("ha-icon", { icon: "mdi:alert-circle" }), text)
          : h("span", { class: `chip ${cls}`.trim() }, text))),
        missing && labels.length ? this._missingChip(missing) : null)), // it does something, but not yet from the remote
      own ? this._moreMenu(b.label, {
        Rename: { icon: "mdi:rename-box", run: () => this._startNaming("button", "rename", b.id, b.label) },
        Delete: { icon: "mdi:delete", danger: true, run: () => this._deleteButton(b) },
      }) : null);
  }

  // The ring around a key says what is open beside the image. On a narrow screen nothing is.
  _markImage() {
    if (!this._cfg || !this._showsImage() || this._tab === "activities") return;
    this._image.view.mark(Object.fromEntries(this._cfg.remote.buttons.map(({ id }) => {
      const { state, words, labels, missing, icon } = this._look(id);
      const open = id === this._button;
      // The outline says whether a trigger is missing, in both tabs. The colour is for actions.
      const says = missing && (this._tab === "actions" || labels.length);
      return [id, { state: this._tab === "triggers" && state === "set" ? "" : state, icon, untriggered: !!missing, words: says ? `${words}, ${missing}` : words, chosen: open && !this._narrow, unsaved: open && this._buttonDirty() }];
    })));
  }

  // As high as the window has room for, but never too small to read or to use. Then it
  // scrolls, with the list on a wide screen and with the page on a narrow one. It also leaves
  // room for what is beside it, unless there is too little for both.
  _fitImage() {
    const { blist } = this._els || {};
    if (!blist?.clientWidth || !this._showsImage()) return;
    const { view } = this._image;
    const above = blist.getBoundingClientRect().top - this._els.content.getBoundingClientRect().top + blist.parentNode.scrollTop;
    const height = window.innerHeight - (this._listTop || 0) - above - 33; // the edge of the card and the space below it
    const beside = view.limits({ width: blist.clientWidth - ASIDE.width - ASIDE.gap, height });
    const { least, normal, most } = beside.least < beside.most ? beside : view.limits({ width: blist.clientWidth, height });
    const scale = this._narrow ? normal : Math.min(most, Math.max(least, Math.min(normal, height / view.heightAt(1))));
    if (Math.abs(scale - view.scale) > 0.001) view.scale = scale;
  }

  _triggerNote(gesture) {
    if (gesture === "press") return "What counts as this button being pressed, in any activity.";
    const both = this._draft.hold.length ? " If the trigger for Press also fires when you hold the button, both run." : "";
    return `What counts as this button being held, in any activity.${both}`;
  }

  // What happens when nothing is set for a gesture here.
  _actionNote(gesture) {
    if (this._draft[gesture].length) return "";
    if (this._scope !== GLOBAL && this._actionsOf(this._button, gesture, GLOBAL)?.length) return `Nothing is set here, so the global ${GESTURES[gesture]} actions run.`;
    return gesture === "hold" ? "Nothing is set, so holding it does the same as a press." : "Nothing is set.";
  }

  _renderEditorState() {
    const e = this._els;
    const def = this._buttonDef();
    const dirty = this._buttonDirty();
    e.eform.parentElement.classList.toggle("dirty", dirty);
    const mark = e.blist.querySelector(".unsaved");
    if (mark) mark.hidden = !dirty;
    this._markImage();
    e.emsg.hidden = !!def;
    e.eform.hidden = !def;
    e.ename.textContent = def ? `${def.label} on ${this._cfg.name}` : "Editor";
    const missing = def ? this._missing(def.id) : "";
    e.echip.replaceChildren(...(missing === "no trigger" ? [this._missingChip(missing)] : []));
    if (!def) return;
    const onTriggers = this._tab === "triggers";
    const isSwitch = !onTriggers && this._isSwitch(this._button);
    e.triggers.hidden = !onTriggers;
    e.actions.hidden = onTriggers || isSwitch;
    e.saveBar.hidden = isSwitch;
    e.switchNote.hidden = !isSwitch;
    e.switchNote.replaceChildren(...(isSwitch ? [
      h("p", {}, this._targetOf(this._button) === HELP ? HELP_TEXT
        : `Switches to ${this._targetName(this._targetOf(this._button))}, from any state. It runs no actions.`),
      h("button", { class: "secondary", onClick: () => this._goTo({ tab: "activities", activity: this._targetOf(this._button) }) }, "Change it in Activities"),
    ] : []));
    const inActivity = this._scope !== GLOBAL;
    const where = inActivity ? this._activityName(this._scope) : GLOBAL_NAME;
    e.actHead.textContent = `Actions in ${where}`;
    e.actNote.hidden = inActivity;
    for (const [gesture, { chip, note, error }] of Object.entries(this._parts[this._kind()])) {
      const lacks = missing === this._missingFor(gesture);
      chip.replaceChildren(...(lacks ? [this._missingChip(missing)] : []));
      note.replaceChildren(onTriggers ? this._triggerNote(gesture) : this._actionNote(gesture), ...(lacks && !onTriggers
        ? [" ", h("button", { class: "link", onClick: () => this._goTo({ tab: "triggers", button: this._button }) }, "Set it in Triggers")] : []));
      note.hidden = !note.textContent;
      error.textContent = this._errors[gesture];
    }
    const state = this._busy ? "Saving..." : this._refused ? "Nothing was saved. See above."
      : dirty ? "Unsaved changes" : this._status;
    this._showSaveBar(e.saveBar, `${def.label}: ${onTriggers ? "triggers" : `actions in ${where}`}`, state,
      onTriggers ? "Save triggers" : "Save actions", dirty);
  }
}

customElements.define(TAG, QlickPanel);
