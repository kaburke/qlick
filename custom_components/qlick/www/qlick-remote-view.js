/* Qlick's Remote view: draws a remote from its definition, and says which button was pressed
 * or chosen. The remote card and the setup panel both use it, each with a style of its own:
 * the card's looks like the remote, and the panel's is flat, with room for what is set.
 *
 * It knows nothing about Home Assistant's state or about Qlick's backend. Whoever uses it
 * says what to show, and gets the id of a button back.
 *
 * Load it with import("./qlick-remote-view.js" + the version part of your own address). Home
 * Assistant's service worker keeps old files for a while, and a new panel with an old view
 * would not fit together.
 */

const VERSION = new URL(import.meta.url).search;
const SVG = "http://www.w3.org/2000/svg";

/* How large the remote is, for any definition. Its keys differ in size, and the small ones
 * decide whether it can be used, but one odd key should not make the whole remote huge. So
 * this is about the key a tenth of the way up from the smallest, by the size of its touch
 * area, in pixels. They are what felt right for the Harmony One on a phone: 650 and 800
 * pixels high. */
const SMALL_KEY = 0.1;
const LEAST_TOUCH = 35;
const NORMAL_TOUCH = 43;

// The buttons that the user added, in pixels, because they have no size of their own.
const OWN = { height: 42, gap: 7, padding: 6 };

// The light of the buttons, by how strong it is. Around the keys and around an own button with
// a lit edge: how much of it there is, and how wide the line around a key is that is blurred.
// Then how bright an own button with a lit surface is, which has no light around it.
// The surface is never so dark that its dark text can't be read.
const GLOW = { none: [0, 0, 0.55], soft: [0.35, 2, 0.7], medium: [0.65, 3, 0.85], strong: [1, 5, 1] };
const BLUR = 3.2;

// How long a button is lit after a tap, in ms.
const LIT = 350;
// How long a touch is before it counts as holding the button, in ms. One that normally repeats
// starts sooner. For any other, holding can do something else than a tap, so a slow tap may not
// count: 500 is what Home Assistant's own cards use.
const HOLD = { repeating: 300, other: 500 };

// The rest is relative to a typical key, because every definition has its own units.
const REACH = 0.5; // how far beyond a key a tap still counts for it
const WORTH_CUTTING = 4; // how much height without a key is worth leaving out

const STYLE = `
  :host { display: block; }
  .stage { position: relative; margin: 0 auto; }
  svg { display: block; width: 100%; height: 100%; -webkit-tap-highlight-color: transparent; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .key { cursor: pointer; outline: none; }
  .key text, .label { text-anchor: middle; dominant-baseline: central; pointer-events: none; }
  .key .icon { pointer-events: none; }
  .piece { cursor: pointer; }
`;

