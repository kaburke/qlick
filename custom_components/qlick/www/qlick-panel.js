/* Qlick setup panel.
 * Plain JavaScript, no build step. A page in Home Assistant's sidebar: choose a
 * remote, then one of three tabs. Activities: what the remote can switch to, the
 * buttons that do it, the devices each activity needs, and what runs when it starts and
 * ends. Actions: what each button does, in one activity or globally. Triggers: what
 * counts as a press, which is the same in every activity, and the buttons you add to
 * the remote yourself. The trigger and action editors are Home Assistant's own
 * (ha-selector). Triggers and actions are saved when you press Save; everything else in
 * the Activities tab is saved as you change it.
 */

const TAG = "qlick-panel";
const GLOBAL = "global"; // the scope used when the current activity has nothing for a button
const GLOBAL_NAME = "Global (except Off)";
const TABS = [["activities", "Activities"], ["actions", "Actions"], ["triggers", "Triggers"]];
// The kinds of entity an activity can turn on and off.
const DEVICE_DOMAINS = ["media_player", "remote", "switch", "input_boolean", "light", "fan", "climate", "humidifier"];
// The two action lists of an activity: when each runs, and what to say about it.
const PHASES = {
  startup: ["When it starts", "Runs last, once the devices are on and ready."],
  shutdown: ["When it ends", "Runs first, before any device is turned off."],
};
const FIRST_DELAY = 5000; // ms; what a delay starts from when you choose it
const LAST_REMOTE_KEY = "qlick.lastRemote";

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
  select, input {
    font: inherit; padding: 6px 8px; border-radius: 8px; min-width: 200px;
    border: 1px solid var(--divider-color); background: var(--card-background-color);
    color: var(--primary-text-color);
  }
  .tabs { display: flex; gap: 4px; margin-bottom: 16px; border-bottom: 1px solid var(--divider-color); }
  .tabs button { background: none; color: var(--secondary-text-color); border-radius: 0; padding: 8px 16px;
    border-bottom: 2px solid transparent; margin-bottom: -1px; }
  .tabs button[aria-selected="true"] { color: var(--primary-color); border-bottom-color: var(--primary-color); font-weight: 500; }
  .arow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 0; border-bottom: 1px solid var(--divider-color); }
  .arow .name { flex: 1; min-width: 140px; overflow-wrap: anywhere; font-weight: 500; }
  .etools { margin-bottom: 8px; }
  .etools, .bar .naming { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; border-bottom: none; padding: 0; }
  .arow .sw { flex: 2; min-width: 260px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .arow select { min-width: 140px; }
  .swbtn { display: inline-flex; align-items: center; gap: 6px; padding: 3px 4px 3px 10px; border-radius: 8px;
    background: color-mix(in srgb, var(--primary-color) 20%, transparent); }
  .swbtn .remove { background: none; color: inherit; padding: 0 6px; font-size: 1.1em; line-height: 1.2; }
  .arow .devices { flex: 1 1 100%; max-width: 560px; }
  .ready { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 6px; }
  .ready .dev { flex: 1; min-width: 140px; overflow-wrap: anywhere; }
  .arow .ready input { width: 90px; min-width: 0; flex: none; }
  .phases { flex: 1 1 100%; display: flex; gap: 8px; flex-wrap: wrap; }
  .phases .bad { color: var(--error-color, #db4437); }
  .phases [aria-expanded="true"] { outline: 2px solid var(--primary-color); }
  .phasebox { flex: 1 1 100%; min-width: 0; padding: 12px; box-sizing: border-box; border: 1px solid var(--divider-color); border-radius: 8px; }
  .phasebox .row { margin: 8px 0; }
  .arow .tools { display: flex; gap: 8px; min-width: 176px; }
  .card { background: var(--card-background-color); border-radius: 12px; padding: 16px;
          box-shadow: var(--ha-card-box-shadow, none); border: 1px solid var(--divider-color); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
  section { min-width: 0; }
  .item {
    display: flex; align-items: center; gap: 6px; padding: 4px 8px; margin-bottom: 4px;
    border: 1px solid var(--divider-color); border-radius: 8px; cursor: pointer;
  }
  .item.sel { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .item .name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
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
  .import .rows { max-height: 360px; overflow: auto; margin-top: 8px; border: 1px solid var(--divider-color); border-radius: 8px; }
  .import .irow { display: flex; align-items: center; gap: 8px; padding: 4px 8px; border-bottom: 1px solid var(--divider-color); }
  .import .irow:last-child { border-bottom: none; }
  .import .irow .lbl { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .import .irow select { min-width: 160px; flex: 0 0 auto; }
  .import .irow.setalready .lbl::after { content: " (already set)"; color: var(--secondary-text-color); font-size: 0.85em; }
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
const copy = (v) => JSON.parse(JSON.stringify(v ?? []));

const remember = (id) => {
  try {
    window.localStorage.setItem(LAST_REMOTE_KEY, id);
  } catch (_) {
    /* storage can be unavailable; remembering the remote is only a convenience */
  }
};
const recall = () => {
  try {
    return window.localStorage.getItem(LAST_REMOTE_KEY);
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
    this._draft = { triggers: [], actions: [] };
    this._saved = { triggers: [], actions: [] };
    this._errors = { general: "", trigger: "", action: "" };
    this._status = "";
    this._busy = false;
    this._built = false;
    this._narrow = false;
    this._hair = [];
    this._imp = null;
    this._tab = "activities";
    this._scope = GLOBAL;
    this._naming = null;
    this._deviceSels = new Map(); // the device editor of each activity, by its id
    this._open = null; // the startup or shutdown being edited: see _openPhase
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) {
      this._built = true;
      this._build();
    }
    for (const el of [this._trigSel, this._actSel, this._phaseSel, this._menu, ...this._deviceSels.values()]) if (el) el.hass = hass;
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menu) this._menu.narrow = value;
  }

  set route(value) {
    this._route = value;
  }

  set panel(value) {
    this._panel = value;
  }

  // -- state helpers ---------------------------------------------------------

  _dirty() {
    return this._buttonDirty() || this._phaseDirty();
  }

  _phaseDirty() {
    return !!this._open && !same(this._open.draft, this._open.saved);
  }

  _buttonDirty() {
    return !same(this._draft.triggers, this._saved.triggers) || !same(this._draft.actions, this._saved.actions);
  }

  _buttonDef() {
    return (this._cfg?.remote?.buttons || []).find((b) => b.id === this._button);
  }

  _errorText(err) {
    return err?.message || err?.code || JSON.stringify(err);
  }

  _canLeave() {
    return !this._dirty() || window.confirm("You have unsaved changes. Discard them?");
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
      acts: h("div", { class: "card acts", hidden: true }),
      bar: h("div", { class: "pick bar", hidden: true }),
      empty: h("div", { class: "empty", hidden: true }),
      importBtn: h("button", { class: "secondary importbtn", hidden: true, onClick: () => this._toggleImport() }, "Import triggers from HAIR"),
      imp: h("div", { class: "card import", hidden: true }),
      banner: h("div", { class: "banner", hidden: true }),
      problems: h("div"),
      content: h("div", { hidden: true }),
      bhead: h("h3", {}, "Buttons"),
      blist: h("div"),
      ehead: h("h3", {}, "Editor"),
      etools: h("div", { class: "etools", hidden: true }),
      emsg: h("div", { class: "note" }, "Choose a button to set what it does."),
      eform: h("div", { hidden: true }),
      trigHold: h("div"),
      trigErr: h("div", { class: "error" }),
      actHead: h("h4"),
      actNote: h("div", { class: "note" }),
      trigBox: h("div"),
      actBox: h("div"),
      switchNote: h("div", { class: "switches" }),
      saveRow: h("div", { class: "row" }),
      actHold: h("div"),
      actErr: h("div", { class: "error" }),
      save: h("button", { onClick: () => this._save() }, "Save"),
      revert: h("button", { class: "secondary", onClick: () => this._revert() }, "Revert"),
      status: h("span", { class: "note" }),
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
    e.trigBox.append(
      h("h4", {}, "Trigger: what counts as this button being pressed, in any activity"),
      e.trigHold,
      e.trigErr
    );
    e.actBox.append(e.actHead, e.actNote, e.actHold, e.actErr);
    e.saveRow.append(e.save, e.revert, e.status);
    e.eform.append(e.trigBox, e.actBox, e.switchNote, e.saveRow);
    e.content.append(
      h(
        "div",
        { class: "grid" },
        h("section", { class: "card" }, e.bhead, e.blist),
        h("section", { class: "card" }, e.ehead, e.etools, e.emsg, e.eform)
      )
    );
    this._root.append(
      h("header", {}, e.menuHold, h("h1", {}, "Qlick")),
      h("main", {}, e.banner, e.pick, e.tabs, e.empty, e.problems, e.acts, e.bar, e.imp, e.content)
    );
    this._addMenuButton();
    await this._ensureEditors();
    this._trigSel = this._makeDraftSelector("Trigger", { trigger: {} }, "triggers");
    this._actSel = this._makeDraftSelector("Action", { action: {} }, "actions");
    e.trigHold.append(this._trigSel);
    e.actHold.append(this._actSel);
    this._phaseSel = this._makeSelector("Actions", { action: {} }, (value) => this._editPhase(value));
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
        const resolver = document.createElement("partial-panel-resolver");
        const routes = resolver.getRoutes?.([{ component_name: "config", url_path: "qlick-preload" }]);
        await routes?.routes?.["qlick-preload"]?.load?.();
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
      onValue(value);
    });
    return el;
  }

  // An editor of the button that is open. Its value is a draft until Save.
  _makeDraftSelector(label, selector, key) {
    return this._makeSelector(label, selector, (value) => {
      this._draft[key] = value;
      this._status = "";
      this._renderEditorState();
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
    const wanted = recall();
    const start = this._remotes.find((r) => r.id === wanted) || this._remotes[0];
    e.select.value = start.id;
    await this._openRemote(start.id);
    await this._refreshHair();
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
    this._deviceSels.clear();
    this._open = null;
    this._closeImport();
    remember(id);
    this._button = null;
    this._scope = GLOBAL;
    this._naming = null;
    this._loadDraft();
    const meta = this._remotes.find((r) => r.id === id);
    this._els.model.textContent = meta?.model_name || "";
    this._renderAll();
    return true;
  }

  async _onPickRemote() {
    const id = this._els.select.value;
    if (id === this._remoteId) return;
    if (!this._canLeave()) {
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
    this._errors.general = text;
    if (this._els) {
      this._els.banner.textContent = text;
      this._els.banner.hidden = !text;
    }
  }

  // -- importing triggers from HAIR ---------------------------------------------------

  async _refreshHair() {
    try {
      this._hair = (await this._hass.callWS({ type: "qlick/hair/remotes" })).remotes || [];
    } catch (err) {
      this._hair = [];
    }
    this._els.importBtn.hidden = this._hair.length === 0;
    if (!this._hair.length) this._closeImport();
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
    if (!this._canLeave()) return;
    await this._refreshHair();
    if (!this._hair.length) return;
    this._imp = { hairId: this._hair[0].id, picks: {}, message: "", failed: {} };
    await this._proposeImport();
  }

  async _proposeImport() {
    const imp = this._imp;
    imp.message = "";
    imp.failed = {};
    try {
      const { matches } = await this._hass.callWS({
        type: "qlick/hair/propose", remote_id: this._remoteId, hair_id: imp.hairId,
      });
      const bound = this._cfg.bindings || {};
      // Start from what matched by name. Leave buttons that already have a trigger alone.
      imp.picks = {};
      for (const [button, entity] of Object.entries(matches || {})) {
        if (!bound[button]?.length) imp.picks[button] = entity;
      }
    } catch (err) {
      imp.picks = {};
      imp.message = this._errorText(err);
    }
    this._renderImport();
  }

  _renderImport() {
    const imp = this._imp;
    const box = this._els.imp;
    if (!imp) {
      box.hidden = true;
      return;
    }
    const hair = this._hair.find((r) => r.id === imp.hairId) || this._hair[0];
    const bound = this._cfg.bindings || {};
    const remoteSel = h("select", { class: "hair-remote", onChange: (ev) => { imp.hairId = ev.target.value; this._proposeImport(); } },
      ...this._hair.map((r) => h("option", { value: r.id }, r.name)));
    remoteSel.value = hair.id;
    const rows = [];
    for (const b of this._cfg.remote.buttons) {
      const sel = h("select", { "data-button": b.id, onChange: (ev) => { imp.picks[b.id] = ev.target.value; this._renderImportCount(); } },
        h("option", { value: "" }, "none"),
        ...hair.triggers.map((t) => h("option", { value: t.entity_id }, t.name)));
      sel.value = imp.picks[b.id] || "";
      const note = imp.failed[b.id];
      rows.push(h("div", { class: `irow ${bound[b.id]?.length ? "setalready" : ""}` },
        h("span", { class: "lbl" }, b.label), sel, note ? h("span", { class: "error" }, note) : null));
    }
    this._els.impCount = h("button", { class: "go", onClick: () => this._runImport() }, "Import");
    box.replaceChildren(
      h("h3", {}, "Import triggers from HAIR"),
      h("div", { class: "note" }, "Pick a HAIR remote. Qlick matches its triggers to this remote's buttons by name. Check the matches, correct any, and import. Nothing changes until you press Import."),
      h("div", { class: "row" }, h("label", {}, "HAIR remote"), remoteSel),
      imp.message ? h("div", { class: "error" }, imp.message) : null,
      h("div", { class: "rows" }, rows),
      h("div", { class: "row" }, this._els.impCount,
        h("button", { class: "secondary", onClick: () => this._closeImport() }, "Cancel"),
        h("span", { class: "note impstatus" })),
    );
    box.hidden = false;
    this._renderImportCount();
  }

  _renderImportCount() {
    const n = Object.values(this._imp.picks).filter(Boolean).length;
    this._els.impCount.textContent = n === 1 ? "Import 1 trigger" : `Import ${n} triggers`;
    this._els.impCount.disabled = n === 0 || this._busy;
  }

  async _runImport() {
    const imp = this._imp;
    if (!imp || this._busy) return;
    const picks = Object.fromEntries(Object.entries(imp.picks).filter(([, v]) => v));
    this._busy = true;
    this._renderImportCount();
    try {
      const reply = await this._hass.callWS({
        type: "qlick/hair/import", remote_id: this._remoteId, hair_id: imp.hairId, picks,
      });
      const failed = reply.failed || {};
      const { failed: _drop, ...cfg } = reply;
      this._cfg = cfg;
      this._loadDraft();
      this._renderAll();
      const done = Object.keys(picks).length - Object.keys(failed).length;
      if (Object.keys(failed).length) {
        imp.failed = failed;
        imp.picks = Object.fromEntries(Object.entries(picks).filter(([b]) => failed[b]));
        imp.message = `Imported ${done}. ${Object.keys(failed).length} could not be imported; see below.`;
        this._busy = false;
        this._renderImport();
        return;
      }
      this._closeImport();
      this._status = `Imported ${done} trigger${done === 1 ? "" : "s"} from HAIR.`;
      this._renderEditorState();
      this._setGeneral("");
      this._els.banner.textContent = this._status;
      this._els.banner.hidden = false;
    } catch (err) {
      imp.message = this._errorText(err);
      this._busy = false;
      this._renderImport();
      return;
    }
    this._busy = false;
  }

  // -- activities ------------------------------------------------------------------

  _activities() {
    return this._cfg?.activities || [];
  }

  _activityName(id) {
    return this._activities().find((a) => a.id === id)?.name || id;
  }

  // What a button runs in one scope: an action list, or undefined.
  _actionsOf(button, scope) {
    return this._cfg?.mappings?.[button]?.actions?.[scope];
  }

  // What a button switches to: an activity id, or null for Off.
  _targetOf(button) {
    return this._cfg.mappings[button].switch;
  }

  // The name of what a button switches to: an activity, or Off (null).
  _targetName(target) {
    return target === null ? "Off" : this._activityName(target);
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

  // The editor of an activity's devices. It is kept, so that it does not lose its place
  // when the tab is drawn again. The order is the order they are turned on.
  _devicesOf(activity) {
    let el = this._deviceSels.get(activity.id);
    if (!el) {
      el = this._makeSelector("Devices to turn on", { entity: { multiple: true, reorder: true, filter: { domain: DEVICE_DOMAINS } } },
        (value) => this._change({ type: "qlick/devices/set", activity_id: activity.id, devices: value.map((id) => ({ entity_id: id })) }));
      this._deviceSels.set(activity.id, el);
    }
    const saved = (activity.devices || []).map((d) => d.entity_id);
    if (!same(el.value, saved)) el.value = saved;
    return h("div", { class: "devices" }, el,
      saved.length ? h("h4", {}, "After Qlick turned it on, a device is ready") : null,
      (activity.devices || []).map((d) => this._readyRow(activity.id, d)));
  }

  // When one device is ready after being turned on.
  _readyRow(activityId, { entity_id: entityId, ready = "at_once" }) {
    const name = this._entityName(entityId);
    const state = this._state(entityId);
    const reports = !!state && !state.attributes?.assumed_state;
    const delayed = typeof ready === "number";
    const select = h("select", { "data-focus": `${activityId}/${entityId}`, "aria-label": `When ${name} is ready`,
      onChange: (ev) => this._setReady(activityId, entityId, ev.target.value === "delay" ? FIRST_DELAY : ev.target.value) },
      h("option", { value: "at_once" }, "at once"),
      reports || ready === "when_on" ? h("option", { value: "when_on" }, "when Home Assistant reports it is on") : null,
      h("option", { value: "delay" }, "after a delay"));
    select.value = delayed ? "delay" : ready;
    const seconds = h("span", { class: "note" });
    const show = (ms) => { seconds.textContent = `ms = ${ms / 1000} s`; };
    if (delayed) show(ready);
    return h("div", { class: "ready", "data-device": entityId },
      h("span", { class: "dev" }, name), select,
      delayed ? h("input", { type: "number", min: 1, max: 300000, step: 1, value: ready, "aria-label": `Delay for ${name} in milliseconds`,
        onInput: (ev) => show(Number(ev.target.value)),
        onChange: (ev) => this._setReady(activityId, entityId, Number(ev.target.value), false) }) : null,
      delayed ? seconds : null);
  }

  // The devices that are not changed are sent without a rule, so they keep theirs.
  _setReady(activityId, entityId, ready, redraw = true) {
    const devices = this._activity(activityId).devices.map((d) => ({
      entity_id: d.entity_id, ...(d.entity_id === entityId ? { ready } : {}),
    }));
    return this._change({ type: "qlick/devices/set", activity_id: activityId, devices }, redraw);
  }

  _label(button) {
    return this._cfg.remote.buttons.find((b) => b.id === button)?.label || button;
  }

  _addSwitch(target, button) {
    const hasActions = !!this._cfg.mappings?.[button]?.actions;
    const question = `"${this._label(button)}" has actions. Making it switch to ${this._targetName(target)} deletes them, in every activity. Continue?`;
    if (hasActions && !window.confirm(question)) {
      this._renderAll();
      return;
    }
    return this._change({ type: "qlick/switch/set", button, target });
  }

  // Save one change made in the Activities tab. A field that already shows its new value
  // does not need a redraw, which would take away what the user is about to click.
  async _change(msg, redraw = true) {
    let ok = false;
    if (!this._busy) {
      this._busy = true;
      ok = await this._call(msg);
      this._busy = false;
      this._loadDraft();
    }
    if (redraw || !ok) this._renderAll();
  }

  // -- what an activity runs when it starts and ends --------------------------------

  // Open the editor of one action list. Only one is open at a time.
  _openPhase({ activity, phase }) {
    const saved = copy(this._activity(activity)?.[phase]);
    this._open = { activity, phase, saved, draft: copy(saved), error: "", status: "", player: "", input: "" };
    this._phaseSel.value = this._open.draft;
  }

  _editPhase(actions) {
    if (!this._open) return;
    Object.assign(this._open, { draft: actions, status: "" });
    this._phaseSel.value = actions;
    this._renderPhaseState();
  }

  async _savePhase() {
    const open = this._open;
    if (!open || this._busy) return;
    this._busy = true;
    this._renderPhaseState();
    const actions = copy(open.draft);
    const ok = await this._call({ type: "qlick/activity_actions/set", activity_id: open.activity, phase: open.phase, actions });
    this._busy = false;
    open.error = ok ? "" : this._errors.general;
    if (ok) Object.assign(open, { saved: actions, status: "Saved." });
    else this._setGeneral("");
    this._renderAll();
  }

  _phasesOf(activity) {
    const isOpen = (phase) => this._open?.activity === activity.id && this._open.phase === phase;
    const buttons = Object.entries(PHASES).map(([phase, [title]]) => {
      const steps = activity[phase]?.length || 0;
      const problems = (this._cfg.problems || []).filter((p) => p.where === `activities.${activity.id}.${phase}`);
      return h("button", { class: `secondary ${problems.length ? "bad" : ""}`.trim(), "data-phase": phase, "data-focus": `${activity.id}/${phase}`,
        "aria-expanded": String(isOpen(phase)), title: problems.map((p) => p.text).join("; "),
        onClick: () => this._goTo({ open: isOpen(phase) ? null : { activity: activity.id, phase } }) },
        `${title}: ${steps ? `${steps} step${steps === 1 ? "" : "s"}` : "nothing"}`);
    });
    return [
      h("div", { class: "phases" }, buttons),
      this._open?.activity === activity.id ? this._phaseBox(activity) : null,
    ];
  }

  _phaseBox(activity) {
    const [title, note] = PHASES[this._open.phase];
    this._phaseEls = {
      error: h("div", { class: "error" }),
      save: h("button", { class: "savephase", onClick: () => this._savePhase() }, "Save"),
      revert: h("button", { class: "secondary revertphase", onClick: () => { this._openPhase(this._open); this._renderPhaseState(); } }, "Revert"),
      status: h("span", { class: "note" }),
    };
    const { error, save, revert, status } = this._phaseEls;
    this._renderPhaseState();
    return h("div", { class: "phasebox" },
      h("h4", {}, title), h("div", { class: "note" }, note),
      this._open.phase === "startup" ? this._inputShortcut(activity) : null,
      this._phaseSel, error, h("div", { class: "row" }, save, revert, status));
  }

  _renderPhaseState() {
    if (!this._open || !this._phaseEls) return;
    const { error, save, revert, status } = this._phaseEls;
    const dirty = this._phaseDirty();
    error.textContent = this._open.error;
    save.disabled = revert.disabled = !dirty || this._busy;
    status.textContent = this._busy ? "Saving..." : dirty ? "Unsaved changes." : this._open.status;
  }

  // Adds a "Select input" step, from the inputs that the activity's devices list.
  _inputShortcut(activity) {
    const open = this._open;
    const inputs = (id) => this._state(id)?.attributes?.source_list || [];
    const ids = (activity.devices || []).map((d) => d.entity_id).filter((id) => id.startsWith("media_player."));
    const players = ids.filter((id) => inputs(id).length);
    if (!players.length) {
      return ids.length ? h("div", { class: "note" }, "No media player here lists its inputs now, so there are none to choose from. Some only do while they are on.") : null;
    }
    if (!players.includes(open.player)) open.player = players[0];
    const player = h("select", { class: "player", "aria-label": "Media player",
      onChange: (ev) => { open.player = ev.target.value; fill(); } },
      players.map((id) => h("option", { value: id }, this._entityName(id))));
    player.value = open.player;
    const input = h("select", { class: "input", "aria-label": "Input", onChange: (ev) => { open.input = ev.target.value; } });
    const fill = () => {
      const names = inputs(open.player);
      if (!names.includes(open.input)) open.input = names[0];
      input.replaceChildren(...names.map((name) => h("option", { value: name }, name)));
      input.value = open.input;
    };
    fill();
    return h("div", { class: "row shortcut" }, h("span", {}, "Set input:"), player, input,
      h("button", { class: "secondary addinput", onClick: () => this._editPhase([...open.draft,
        { action: "qlick.select_input", data: { entity_id: open.player, input: open.input } }]) }, "Add"));
  }

  // Start naming a new activity or button (no id), or renaming an existing one.
  _startNaming(kind, id = null, value = "") {
    this._naming = { kind, id, value, error: "" };
    this._renderNaming();
  }

  _stopNaming() {
    this._naming = null;
    this._renderNaming();
  }

  _renderNaming() {
    this._renderActivities();
    this._renderBar();
    this._renderEditorState();
    this._root.querySelector(".naming input")?.focus();
  }

  // What is being named, if it is of this kind.
  _namingOf(kind) {
    return this._naming?.kind === kind ? this._naming : null;
  }

  async _saveName() {
    const naming = this._naming;
    if (!naming || this._busy) return;
    this._busy = true;
    const { kind, id, value: name } = naming;
    const before = this._cfg.own_buttons || [];
    const ok = await this._call(id
      ? { type: `qlick/${kind}/rename`, [kind === "button" ? "button" : "activity_id"]: id, name }
      : { type: `qlick/${kind}/add`, name });
    this._busy = false;
    if (!ok) {
      naming.error = this._errors.general;
      this._setGeneral("");
      this._renderNaming();
      return;
    }
    this._naming = null;
    // Open a new button, so its trigger can be set next.
    const added = kind === "button" && !id && this._cfg.own_buttons.find((b) => !before.includes(b));
    if (added) {
      this._button = added;
      this._loadDraft();
    }
    this._renderAll();
  }

  _newButton() {
    if (!this._canLeave()) return;
    this._loadDraft();
    this._closeImport();
    this._startNaming("button");
  }

  async _deleteButton(button) {
    if (this._busy) return;
    if (!window.confirm(`Delete the button "${button.label}", its triggers and what it does?`)) return;
    this._busy = true;
    const ok = await this._call({ type: "qlick/button/delete", button: button.id });
    this._busy = false;
    if (ok) {
      this._button = null;
      this._loadDraft();
    }
    this._renderAll();
  }

  async _deleteActivity(activity) {
    if (this._busy) return;
    if (!window.confirm(`Delete the activity "${activity.name}", its actions and the switches to it?`)) return;
    this._busy = true;
    const ok = await this._call({ type: "qlick/activity/delete", activity_id: activity.id });
    this._busy = false;
    if (ok && this._scope === activity.id) this._scope = GLOBAL;
    if (ok && this._open?.activity === activity.id) this._open = null;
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

  // Every change of tab, button, scope or open editor comes through here, so an unsaved
  // edit is never dropped without asking.
  async _goTo({ tab = this._tab, button = this._button, scope = this._scope, open = tab === this._tab ? this._open : null }) {
    const moves = tab !== this._tab || button !== this._button || scope !== this._scope
      || open?.activity !== this._open?.activity || open?.phase !== this._open?.phase;
    if (moves && !this._canLeave()) {
      this._renderBar();
      return;
    }
    await this._refreshProblems();
    if (moves) {
      if (tab !== this._tab) this._closeImport();
      this._naming = null;
      this._tab = tab;
      this._button = button;
      this._scope = scope;
      this._loadDraft();
      if (open) this._openPhase(open);
      else this._open = null;
    }
    this._renderAll();
  }

  _loadDraft() {
    this._errors.trigger = "";
    this._errors.action = "";
    this._status = "";
    if (!this._button || !this._cfg) {
      this._saved = { triggers: [], actions: [] };
    } else {
      this._saved = {
        triggers: copy(this._cfg.bindings?.[this._button]),
        actions: copy(this._actionsOf(this._button, this._scope)),
      };
    }
    this._draft = { triggers: copy(this._saved.triggers), actions: copy(this._saved.actions) };
    if (this._trigSel) this._trigSel.value = this._draft.triggers;
    if (this._actSel) this._actSel.value = this._draft.actions;
  }

  _revert() {
    this._loadDraft();
    this._renderEditorState();
  }

  // -- saving --------------------------------------------------------------------

  async _save() {
    if (this._busy || !this._button) return;
    this._busy = true;
    this._errors.trigger = "";
    this._errors.action = "";
    this._status = "";
    this._renderEditorState();
    let failed = false;
    if (!same(this._draft.triggers, this._saved.triggers)) {
      if (await this._call({ type: "qlick/binding/set", button: this._button, triggers: this._draft.triggers })) {
        this._saved.triggers = copy(this._draft.triggers);
      } else {
        this._errors.trigger = this._errors.general;
        this._setGeneral("");
        failed = true;
      }
    }
    if (!failed && !same(this._draft.actions, this._saved.actions)) {
      if (await this._call({ type: "qlick/actions/set", button: this._button, scope: this._scope, actions: this._draft.actions })) {
        this._saved.actions = copy(this._draft.actions);
      } else {
        this._errors.action = this._errors.general;
        this._setGeneral("");
        failed = true;
      }
    }
    if (!failed) this._status = "Saved.";
    this._busy = false;
    this._renderAll();
  }

  // -- drawing ---------------------------------------------------------------------

  _renderAll() {
    if (!this._cfg) return;
    const e = this._els;
    for (const tab of e.tabs.children) tab.setAttribute("aria-selected", String(tab.dataset.tab === this._tab));
    const onActivities = this._tab === "activities";
    e.acts.hidden = !onActivities;
    e.content.hidden = onActivities;
    this._renderProblems();
    this._renderActivities();
    this._renderBar();
    this._renderButtons();
    this._renderEditorState();
  }

  // What the button list and the editor below it are about.
  _renderBar() {
    const bar = this._els.bar;
    bar.hidden = this._tab === "activities";
    if (this._tab !== "actions") {
      const naming = this._namingOf("button");
      bar.replaceChildren(
        naming && !naming.id
          ? this._nameRow()
          : h("button", { class: "secondary newbutton", onClick: () => this._newButton() }, "New button"),
        this._els.importBtn);
      return;
    }
    const select = h("select", { id: "scope", onChange: (ev) => this._goTo({ scope: ev.target.value }) },
      h("option", { value: GLOBAL }, GLOBAL_NAME),
      ...this._activities().map((a) => h("option", { value: a.id }, a.name)));
    select.value = this._scope;
    bar.replaceChildren(h("label", { for: "scope" }, "Actions for"), select);
  }

  _renderActivities() {
    const box = this._els.acts;
    const naming = this._namingOf("activity");
    const focused = this._root.activeElement?.dataset?.focus;
    const rows = this._activities().map((a) => (naming?.id === a.id ? this._nameRow() : this._activityRow(a)));
    if (naming && !naming.id) rows.push(this._nameRow());
    box.replaceChildren(
      h("h3", {}, `Activities on ${this._cfg.name}`),
      h("div", { class: "note" }, "The buttons switch to the activity from any state, also from Off. They run no actions. The devices are turned on in this order when the activity starts, and off when it ends if Qlick turned them on. Drag them to change the order."),
      ...rows,
      this._activityRow(null),
      h("div", { class: "row" }, h("button", { class: "new", disabled: !!naming, onClick: () => this._startNaming("activity") }, "New activity")));
    if (focused) [...box.querySelectorAll("[data-focus]")].find((el) => el.dataset.focus === focused)?.focus();
  }

  // One activity, or Off (null), which cannot be renamed or deleted.
  _activityRow(activity) {
    const target = activity ? activity.id : null;
    const name = this._targetName(target);
    const { groups = [], buttons = [] } = this._cfg.remote || {};
    const chosen = buttons.filter((b) => this._isSwitch(b.id) && this._targetOf(b.id) === target);
    const free = buttons.filter((b) => !this._isSwitch(b.id));
    const select = h("select", { "aria-label": `Add a button that switches to ${name}`, onChange: (ev) => this._addSwitch(target, ev.target.value) },
      h("option", { value: "" }, "Add a button"),
      ...groups.map((g) => h("optgroup", { label: g.label },
        free.filter((b) => b.group === g.id).map((b) => h("option", { value: b.id }, b.label)))));
    return h("div", { class: "arow", "data-target": target ?? "off" },
      h("span", { class: "name" }, name),
      h("span", { class: "sw" },
        chosen.map((b) => h("span", { class: "swbtn", "data-switch": b.id },
          b.label,
          this._cfg.bindings?.[b.id]?.length ? null : this._noTrigger(),
          h("button", { class: "remove", title: "Remove", "aria-label": `${b.label} no longer switches to ${name}`,
            onClick: () => this._change({ type: "qlick/switch/clear", button: b.id }) }, "\u00d7"))),
        select),
      h("span", { class: "tools" }, activity ? [
        h("button", { class: "secondary rename", onClick: () => this._startNaming("activity", activity.id, activity.name) }, "Rename"),
        h("button", { class: "secondary delete", onClick: () => this._deleteActivity(activity) }, "Delete"),
      ] : []),
      activity ? this._devicesOf(activity) : null,
      activity ? this._phasesOf(activity) : null);
  }

  _nameRow() {
    const { kind, id, value, error } = this._naming;
    const button = kind === "button";
    return h("div", { class: "arow naming" },
      h("input", { value, "aria-label": button ? "Button name" : "Activity name", placeholder: button ? "Netflix" : "Watch TV", maxlength: 60,
        onInput: (ev) => { this._naming.value = ev.target.value; },
        onKeydown: (ev) => {
          if (ev.key === "Enter") this._saveName();
          else if (ev.key === "Escape") this._stopNaming();
        } }),
      h("button", { class: "ok", onClick: () => this._saveName() }, id ? "Rename" : "Add"),
      h("button", { class: "secondary cancel", onClick: () => this._stopNaming() }, "Cancel"),
      error ? h("span", { class: "error" }, error) : null);
  }

  _noTrigger() {
    return h("span", { class: "chip shared", title: "Pressing it on the remote does nothing until it has a trigger" }, "no trigger");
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
          ? `${this._activityName(p.scope)}, ${phase[0].toLowerCase()}: ${p.text}`
          : `${def ? def.label : p.button}${where}: ${p.text}`;
        if (!def) return h("div", { class: "banner", "data-problem": p.category }, line);
        const open = async () => {
          if (phase) await this._goTo({ tab: "activities", open: { activity: p.scope, phase: p.kind } });
          else if (p.kind === "trigger") await this._goTo({ tab: "triggers", button: p.button });
          else await this._goTo({ tab: "actions", button: p.button, scope: p.scope || this._scope });
          if (phase) this._root.querySelector(".phasebox")?.scrollIntoView({ block: "nearest" });
        };
        return h("div", {
          class: "banner link", role: "button", tabindex: "0", "data-problem": p.category,
          onClick: open,
          onKeydown: (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(); } },
        }, line);
      })
    );
  }

  _renderButtons() {
    const remote = this._cfg.remote || { buttons: [], groups: [] };
    const bindings = this._cfg.bindings || {};
    const problemFor = new Map();
    for (const p of this._cfg.problems || []) problemFor.set(p.where, [...(problemFor.get(p.where) || []), p]);
    this._els.bhead.textContent = `Buttons on ${this._cfg.name}`;
    const out = [];
    for (const group of remote.groups || []) {
      const buttons = remote.buttons.filter((b) => b.group === group.id);
      if (!buttons.length) continue;
      out.push(h("h4", {}, group.label));
      for (const b of buttons) {
        const chips = [];
        const bad = (kind) => problemFor.get(`${kind}.${b.id}`);
        const pill = (text, has, problem, cls, title) => {
          if (has && problem) {
            return h("span", { class: "chip bad", title: problem.map((p) => p.text).join("; "), "data-problem": text },
              h("ha-icon", { icon: "mdi:alert-circle" }), text);
          }
          return has ? h("span", { class: `chip ${cls}`.trim(), title }, text) : null;
        };
        const bound = !!bindings[b.id]?.length;
        const isSwitch = this._isSwitch(b.id);
        const has = !!this._actionsOf(b.id, this._scope)?.length;
        const falls = !has && !!this._actionsOf(b.id, GLOBAL)?.length;
        if (this._tab === "triggers") {
          chips.push(pill("set", bound, bad("bindings"), "bound", "A trigger is set"));
        } else {
          if (isSwitch) chips.push(h("span", { class: "chip" }, `switches to ${this._targetName(this._targetOf(b.id))}`));
          else if (falls) chips.push(pill("global", true, bad(`mappings.${GLOBAL}`), "shared", "Runs its global action"));
          else chips.push(pill("set", has, bad(`mappings.${this._scope}`), "bound", "An action is set"));
          if ((isSwitch || has || falls) && !bound) chips.push(this._noTrigger());
        }
        out.push(
          h(
            "div",
            { class: `item ${this._button === b.id ? "sel" : ""}`, "data-button": b.id, onClick: () => this._pickButton(b.id) },
            h("span", { class: "name" }, b.label),
            chips
          )
        );
      }
    }
    this._els.blist.replaceChildren(...out);
  }

  _renderEditorState() {
    const e = this._els;
    const def = this._buttonDef();
    e.emsg.hidden = !!def;
    e.eform.hidden = !def;
    const own = !!def && this._tab === "triggers" && (this._cfg.own_buttons || []).includes(def.id);
    e.etools.hidden = !own;
    e.etools.replaceChildren(...(!own ? [] : this._namingOf("button")?.id === def.id ? [this._nameRow()] : [
      h("button", { class: "secondary rename", onClick: () => this._startNaming("button", def.id, def.label) }, "Rename"),
      h("button", { class: "secondary delete", onClick: () => this._deleteButton(def) }, "Delete"),
    ]));
    if (!def) {
      e.ehead.textContent = "Editor";
      return;
    }
    e.ehead.textContent = `${def.label} on ${this._cfg.name}`;
    const onTriggers = this._tab === "triggers";
    const isSwitch = !onTriggers && this._isSwitch(this._button);
    e.trigBox.hidden = !onTriggers;
    e.actBox.hidden = onTriggers || isSwitch;
    e.saveRow.hidden = isSwitch;
    e.switchNote.hidden = !isSwitch;
    e.switchNote.replaceChildren(...(isSwitch ? [
      h("p", {}, `Switches to ${this._targetName(this._targetOf(this._button))}, from any state. It runs no actions.`),
      h("button", { class: "secondary", onClick: () => this._goTo({ tab: "activities" }) }, "Change it in Activities"),
    ] : []));
    const inActivity = this._scope !== GLOBAL;
    const hasGlobal = !!this._actionsOf(this._button, GLOBAL)?.length;
    e.actHead.textContent = `Action in ${inActivity ? this._activityName(this._scope) : GLOBAL_NAME}`;
    e.actNote.textContent = !inActivity
      ? "Runs in any activity that has no action of its own for this button."
      : hasGlobal && !this._draft.actions.length ? "Nothing is set here, so the global action runs." : "";
    e.trigErr.textContent = this._errors.trigger;
    e.actErr.textContent = this._errors.action;
    const dirty = this._buttonDirty();
    e.save.disabled = !dirty || this._busy;
    e.revert.disabled = !dirty || this._busy;
    e.status.textContent = this._busy ? "Saving..." : dirty ? "Unsaved changes." : this._status;
  }
}

customElements.define(TAG, QlickPanel);
