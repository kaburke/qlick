/* Qlick's remote card: one remote on a dashboard, to use instead of the physical one.
 *
 * It depends only on the remote's entity and on the definition of its model. The entity's
 * attributes say which model it is, which buttons the user added and what the current
 * activity is. A tap uses the entity's own action, remote.send_command, for every button, so
 * it does exactly what the physical button does. So does holding a button, with `hold_secs`.
 * What a button has for holding is not the card's business. The drawing is the Remote view's.
 *
 * The integration has every page load this script (ha/frontend.py), so nobody has to add it
 * to their dashboards' resources.
 */

const TAG = "qlick-remote-card";
const SIZE_KEY = "qlick.cardSize"; // the chosen size, as a part of the normal one
const SIZE_STEP = 0.05;
// The time from one press to the next while a button is held, in ms. The next one also waits
// until the last one is done, so nothing is left to run when the button is let go.
const REPEAT = 100;
// What says that a button is held. The entity only looks whether it is more than 0.
const HOLD_SECS = 1;

// How the buttons light up, by setting of the card: what can be chosen, and what counts if
// nothing is. The color is a name from Home Assistant's own color field, or any CSS color.
const COLOR = "white";
const CHOICES = {
  glow_strength: { label: "Strength of the glow", first: "medium", options: { none: "None", soft: "Soft", medium: "Medium", strong: "Strong" } },
  own_button_look: { label: "Look of your own buttons", first: "edge", options: { edge: "Lit edge", surface: "Lit surface" } },
};
const LABELS = { entity: "Remote", glow_color: "Colour of the glow" };

// Only loaded when a card is shown, because this script is on every page.
let view;
const loadView = () => (view ||= import(`./qlick-remote-view.js${new URL(import.meta.url).search}`).catch((err) => {
  view = null; // so that the next card tries again
  throw err;
}));

const STYLE = `
  :host { display: block; }
  ha-card { padding: 0 12px 12px; }
  /* It stays in view below Home Assistant's own header while the remote scrolls. */
  .bar { position: sticky; top: calc(var(--header-height, 56px) + var(--safe-area-inset-top, 0px)); z-index: 1; display: flex; align-items: center;
    min-height: 48px; margin: 0 -12px; padding-inline: 16px 4px; border-radius: inherit; background: var(--ha-card-background, var(--card-background-color)); }
  .activity { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 16px; font-weight: 500; }
  ha-icon-button { flex: none; color: var(--secondary-text-color); }
  .remote { overflow-x: auto; overflow-y: hidden; }
  .remote[inert] { opacity: 0.4; }
  .note { padding: 8px 4px; color: var(--secondary-text-color); }
  [hidden] { display: none !important; }
`;

const el = (tag, props = {}, ...kids) => {
  const made = Object.assign(document.createElement(tag), props);
  made.append(...kids);
  return made;
};

// The size belongs to the device: what suits a phone does not suit a tablet.
const recallSize = () => {
  try {
    return Number(window.localStorage.getItem(SIZE_KEY)) || 1;
  } catch (_) {
    return 1;
  }
};
const rememberSize = (size) => {
  try {
    window.localStorage.setItem(SIZE_KEY, String(size));
  } catch (_) {
    /* storage can be unavailable; then it is only for now */
  }
};

class QlickRemoteCard extends HTMLElement {
  constructor() {
    super();
    this._size = recallSize();
    this._model = null; // of the remote that is drawn
    this._failed = ""; // why it could not be drawn
    this._own = ""; // the user's buttons that are drawn, as text to compare
    const button = (icon, label, step) => {
      const made = el("ha-icon-button", { label }, el("ha-icon", { icon }));
      made.addEventListener("click", () => this._resize(step));
      return made;
    };
    this._activity = el("span", { className: "activity" });
    this._activity.setAttribute("aria-live", "polite");
    this._smaller = button("mdi:magnify-minus-outline", "Smaller", -SIZE_STEP);
    this._larger = button("mdi:magnify-plus-outline", "Larger", SIZE_STEP);
    this._remote = el("div", { className: "remote" });
    this._note = el("div", { className: "note", hidden: true });
    this.attachShadow({ mode: "open" }).append(el("style", { textContent: STYLE }),
      el("ha-card", {}, el("div", { className: "bar" }, this._activity, this._smaller, this._larger), this._note, this._remote));
    this._fit = () => this._applySize();
    this._observer = new ResizeObserver(this._fit);
  }

  // -- what Home Assistant asks of a card --