const CARD_STYLE = `
  .stage { touch-action: manipulation; }
  .shape { fill: url(#key); stroke: #000; stroke-width: 0.8; }
  .key text, .key .icon, .label { fill: #eee; }
  /* The piece is drawn as a whole, and its buttons only show when they light up. */
  .key.joined .shape { fill: transparent; stroke: none; }
  .piece.rocker .shape { fill: url(#rocker); }
  .groove { fill: none; stroke: #0b0b0c; stroke-width: 1.2; }
  .glow { fill: var(--glow); stroke: var(--glow); stroke-width: calc(var(--glow-width) * var(--part)); opacity: var(--glow-opacity); filter: url(#blur); pointer-events: none; }
  :host([data-glow="none"]) .glow { display: none; }
  .key:focus-visible .shape { stroke: #18b4e0; stroke-width: 2; }
  .key.lit .shape { fill: #009ac7; }
  .edge { fill: none; stroke: #8d9096; stroke-width: 1.6; stroke-linejoin: round; }
  .screen, .below { display: grid; box-sizing: border-box; }
  .screen { position: absolute; background: #050506; border-radius: 9px; box-shadow: 0 0 0 1px #44464b; }
  .below { grid-template-columns: repeat(2, minmax(0, 1fr)); padding: 12px 0 0; }
  .own { user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; display: flex; align-items: center; justify-content: center; gap: 6px; position: relative; min-width: 0; padding: 2px 4px; border: 1px solid; border-radius: 8px;
    font: inherit; font-size: 12px; line-height: 1.15; overflow-wrap: anywhere; cursor: pointer;
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; --mdc-icon-size: 20px; }
  .own ha-icon { flex: none; display: flex; }
  .own span { max-height: 100%; overflow: hidden; }
  /* A lit edge has the same glow as the keys: half of the line is outside the key, and a shadow's blur
     is twice the deviation. Behind all buttons, so that no button is lit by the one beside it. */
  .screen, .below { isolation: isolate; }
  :host([data-look="edge"]) .own::before { content: ""; position: absolute; inset: -1px; z-index: -1; border-radius: inherit; --size: calc(var(--part) * var(--unit));
    box-shadow: 0 0 calc(${2 * BLUR} * var(--size)) calc(var(--glow-width) / 2 * var(--size)) var(--light); }
  /* Two columns are too narrow for an icon beside a name. */
  .two .own { flex-direction: column; gap: 1px; padding: 1px 2px; font-size: 11px; line-height: 1.05; --mdc-icon-size: 16px; }
  .two .own ha-icon + span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
  .below .own { min-height: 48px; font-size: 14px; }
  :host([data-look="edge"]) .own { border-color: color-mix(in srgb, var(--glow) 75%, transparent); color: #fff; text-shadow: 0 0 6px var(--light);
    background: radial-gradient(ellipse, color-mix(in srgb, var(--glow) 26%, #1b1c1f), #141518 90%);
    box-shadow: inset 0 0 8px color-mix(in srgb, var(--light) 34%, transparent); }
  :host([data-look="edge"]) .own ha-icon { color: color-mix(in srgb, var(--glow) 70%, #fff); filter: drop-shadow(0 0 3px var(--light)); }
  :host([data-look="surface"]) .own { border-color: transparent; color: #15161a; font-weight: 500;
    background: radial-gradient(ellipse at 50% 35%, color-mix(in srgb, color-mix(in srgb, var(--glow) 25%, #fff) var(--bright), #1b1c1f),
      color-mix(in srgb, color-mix(in srgb, var(--glow) 60%, #d9dbe0) var(--bright), #1b1c1f)) border-box; }
  .own:focus-visible, .page:focus-visible { outline: 2px solid #18b4e0; }
  :host([data-look]) .own.lit, :host([data-look]) .own.lit ha-icon { background: #009ac7; color: #fff; }
  .page, .pages { position: absolute; color: #c4c4c8; font: inherit; }
  .page { padding: 0; border: 0; background: none; font-size: 34px; line-height: 1; cursor: pointer; touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .page:disabled { opacity: 0.25; cursor: default; }
  .pages { display: flex; align-items: center; justify-content: center; font-size: 13px; }
`;

// What is set for a button is a colour, and what needs attention an icon at a corner. A
// button without a trigger has a dashed line, and one with unsaved changes the warning colour,
// whatever else is set for it.
const FLAT_STYLE = `
  :host { --line: color-mix(in srgb, var(--primary-text-color) 45%, var(--card-background-color)); --bad: var(--error-color, #db4437); --warn: var(--warning-color, #ffa600); --on-warn: #1c1c1c; }
  .body { fill: var(--secondary-background-color); stroke: var(--divider-color); stroke-width: 1.5; }
  .still { fill: none; stroke: var(--divider-color); }
  .label { fill: var(--secondary-text-color); }
  .shape { fill: var(--card-background-color); stroke: var(--line); stroke-width: 1; }
  .key text, .key .icon { fill: var(--secondary-text-color); }
  .piece .shape { mask: url(#between); }
  .groove { display: none; }
  .label.printed { fill: var(--primary-text-color); }
  .key:is(.set, .global, .switch, .bad) :is(text, .icon) { fill: var(--primary-text-color); }
  .key.set .shape { fill: color-mix(in srgb, var(--primary-color) 32%, var(--card-background-color)); stroke: var(--primary-color); }
  .key.global .shape { fill: color-mix(in srgb, var(--line) 32%, var(--card-background-color)); }
  .key.bad .shape { fill: color-mix(in srgb, var(--bad) 20%, var(--card-background-color)); stroke: var(--bad); }
  .key.unsaved .shape { fill: var(--warn); stroke: var(--line); }
  .key.unsaved :is(text, .icon) { fill: var(--on-warn); }
  .key.untriggered .shape { stroke-dasharray: 3.5 2.5; }
  .key:hover .shape { stroke-width: 1.8; }
  .ring, .gap { fill: none; stroke: none; stroke-linejoin: round; }
  .key.chosen .ring { stroke: var(--primary-color); stroke-width: 8; }
  .key.chosen .gap { stroke: var(--card-background-color); stroke-width: 4; }
  .key:focus-visible:not(.chosen) .ring { stroke: var(--line); stroke-width: 5; }
  .badge { position: absolute; display: flex; align-items: center; justify-content: center; box-sizing: border-box; pointer-events: none;
    width: calc(19 * var(--unit)); height: calc(19 * var(--unit)); transform: translate(-50%, -50%); border-radius: 50%;
    border: 1px solid var(--line); background: var(--card-background-color); color: var(--primary-text-color); --mdc-icon-size: calc(14 * var(--unit)); }
  .badge.bad { border-color: var(--bad); color: var(--bad); }
  .badge.unsaved { border-color: var(--card-background-color); background: var(--warn); color: var(--on-warn); }
`;

