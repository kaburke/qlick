/* Qlick setup panel.
 * Plain JavaScript, no build step. A page in Home Assistant's sidebar: choose a
 * remote, choose one of its buttons, bind the button to a trigger, and choose
 * what it does. The trigger and action editors are Home Assistant's own
 * (ha-selector). Nothing is saved until you press Save.
 */

const TAG = "qlick-panel";
const GLOBAL = "global"; // the scope used when the current activity has nothing for a button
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
// A mapping is an action list, or { switch: <activity id, or null for Off> }. In a
// draft, switch is null when it is not a switch, and OFF when it switches to Off.
const OFF = "";
const isSwitch = (m) => !!m && !Array.isArray(m);
const isSet = (m) => isSwitch(m) || !!m?.length;
// What a draft would save. Its action list is kept while it is a switch, so changing
// back and forth loses nothing.
const mappingOf = (draft) => (draft.switch === null ? draft.actions : { switch: draft.switch || null });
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
    this._draft = { triggers: [], actions: [], switch: null };
    this._saved = { triggers: [], actions: [], switch: null };
    this._errors = { general: "", trigger: "", action: "" };
    this._status = "";
    this._busy = false;
    this._built = false;
    this._narrow = false;
    this._hair = [];
    this._imp = null;
    this._scope = GLOBAL;
    this._naming = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) {
      this._built = true;
      this._build();
    }
    for (const el of [this._trigSel, this._actSel, this._menu]) if (el) el.hass = hass;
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
    return !same(this._draft.triggers, this._saved.triggers) || !same(mappingOf(this._draft), mappingOf(this._saved));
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
      acts: h("div", { class: "pick acts", hidden: true }),
      empty: h("div", { class: "empty", hidden: true }),
      importBtn: h("button", { class: "secondary", hidden: true, onClick: () => this._toggleImport() }, "Import triggers from HAIR"),
      imp: h("div", { class: "card import", hidden: true }),
      banner: h("div", { class: "banner", hidden: true }),
      problems: h("div"),
      content: h("div", { hidden: true }),
      bhead: h("h3", {}, "Buttons"),
      blist: h("div"),
      ehead: h("h3", {}, "Editor"),
      emsg: h("div", { class: "note" }, "Choose a button to set what it does."),
      eform: h("div", { hidden: true }),
      trigHold: h("div"),
      trigErr: h("div", { class: "error" }),
      actHead: h("h4"),
      actNote: h("div", { class: "note" }),
      actKind: h("div", { class: "pick kind" }),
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
    e.pick.append(h("label", { for: "remote" }, "Remote"), e.select, e.model, e.importBtn);
    e.select.id = "remote";
    e.eform.append(
      h("h4", {}, "Trigger: what counts as this button being pressed"),
      e.trigHold,
      e.trigErr,
      e.actHead,
      e.actNote,
      e.actKind,
      e.actHold,
      e.actErr,
      h("div", { class: "row" }, e.save, e.revert, e.status)
    );
    e.content.append(
      h(
        "div",
        { class: "grid" },
        h("section", { class: "card" }, e.bhead, e.blist),
        h("section", { class: "card" }, e.ehead, e.emsg, e.eform)
      )
    );
    this._root.append(
      h("header", {}, e.menuHold, h("h1", {}, "Qlick")),
      h("main", {}, e.banner, e.pick, e.acts, e.empty, e.imp, e.problems, e.content)
    );
    this._addMenuButton();
    await this._ensureEditors();
    this._trigSel = this._makeSelector("Trigger", { trigger: {} }, "triggers");
    this._actSel = this._makeSelector("Action", { action: {} }, "actions");
    e.trigHold.append(this._trigSel);
    e.actHold.append(this._actSel);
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

  _makeSelector(label, selector, key) {
    const el = document.createElement("ha-selector");
    el.hass = this._hass;
    el.selector = selector;
    el.label = label;
    el.required = false;
    el.value = [];
    el.addEventListener("value-changed", (ev) => {
      ev.stopPropagation();
      const value = ev.detail?.value ?? [];
      this._draft[key] = value;
      // The editors are controlled: they only redraw when we hand the value back.
      el.value = value;
      this._status = "";
      this._renderEditorState();
    });
    return el;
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
    e.acts.hidden = this._remotes.length === 0;
    e.content.hidden = this._remotes.length === 0;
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

  _onPickScope(select) {
    if (!this._canLeave()) {
      select.value = this._scope;
      return;
    }
    this._scope = select.value;
    this._loadDraft();
    this._renderAll();
  }

  // Start naming a new activity (no id) or renaming an existing one.
  _startNaming(id) {
    const existing = this._activities().find((a) => a.id === id);
    this._naming = { id: existing?.id || null, value: existing?.name || "", error: "" };
    this._renderActivities();
  }

  _stopNaming() {
    this._naming = null;
    this._renderActivities();
  }

  async _saveName() {
    const naming = this._naming;
    if (!naming || this._busy) return;
    this._busy = true;
    const before = new Set(this._activities().map((a) => a.id));
    const ok = await this._call(naming.id
      ? { type: "qlick/activity/rename", activity_id: naming.id, name: naming.value }
      : { type: "qlick/activity/add", name: naming.value });
    this._busy = false;
    if (!ok) {
      naming.error = this._errors.general;
      this._setGeneral("");
      this._renderActivities();
      return;
    }
    this._naming = null;
    // Go to the new activity, unless that would drop an edit in progress.
    if (!naming.id && !this._dirty()) {
      this._scope = this._activities().find((a) => !before.has(a.id))?.id || this._scope;
      this._loadDraft();
    }
    this._renderAll();
  }

  async _deleteActivity() {
    const activity = this._activities().find((a) => a.id === this._scope);
    if (!activity || this._busy) return;
    if (!this._canLeave()) return;
    if (!window.confirm(`Delete the activity "${activity.name}" and what its buttons do in it?`)) return;
    this._busy = true;
    if (await this._call({ type: "qlick/activity/delete", activity_id: activity.id })) this._scope = GLOBAL;
    this._busy = false;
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

  async _pickButton(id, scope = this._scope) {
    if (id === this._button && scope === this._scope) {
      await this._refreshProblems();
      this._renderAll();
      return;
    }
    if (!this._canLeave()) return;
    await this._refreshProblems();
    this._button = id;
    this._scope = scope;
    this._loadDraft();
    this._renderAll();
  }

  _loadDraft() {
    this._errors.trigger = "";
    this._errors.action = "";
    this._status = "";
    if (!this._button || !this._cfg) {
      this._saved = { triggers: [], actions: [], switch: null };
    } else {
      const mapping = this._cfg.mappings?.[this._scope]?.[this._button];
      this._saved = {
        triggers: copy(this._cfg.bindings?.[this._button]),
        actions: isSwitch(mapping) ? [] : copy(mapping),
        switch: isSwitch(mapping) ? mapping.switch ?? OFF : null,
      };
    }
    this._draft = { triggers: copy(this._saved.triggers), actions: copy(this._saved.actions), switch: this._saved.switch };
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
    if (!failed && !same(mappingOf(this._draft), mappingOf(this._saved))) {
      const target = { button: this._button, scope: this._scope };
      const ok = await this._call(this._draft.switch === null
        ? { type: "qlick/mapping/set", ...target, actions: this._draft.actions }
        : { type: "qlick/mapping/switch", ...target, activity_id: this._draft.switch || null });
      if (ok) {
        if (this._draft.switch !== null) this._draft.actions = [];
        this._actSel.value = this._draft.actions;
        this._saved.actions = copy(this._draft.actions);
        this._saved.switch = this._draft.switch;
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
    this._renderActivities();
    this._renderProblems();
    this._renderButtons();
    this._renderEditorState();
  }

  _renderActivities() {
    const activities = this._activities();
    const box = this._els.acts;
    if (this._naming) {
      const { id, value, error } = this._naming;
      const input = h("input", { id: "activity-name", value, placeholder: "Watch TV", maxlength: 60,
        onInput: (ev) => { this._naming.value = ev.target.value; },
        onKeydown: (ev) => {
          if (ev.key === "Enter") this._saveName();
          else if (ev.key === "Escape") this._stopNaming();
        } });
      box.replaceChildren(
        h("label", { for: "activity-name" }, id ? "Rename activity" : "New activity"), input,
        h("button", { class: "ok", onClick: () => this._saveName() }, id ? "Rename" : "Add"),
        h("button", { class: "secondary", onClick: () => this._stopNaming() }, "Cancel"),
        ...(error ? [h("span", { class: "error" }, error)] : []));
      input.focus();
      return;
    }
    const select = h("select", { id: "activity", onChange: (ev) => this._onPickScope(ev.target) },
      h("option", { value: GLOBAL }, "Global"),
      ...activities.map((a) => h("option", { value: a.id }, a.name)));
    select.value = this._scope;
    const chosen = this._scope !== GLOBAL;
    box.replaceChildren(
      h("label", { for: "activity" }, "Actions for"), select,
      h("button", { class: "secondary new", onClick: () => this._startNaming(null) }, "New"),
      h("button", { class: "secondary rename", disabled: !chosen, onClick: () => this._startNaming(this._scope) }, "Rename"),
      h("button", { class: "secondary delete", disabled: !chosen, onClick: () => this._deleteActivity() }, "Delete"),
      ...(activities.length ? [] : [h("span", { class: "note" }, "No activities yet. The remote stays in Off until one is started, and no actions run in Off.")]));
  }

  _renderProblems() {
    const problems = this._cfg.problems || [];
    const buttons = this._cfg.remote?.buttons || [];
    this._els.problems.replaceChildren(
      ...problems.map((p) => {
        const def = buttons.find((b) => b.id === p.button);
        const where = p.scope && p.scope !== GLOBAL ? ` in ${this._activityName(p.scope)}` : "";
        const line = `${def ? def.label : p.button}${where}: ${p.text}`;
        if (!def) return h("div", { class: "banner", "data-problem": p.category }, line);
        const open = () => this._pickButton(p.button, p.scope || this._scope);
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
    const own = this._cfg.mappings?.[this._scope] || {};
    const shared = this._cfg.mappings?.[GLOBAL] || {};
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
        chips.push(pill("trigger", !!bindings[b.id]?.length, bad("bindings"), "bound", "A trigger is set"));
        if (isSwitch(own[b.id])) {
          chips.push(pill(`to ${own[b.id].switch === null ? "Off" : this._activityName(own[b.id].switch)}`, true, bad(`mappings.${this._scope}`), "", "Switches activity"));
        } else if (isSet(own[b.id]) || this._scope === GLOBAL) {
          chips.push(pill("action", isSet(own[b.id]), bad(`mappings.${this._scope}`), "", "An action is set"));
        } else {
          chips.push(pill("global", isSet(shared[b.id]), bad(`mappings.${GLOBAL}`), "shared", "Uses its global setting"));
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

  // Whether the button runs an action list or switches to an activity.
  _renderKind() {
    const activities = this._activities();
    const target = this._draft.switch;
    const isSwitching = target !== null;
    this._els.actHold.hidden = isSwitching;
    const change = (value) => {
      this._draft.switch = value;
      this._status = "";
      this._errors.action = "";
      this._renderEditorState();
    };
    const kind = h("select", { id: "kind", onChange: (ev) => change(ev.target.value === "switch" ? this._saved.switch ?? activities[0]?.id ?? OFF : null) },
      h("option", { value: "actions" }, "Runs an action"),
      h("option", { value: "switch" }, "Switches to"));
    kind.value = isSwitching ? "switch" : "actions";
    const parts = [kind];
    if (isSwitching) {
      const to = h("select", { id: "target", onChange: (ev) => change(ev.target.value) },
        ...(target === OFF || activities.some((a) => a.id === target) ? [] : [h("option", { value: target }, "(deleted activity)")]),
        ...activities.map((a) => h("option", { value: a.id }, a.name)),
        h("option", { value: OFF }, "Off"));
      to.value = target;
      parts.push(to);
    }
    this._els.actKind.replaceChildren(...parts);
  }

  _renderEditorState() {
    const e = this._els;
    const def = this._buttonDef();
    e.emsg.hidden = !!def;
    e.eform.hidden = !def;
    if (!def) {
      e.ehead.textContent = "Editor";
      return;
    }
    e.ehead.textContent = `${def.label} on ${this._cfg.name}`;
    const inActivity = this._scope !== GLOBAL;
    e.actHead.textContent = `Action${inActivity ? ` in ${this._activityName(this._scope)}` : ", global"}: what it does when pressed`;
    const shared = isSet(this._cfg.mappings?.[GLOBAL]?.[this._button]);
    e.actNote.textContent = !inActivity
      ? "Used in any activity that has nothing of its own for this button."
      : shared && !isSet(mappingOf(this._draft)) ? "Nothing is set here, so the global setting is used." : "";
    this._renderKind();
    e.trigErr.textContent = this._errors.trigger;
    e.actErr.textContent = this._errors.action;
    const dirty = this._dirty();
    e.save.disabled = !dirty || this._busy;
    e.revert.disabled = !dirty || this._busy;
    e.status.textContent = this._busy ? "Saving..." : dirty ? "Unsaved changes." : this._status;
  }
}

customElements.define(TAG, QlickPanel);