  setConfig(config) {
    if (!config?.entity?.startsWith?.("remote.")) throw new Error("Choose a Qlick remote.");
    if (config.glow_color && typeof config.glow_color !== "string") throw new Error("glow_color must be the name of a colour, or a code such as '#18b4e0'.");
    for (const [name, { options }] of Object.entries(CHOICES)) {
      if (config[name] && !Object.hasOwn(options, config[name])) throw new Error(`${name} must be one of: ${Object.keys(options).join(", ")}.`);
    }
    this._config = config;
    this._showLight();
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  connectedCallback() {
    this._observer.observe(this._remote);
    window.addEventListener("resize", this._fit);
  }

  disconnectedCallback() {
    this._observer.disconnect();
    window.removeEventListener("resize", this._fit);
    this._view?.release();
  }

  getCardSize() {
    return 17; // in units of 50 pixels
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { filter: [{ integration: "qlick", domain: "remote" }] } } },
        { name: "glow_color", selector: { ui_color: { default_color: COLOR } } },
        ...Object.entries(CHOICES).map(([name, { options }]) => ({ name,
          selector: { select: { mode: "dropdown", options: Object.entries(options).map(([value, label]) => ({ value, label })) } } })),
      ],
      computeLabel: ({ name }) => LABELS[name] || CHOICES[name].label,
      // The form shows nothing for a setting that the card doesn't have, so say what counts then.
      computeHelper: ({ name }) => CHOICES[name] && `${CHOICES[name].options[CHOICES[name].first]} if nothing is chosen`,
    };
  }

  static getStubConfig(hass) {
    return { entity: Object.values(hass.entities || {}).find((e) => e.platform === "qlick" && e.entity_id.startsWith("remote."))?.entity_id || "" };
  }

  // -- drawing --

  _render() {
    if (!this._config || !this._hass) return;
    const state = this._hass.states[this._config.entity];
    const there = !!state && state.state !== "unavailable";
    const { model, own_buttons: own = [], switching, current_activity: activity } = state?.attributes || {};
    const line = !there ? "Unavailable" : switching ? "Switching\u2026" : activity || "Off";
    if (this._activity.textContent !== line) this._activity.textContent = line; // or a screen reader says it again
    this._remote.inert = !there; // what was drawn stays, so that nothing jumps when it is back
    this._say(!state ? `There is no ${this._config.entity} now.` : there && !model ? `${this._config.entity} is not a Qlick remote.` : this._failed);
    if (!there || !model) return;
    if (model !== this._model) {
      this._model = model;
      this._load(model);
    }
    this._showOwn(own);
  }

  _say(text) {
    this._note.textContent = text;
    this._note.hidden = !text;
  }

  async _load(model) {
    this._view?.release();
    this._view = null;
    this._failed = "";
    this._remote.replaceChildren();
    try {
      const { RemoteView, loadDefinition } = await loadView();
      const definition = await loadDefinition(model);
      if (model !== this._model) return; // the card shows another remote by now
      this._view = new RemoteView(definition, { press: (id) => this._press(id).catch(() => {}), hold: (id, { repeats, signal }) => (repeats ? this._repeat(id, signal) : this._press(id, true).catch(() => {})) });
    } catch (err) {
      this._failed = `The remote could not be shown: ${err.message}. Reload the page.`;
      this._say(this._failed);
      return;
    }
    this._own = "[]";
    this._showLight();
    this._remote.append(this._view.element);
    this._render();
    this._applySize();
  }

  _showOwn(own) {
    const text = JSON.stringify(own);
    if (!this._view || text === this._own) return;
    this._own = text;
    this._view.own = own;
  }

  _showLight() {
    if (!this._view) return;
    const color = this._config.glow_color || COLOR;
    const [glow, look] = Object.entries(CHOICES).map(([name, { first }]) => this._config[name] || first);
    this._view.light = { color: /^[a-z]+(-[a-z]+)*$/.test(color) ? `var(--${color}-color, ${color})` : color, glow, look };
  }

  // -- the size --

  _limits() {
    // The room for a remote that is wider than it is tall: below Home Assistant's header and
    // the line above the remote.
    return this._view.limits({ width: this._remote.clientWidth, height: window.innerHeight - 120 });
  }

  _applySize() {
    if (!this._view || !this._remote.clientWidth) return;
    const { least, normal, most } = this._limits();
    const scale = Math.min(most, Math.max(least, this._size * normal));
    if (Math.abs(scale - this._view.scale) > 0.001) this._view.scale = scale;
    this._smaller.disabled = scale <= least;
    this._larger.disabled = scale >= most;
  }

  // From the size that is shown, which can be another one than was chosen on a wider screen.
  _resize(step) {
    if (!this._view) return;
    const { least, normal, most } = this._limits();
    this._size = Math.min(most / normal, Math.max(least / normal, this._view.scale / normal + step));
    rememberSize(this._size);
    this._applySize();
  }

  // -- pressing --

  // Home Assistant shows a message if it fails.
  _press(id, held = false) {
    return this._hass.callService("remote", "send_command", { entity_id: this._config.entity, command: [id], ...(held ? { hold_secs: HOLD_SECS } : {}) });
  }

  async _repeat(id, signal) {
    while (!signal.aborted) {
      const pause = new Promise((done) => setTimeout(done, REPEAT));
      try {
        await this._press(id, true);
      } catch (_) {
        return; // one message is enough
      }
      await pause;
    }
  }
}

if (!customElements.get(TAG)) {
  customElements.define(TAG, QlickRemoteCard);
  (window.customCards ||= []).push({
    type: TAG,
    name: "Qlick remote",
    description: "One of your Qlick remotes, to use like the real one.",
    documentationURL: "https://github.com/kaburke/qlick#the-remote-card",
  });
}