const add = (el, attributes, kids) => {
  for (const [name, value] of Object.entries(attributes)) if (value != null) el.setAttribute(name, value);
  el.append(...kids.flat().filter((kid) => kid != null));
  return el;
};
const html = (tag, attributes = {}, ...kids) => add(document.createElement(tag), attributes, kids);
const svg = (tag, attributes = {}, ...kids) => add(document.createElementNS(SVG, tag), attributes, kids);

// -- the definition ---------------------------------------------------------------------

const definitions = new Map();

// The definition of a remote model, from the file that the backend reads too.
export function loadDefinition(id) {
  if (!definitions.has(id)) {
    const load = async () => {
      const answer = await fetch(`/qlick_remotes/${encodeURIComponent(id)}.json${VERSION}`);
      if (!answer.ok) throw new Error(`the image of ${id} did not load (${answer.status})`);
      return answer.json();
    };
    definitions.set(id, load().catch((err) => {
      definitions.delete(id); // so that the next one who asks tries again
      throw err;
    }));
  }
  return definitions.get(id);
}

// -- working out the image ----------------------------------------------------------------

const edges = ([x, y, width, height]) => ({ left: x, top: y, right: x + width, bottom: y + height });

// The keys: what the definition says of each button, and where it is. `piece` is the piece of
// the remote it is a part of, if there is one, and `under` whether another part is above it.
function keysOf({ buttons, image }) {
  return buttons.map((button) => {
    const key = image.keys[button.id];
    const piece = image.pieces?.find((p) => p.keys.includes(button.id));
    const under = !!piece?.keys.some((id) => image.keys[id].box[1] < key.box[1]);
    return { ...button, ...edges(key.box), path: key.path, icon: key.icon, text: key.icon ? null : key.text ?? button.label, at: key.at, piece, under };
  });
}

// The size of a typical key: the smaller side of the one in the middle.
function typicalKey(keys) {
  const sizes = keys.map((k) => Math.min(k.right - k.left, k.bottom - k.top)).sort((a, b) => a - b);
  return sizes[Math.floor(sizes.length / 2)];
}

// How wide and high the area is where a tap counts for a key, whichever is smaller, measured
// through the middle of the key. It ends halfway to the next key.
function touchArea(key, keys, reach) {
  const [x, y] = [(key.left + key.right) / 2, (key.top + key.bottom) / 2];
  const room = (gap) => (gap >= 0 ? Math.min(reach, gap / 2) : reach);
  const nearest = (gaps) => Math.min(reach, ...gaps.map(room));
  const beside = keys.filter((k) => k !== key && k.top < y && k.bottom > y);
  const inLine = keys.filter((k) => k !== key && k.left < x && k.right > x);
  return Math.min(
    key.right - key.left + nearest(beside.map((k) => k.left - key.right)) + nearest(beside.map((k) => key.left - k.right)),
    key.bottom - key.top + nearest(inLine.map((k) => k.top - key.bottom)) + nearest(inLine.map((k) => key.top - k.bottom)),
  );
}

function smallTouchArea(keys, reach) {
  const areas = keys.map((k) => touchArea(k, keys, reach)).sort((a, b) => a - b);
  return areas[Math.floor(areas.length * SMALL_KEY)];
}

// The heights of the image to show: [from, to] for each part. What lies between two parts is
// left out, because there is nothing in it to press. `used` is everything there is.
function partsOf([, top, , height], used, reach, worth) {
  const parts = [];
  let from = top;
  let end = Infinity;
  for (const box of [...used].sort((a, b) => a.top - b.top)) {
    // Beside a cut, and between the parts, there is as much room as beside a key.
    if (box.top - end - 3 * reach > worth) {
      parts.push([from, end + reach]);
      from = box.top - reach;
    }
    end = end === Infinity ? box.bottom : Math.max(end, box.bottom);
  }
  return [...parts, [from, top + height]];
}

// The edge of a cut, as in a technical drawing: straight, with two small kinks.
function cutEdge([left, , width], y, typical, shift) {
  const kink = [[0, 0], [3.5, 7], [8, -7], [11, 0]];
  const points = [0.22, 0.74].flatMap((at) => kink.map(([dx, dy]) => [left + at * width + ((shift + dx) * typical) / 28, y + (dy * typical) / 28]));
  return [[left - width, y], ...points, [left + 2 * width, y]];
}

const roundedRect = ({ left, top, right, bottom }, r) =>
  `M${left + r},${top}H${right - r}A${r},${r} 0 0 1 ${right},${top + r}V${bottom - r}A${r},${r} 0 0 1 ${right - r},${bottom}H${left + r}A${r},${r} 0 0 1 ${left},${bottom - r}V${top + r}A${r},${r} 0 0 1 ${left + r},${top}Z`;

const shapeOf = (key) => key.path || roundedRect(key, 0.3 * Math.min(key.right - key.left, key.bottom - key.top));

// One key. `typical` is the size of a typical key, which the text and the icons follow.
function drawKey(key, typical, flat) {
  const [x, y] = key.at ?? [(key.left + key.right) / 2, (key.top + key.bottom) / 2];
  const shape = shapeOf(key);
  const size = typical / 28;
  // Symbols are drawn larger than letters. The extra character after an arrow asks for text:
  // an iPhone would show an emoji.
  const symbol = /[\u2500-\u27bf]/.test(key.text || "");
  const sign = key.piece && /^[+\u2212]$/.test(key.text || "");
  const face = key.icon
    ? svg("path", { class: "icon", d: key.icon, transform: `translate(${x - 7.2 * size} ${y - 7.2 * size}) scale(${0.6 * size})` })
    : svg("text", { x, y, "font-size": (symbol ? 8 : sign ? 14 : 10) * size }, key.text.replace(/[\u25b6\u25c0]/g, "$&\ufe0e"));
  return svg("g", { class: key.piece ? "key joined" : "key", "data-button": key.id, role: "button", tabindex: "0", "aria-label": key.label },
    svg("title", {}, key.label),
    flat ? [svg("path", { class: "ring", d: shape }), svg("path", { class: "gap", d: shape })] : [],
    svg("path", { class: "shape", d: shape }), face);
}

// A piece of the remote with several buttons, which are drawn on top of it.
const drawPiece = (piece) => svg("g", { class: piece.rocker ? "piece rocker" : "piece" },
  svg("path", { class: "shape", d: piece.path }), piece.groove ? svg("path", { class: "groove", d: piece.groove }) : null);

// What it says between its buttons.
const drawLabel = ({ label }, typical) => (label
  ? svg("text", { class: "label printed", x: label.at[0], y: label.at[1], "font-size": (8.5 * typical) / 28 }, label.text) : null);

// -- the panel's marks -------------------------------------------------------------------

// Put marks on a drawn key: { state, untriggered, chosen, unsaved, icon, words }. `state` is
// "set", "global", "switch", "bad" or "", and `icon` goes with "switch". Returns its badges.
function markKey(el, { left, top, right, bottom, under, label }, mark, [x, y]) {
  const { state = "", untriggered, chosen, unsaved, words } = mark;
  el.setAttribute("class", ["key", state, untriggered && "untriggered", unsaved && "unsaved", chosen && "chosen"].filter(Boolean).join(" "));
  const all = [`${label}: ${words}`, unsaved && "unsaved changes"].filter(Boolean).join(", ");
  el.setAttribute("aria-label", all);
  el.setAttribute("aria-pressed", String(!!chosen));
  el.querySelector("title").textContent = all;
  // For a lower part of a piece they are at the bottom, because the piece's label is above it.
  const atY = under ? bottom - 3 : top + 1;
  const badge = (kind, icon, atX) => html("span", { class: `badge ${kind}`, style: `left: calc(${atX - x} * var(--unit)); top: calc(${atY - y} * var(--unit))` },
    html("ha-icon", { icon }));
  return [
    state === "bad" ? badge("bad", "mdi:alert-circle", right - 1) : state === "switch" ? badge("switch", mark.icon, right - 1) : null,
    unsaved ? badge("unsaved", "mdi:pencil", left + 1) : null,
  ].filter(Boolean);
}

// A small key with a mark, for the panel's legend.
export function sampleKey(mark) {
  const key = { id: "", label: "", left: 0, top: 0, right: 26, bottom: 17, text: "" };
  const host = html("span", { class: "sample", "aria-hidden": "true" });
  const el = drawKey(key, 28, true);
  el.removeAttribute("tabindex");
  const stage = html("div", { class: "stage", style: "--unit: 1px; width: 42px; height: 28px" }, svg("svg", { viewBox: "-8 -7 42 28" }, el));
  stage.append(...markKey(el, key, { words: "", ...mark }, [-8, -7]));
  host.attachShadow({ mode: "open" }).append(html("style", {}, STYLE + FLAT_STYLE), stage);
  return host;
}

// -- the view ---------------------------------------------------------------------------------

export class RemoteView {
  /* `press(id)` is called when a button is tapped or clicked. `hold(id, { repeats, signal })`,
   * if it is given, is called instead when a button is held: `repeats` says whether it is one
   * that normally repeats, and the signal when it is let go.
   * `flat` chooses the panel's style. The user's own buttons are only drawn in the card's
   * style: the panel shows them beside the image. */
  constructor(definition, { flat = false, press, hold = null }) {
    this._image = definition.image;
    this._flat = flat;
    this._press = press;
    this._hold = hold;
    this._keys = keysOf(definition);
    this._typical = typicalKey(this._keys);
    this._reach = REACH * this._typical;
    this._touch = smallTouchArea(this._keys, this._reach);
    this._own = [];
    this._page = 0;
    this._scale = 1;
    this._holding = null; // the button that is held: { id, repeats, start, stop }
    this._wasHeld = false; // so that the click at the end of holding is not a tap
    this.element = html("div", { class: "remoteview", style: `--part: ${this._typical / 28}` });
    this._root = this.element.attachShadow({ mode: "open" });
    this._draw();
  }

  // -- size --

  // The scales that fit in this much room, in pixels per unit of the image. The room wins if
  // the remote would have to be larger to be used well. A remote that is wider than it is
  // tall is limited by the height, and any other one by the width; the other way, it scrolls.
  limits({ width, height }) {
    const [, , w, h] = this._image.view;
    const most = w > h ? height / h : width / w;
    return { least: Math.min(LEAST_TOUCH / this._touch, most), normal: Math.min(NORMAL_TOUCH / this._touch, most), most };
  }

  // How high the remote is at a scale, in pixels.
  heightAt(scale) {
    return this._height * scale;
  }

  get scale() {
    return this._scale;
  }

  set scale(scale) {
    this._scale = scale;
    Object.assign(this._stage.style, { width: `${this._image.view[2] * scale}px`, height: `${this._height * scale}px` });
    this.element.style.setProperty("--unit", `${scale}px`);
    this._drawOwn();
  }

  // -- what it shows --

  // How the buttons light up, for the card's style: the CSS color of the light, how strong the
  // glow around the keys is (see GLOW), and the look of the user's own buttons, "edge" or
  // "surface".
  set light({ color, glow, look }) {
    const [opacity, width, bright] = GLOW[glow];
    const faded = `color-mix(in srgb, ${color} ${100 * opacity}%, transparent)`;
    Object.assign(this.element.dataset, { glow, look });
    for (const [name, value] of Object.entries({ "--glow": color, "--light": faded, "--glow-opacity": opacity, "--glow-width": width, "--bright": `${100 * bright}%` })) this.element.style.setProperty(name, value);
  }

  // The user's own buttons, [{ id, name, icon }], in order. The icon is optional. For the
  // card's style.
  set own(own) {
    this._own = own;
    this._draw();
    this.scale = this._scale;
  }

  // What to show of each button, by id. For the panel's style. See markKey.
  mark(marks) {
    this._badges.replaceChildren(...this._keys.flatMap((key) => markKey(this._keyElement(key.id), key, marks[key.id], this._image.view)));
    // The ring around the chosen key goes over the keys beside it.
    const chosen = this._keys.find((key) => marks[key.id].chosen);
    if (chosen && this._last !== chosen.id) {
      const el = this._keyElement(chosen.id);
      const focused = this._root.activeElement === el;
      el.parentNode.append(el);
      if (focused) el.focus(); // moving it took that away
      this._last = chosen.id;
    }
  }

  // Bring a button into view, if it is on the image.
  reveal(id, block = "nearest") {
    this._keyElement(id)?.scrollIntoView({ block });
  }

  // Let go of a button that is held, such as when the view goes away.
  release() {
    this._letGo();
  }

  _keyElement(id) {
    return this._root.querySelector(`.key[data-button="${CSS.escape(id)}"]`);
  }

  // -- drawing --

  _draw() {
    this._letGo();
    this._stage = html("div", { class: "stage" });
    this._badges = html("div");
    this._screen = html("div");
    this._below = html("div", { class: "below", style: `gap: ${OWN.gap + 3}px` });
    this._stage.append(this._flat ? this._drawFlat() : this._drawRemote(), this._screen, this._badges);
    this._root.replaceChildren(html("style", {}, STYLE + (this._flat ? FLAT_STYLE : CARD_STYLE)), this._stage);
    this._listen();
  }

  _drawFlat() {
    const { view, outline, details, own_buttons: region, pieces = [] } = this._image;
    const [x, y, width, height] = view;
    this._height = height;
    this._shown = this._keys;
    const area = region && edges(region.box);
    return svg("svg", { viewBox: view.join(" ") },
      svg("path", { class: "body", d: outline }),
      details ? svg("path", { class: "still", d: details }) : null,
      area ? [svg("path", { class: "still", d: roundedRect(area, 0.3 * this._typical) }),
        svg("text", { class: "label", x: (area.left + area.right) / 2, y: (area.top + area.bottom) / 2, "font-size": (10 * this._typical) / 28 }, region.label)] : [],
      // Each button has an outline of its own here, so a piece only shows between them.
      svg("mask", { id: "between", maskUnits: "userSpaceOnUse", x, y, width, height }, svg("rect", { x, y, width, height, fill: "#fff" }),
        this._keys.filter((key) => key.piece).map((key) => svg("path", { d: shapeOf(key), stroke: "#000", "stroke-width": 1 }))),
      pieces.map(drawPiece),
      svg("g", {}, this._keys.map((key) => drawKey(key, this._typical, true))),
      pieces.map((piece) => drawLabel(piece, this._typical)));
  }

  // The remote in its own colours. The parts without a key are left out, and so is the area
  // for the user's own buttons if there are none.
  _drawRemote() {
    const { view, outline, own_buttons: region } = this._image;
    const [left, top, width] = view;
    this._region = region && this._own.length ? edges(region.box) : null;
    const parts = partsOf(view, [...this._keys, ...(this._region ? [this._region] : [])], this._reach, WORTH_CUTTING * this._typical);
    let shift = 0; // how far up a part goes, because of what is left out above it
    this._shown = [];
    const drawn = parts.map(([from, to], i) => {
      if (i) shift += from - parts[i - 1][1] - this._reach;
      const keys = this._keys.filter((k) => k.top >= from && k.bottom <= to);
      const pieces = [...new Set(keys.map((k) => k.piece).filter(Boolean))];
      const shapes = [...pieces.map((p) => p.path), ...keys.filter((k) => !k.piece).map(shapeOf)];
      this._shown.push(...keys.map((k) => ({ ...k, top: k.top - shift, bottom: k.bottom - shift })));
      if (this._region && this._region.top >= from && this._region.bottom <= to) this._regionShift = shift;
      const upper = i ? cutEdge(view, from, this._typical, 6) : [[left - width, from - width], [left + 2 * width, from - width]];
      const lower = i < parts.length - 1 ? cutEdge(view, to, this._typical, 0) : [[left - width, to + width], [left + 2 * width, to + width]];
      const points = (list) => list.map((p) => p.join()).join(" ");
      const cuts = [i ? upper : null, i < parts.length - 1 ? lower : null].filter(Boolean);
      return svg("g", { transform: `translate(0 ${-shift})` },
        svg("clipPath", { id: `part${i}` }, svg("polygon", { points: points([...upper, ...[...lower].reverse()]) })),
        svg("path", { d: outline, fill: "url(#body)", "clip-path": `url(#part${i})` }),
        svg("g", { "clip-path": "url(#outline)" }, cuts.map((edge) => svg("polyline", { class: "edge", points: points(edge) }))),
        // Behind all keys, so that no key is lit by the one beside it.
        svg("g", { "clip-path": "url(#outline)" }, svg("g", { class: "glow" }, shapes.map((d) => svg("path", { d })))),
        pieces.map(drawPiece), keys.map((key) => drawKey(key, this._typical, false)), pieces.map((piece) => drawLabel(piece, this._typical)));
    });
    this._height = view[3] - shift;
    const gradient = (id, down, stops) => svg("linearGradient", { id, ...(down ? { x2: 0, y2: 1 } : {}) },
      stops.map(([offset, color]) => svg("stop", { offset, "stop-color": color })));
    return svg("svg", { viewBox: [left, top, width, this._height].join(" ") },
      svg("defs", {}, gradient("key", true, [[0, "#56585e"], [1, "#2e3034"]]),
        // Light at both ends and dark between them, so that it looks lower there.
        gradient("rocker", true, [[0, "#696b70"], [0.22, "#4c4e54"], [0.5, "#1d1e20"], [0.78, "#46484e"], [1, "#5d5f64"]]),
        gradient("body", false, [[0, "#0c0c0d"], [0.18, "#2b2c2f"], [0.82, "#202124"], [1, "#0c0c0d"]]),
        svg("filter", { id: "blur", filterUnits: "userSpaceOnUse", x: left, y: top, width, height: view[3] }, svg("feGaussianBlur", { stdDeviation: (BLUR * this._typical) / 28 })),
        svg("clipPath", { id: "outline" }, svg("path", { d: outline }))),
      drawn);
  }

  // The user's own buttons, all in one place: in the area that the definition has for them,
  // or else below the remote. In the area, one column while they fit in it, two if not, and
  // more than that makes pages.
  _drawOwn() {
    if (this._flat) return;
    const button = ({ id, name, icon }) => html("button", { class: "own", "data-button": id }, icon ? html("ha-icon", { icon }) : null, html("span", {}, name));
    this._screen.replaceChildren();
    if (!this._region) {
      this._below.replaceChildren(...this._own.map(button));
      if (this._own.length) this._root.append(this._below);
      return;
    }
    const u = this._scale;
    const [left, top] = this._image.view;
    const { height, gap, padding } = OWN;
    const area = { x: (this._region.left - left) * u, y: (this._region.top - this._regionShift - top) * u,
      width: (this._region.right - this._region.left) * u, height: (this._region.bottom - this._region.top) * u };
    const rows = Math.max(1, Math.floor((area.height - 2 * padding + gap) / (height + gap)));
    const columns = this._own.length > rows ? 2 : 1;
    const pages = Math.ceil(this._own.length / (rows * columns));
    this._page = Math.min(this._page, pages - 1);
    const at = (x, y, w, h) => `left: ${x}px; top: ${y}px; width: ${w}px; height: ${h}px;`;
    const first = this._page * rows * columns;
    // With pages, the last one keeps its rows, so that a button isn't higher there.
    const grid = `grid-template-columns: repeat(${columns}, minmax(0, 1fr)); gap: ${gap}px; padding: ${padding}px; ${pages > 1 ? `grid-template-rows: repeat(${rows}, minmax(0, 1fr));` : ""}`;
    this._screen.append(html("div", { class: columns === 2 ? "screen two" : "screen", style: at(area.x, area.y, area.width, area.height) + grid },
      this._own.slice(first, first + rows * columns).map(button)));
    if (pages === 1) return;
    const [w, h] = [1.36 * this._typical * u, 2.14 * this._typical * u];
    const turn = (step, text, label, x) => {
      const el = html("button", { class: "page", "aria-label": label, style: at(x, area.y + (area.height - h) / 2, w, h) }, text);
      el.disabled = !(this._page + step in [...Array(pages)]);
      el.addEventListener("click", () => {
        this._page += step;
        this._drawOwn();
        this._screen.querySelector(`[aria-label="${label}"]:enabled, .page:enabled`)?.focus({ preventScroll: true });
      });
      return el;
    };
    this._screen.append(turn(-1, "\u2039", "Previous page", area.x - w - 2 * u), turn(1, "\u203a", "Next page", area.x + area.width + 2 * u),
      html("div", { class: "pages", style: at(area.x, area.y + area.height + 3 * u, area.width, 18 * u) }, `${this._page + 1} / ${pages}`));
  }

  // -- pressing --

  // The key that a tap is for: the nearest one, within reach.
  _keyAt({ clientX, clientY }) {
    const box = this._stage.getBoundingClientRect();
    const [left, top] = this._image.view;
    const [x, y] = [left + (clientX - box.left) / this._scale, top + (clientY - box.top) / this._scale];
    let [found, distance] = [null, this._reach];
    for (const key of this._shown) {
      const d = Math.hypot(Math.max(key.left - x, 0, x - key.right), Math.max(key.top - y, 0, y - key.bottom));
      if (d < distance) [found, distance] = [key, d];
    }
    return found;
  }

  _listen() {
    const image = this._stage.querySelector("svg");
    // Where a button can be, and which one is there for a tap or a touch.
    const ownAt = (ev) => {
      const own = ev.target.closest(".own");
      return own && { id: own.dataset.button, repeats: false };
    };
    const places = [[image, (ev) => this._keyAt(ev)], [this._screen, ownAt], [this._below, ownAt]];
    for (const [place, buttonAt] of places) {
      place.addEventListener("click", (ev) => {
        const held = this._wasHeld && ev.detail > 0; // the keyboard's click has no detail
        this._wasHeld = false;
        const button = !held && buttonAt(ev);
        if (button) this._tap(button.id);
      });
    }
    image.addEventListener("keydown", (ev) => {
      const key = ev.target.closest?.(".key");
      if (!key || ev.repeat || (ev.key !== "Enter" && ev.key !== " ")) return;
      ev.preventDefault();
      this._tap(key.dataset.button);
    });
    if (!this._hold) return;
    for (const [place, buttonAt] of places) {
      place.addEventListener("pointerdown", (ev) => {
        this._letGo();
        this._wasHeld = false;
        const button = ev.isPrimary && ev.button === 0 && buttonAt(ev);
        if (!button) return;
        const { id, repeats } = button;
        this._holding = { id, repeats, start: setTimeout(() => this._startHold(), repeats ? HOLD.repeating : HOLD.other) };
      });
      // The browser cancels the pointer when it starts to scroll.
      for (const end of ["pointerup", "pointercancel", "pointerleave"]) place.addEventListener(end, () => this._letGo());
      // While a button is held, a finger that moves a little may not scroll the page, and a
      // long press may not open a menu.
      place.addEventListener("touchmove", (ev) => { if (this._holding?.stop && ev.cancelable) ev.preventDefault(); }, { passive: false });
      place.addEventListener("contextmenu", (ev) => { if (this._holding) ev.preventDefault(); });
    }
  }

  _tap(id) {
    if (!this._flat) this._light(id, LIT);
    this._press(id);
  }

  _startHold() {
    const { id, repeats } = this._holding;
    const stop = this._holding.stop = new AbortController();
    this._wasHeld = true;
    this._light(id);
    this._hold(id, { repeats, signal: stop.signal });
  }

  _letGo() {
    if (!this._holding) return;
    clearTimeout(this._holding.start);
    if (this._holding.stop) {
      this._holding.stop.abort();
      this._light(null);
    }
    this._holding = null;
  }

  // Light one button up, for a while or until the next call.
  _light(id, time) {
    clearTimeout(this._dark);
    for (const el of this._root.querySelectorAll(".lit")) el.classList.remove("lit");
    if (id !== null) this._root.querySelector(`[data-button="${CSS.escape(id)}"]`)?.classList.add("lit");
    if (time) this._dark = setTimeout(() => this._light(null), time);
  }
}
