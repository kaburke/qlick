// Load the setup panel in headless Chromium with fake editors and a fake backend.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "custom_components", "qlick");
const PANEL = fs.readFileSync(path.join(ROOT, "www", "qlick-panel.js"), "utf8");
const MODEL = JSON.parse(fs.readFileSync(path.join(ROOT, "remotes", "harmony_one.json"), "utf8"));

let failures = 0;
const check = (name, cond, extra = "") => {
  if (!cond) failures++;
  console.log(`${cond ? "PASS" : "FAIL"}  ${name}${cond ? "" : "  " + extra}`);
};

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.setContent("<html><body style='--primary-color: #0099cc; --divider-color: #cccccc'></body></html>");

  await page.evaluate((model) => {
    customElements.define("ha-selector", class extends HTMLElement {});
    window.__calls = [];
    window.__answers = { confirm: true };
    window.__dialogs = [];
    window.__params = [];
    window.loadCardHelpers = async () => ({ showConfirmationDialog: async (el, params) => {
      window.__dialogs.push(`${params.title} ${params.text}`);
      window.__params.push([params.confirmText, params.dismissText || "Cancel", params.destructive].join());
      if (window.__hold) await new Promise((answer) => { window.__answer = answer; });
      return window.__answers.confirm;
    } });
    window.__native = [];
    window.confirm = (t) => { window.__native.push(t); return false; };
    window.__toasts = [];
    window.addEventListener("hass-notification", (ev) => window.__toasts.push(ev.detail.message));
    const mk = (id, name) => ({ id, name, remote: model, activities: [], bindings: {}, mappings: {}, problems: [] });
    const cfgs = { r1: mk("r1", "Lounge"), r2: mk("r2", "Bedroom") };
    cfgs.r1.bindings.vol_up = [{ trigger: "button.pressed" }];
    cfgs.r1.mappings.vol_up = { actions: { global: [{ action: "media_player.volume_up" }] } };
    cfgs.r2.problems = [{ where: "bindings.mute", button: "mute", kind: "trigger", category: "bad", text: "bad trigger", message: "not a valid trigger" }];
    for (const c of Object.values(cfgs)) {
      c.own_buttons = [];
      c.remote = { ...model, groups: [...model.groups, { id: "added", label: "Added buttons" }], buttons: [...model.buttons] };
    }
    window.__cfgs = cfgs;
    const source = (id, name, can_press, can_repeat) => ({ id, name, can_press, can_repeat });
    window.__source = [{ id: "h1", name: "Onkyo Ctrl Remote", buttons: [
      source("p", "Play", true, true), source("f", "Five", true, false), source("bad", "Bad", true, true), source("h", "Hold", false, true) ] }];
    window.__loaded = [];
    window.__hass = {
      states: {
        "media_player.amp": { state: "on", attributes: { friendly_name: "Amplifier", source_list: ["CD", "HDMI 1"] } },
        "media_player.box": { state: "on", attributes: { source_list: ["Net"] } },
        "switch.tv": { state: "on", attributes: { assumed_state: true } },
      },
      loadFragmentTranslation: async (f) => { window.__loaded.push("fragment:" + f); },
      loadBackendTranslation: async (c) => { window.__loaded.push("backend:" + c); },
      callWS: async (msg) => {
        window.__calls.push(JSON.parse(JSON.stringify(msg)));
        const fail = (m) => { throw { code: "invalid_config", message: m }; };
        const out = () => JSON.parse(JSON.stringify(cfgs[msg.remote_id]));
        switch (msg.type) {
          case "qlick/remotes/list":
            return { remotes: [
              { id: "r1", name: "Lounge", model: "harmony_one", model_name: "Logitech Harmony One" },
              { id: "r2", name: "Bedroom", model: "harmony_one", model_name: "Logitech Harmony One" } ] };
          case "qlick/remote/get": return out();
          case "qlick/activity/add": {
            if (!msg.name.trim()) fail("An activity needs a name.");
            cfgs[msg.remote_id].activities.push({ id: msg.name.toLowerCase().replace(/ /g, "_"), name: msg.name, devices: [] });
            return out();
          }
          case "qlick/activity/copy": {
            const c = cfgs[msg.remote_id], id = msg.name.toLowerCase().replace(/[^a-z0-9]+/g, "_");
            if (c.activities.some((a) => a.name === msg.name)) fail("There is already an activity called " + msg.name + ".");
            c.activities.push({ ...JSON.parse(JSON.stringify(c.activities.find((a) => a.id === msg.activity_id))), id, name: msg.name });
            return out();
          }
          case "qlick/activity/move": {
            if (window.__refuse) fail("That activity does not exist.");
            const list = cfgs[msg.remote_id].activities;
            list.splice(msg.position, 0, ...list.splice(list.findIndex((a) => a.id === msg.activity_id), 1));
            return out();
          }
          case "qlick/activity/rename":
            cfgs[msg.remote_id].activities.find((a) => a.id === msg.activity_id).name = msg.name;
            return out();
          case "qlick/devices/set":
            if (window.__refuse) fail("Devices must be a list of entity ids.");
            if (msg.devices.some((d) => d.ready === 0)) fail("The delay must be from 1 to 300000 milliseconds.");
            {
              const a = cfgs[msg.remote_id].activities.find((x) => x.id === msg.activity_id);
              const before = Object.fromEntries(a.devices.map((d) => [d.entity_id, d.ready]));
              a.devices = msg.devices.map((d) => ({ entity_id: d.entity_id, ready: d.ready ?? before[d.entity_id] ?? "at_once" }));
            }
            return out();
          case "qlick/activity_actions/set":
            if (JSON.stringify(msg.actions).includes("bad")) fail("not a valid action");
            cfgs[msg.remote_id].activities.find((a) => a.id === msg.activity_id)[msg.phase] = msg.actions;
            return out();
          case "qlick/activity/delete": {
            const c = cfgs[msg.remote_id];
            c.activities = c.activities.filter((a) => a.id !== msg.activity_id);
            for (const [b, m] of Object.entries(c.mappings)) {
              if (m.switch === msg.activity_id) delete c.mappings[b];
              else if (m.actions) delete m.actions[msg.activity_id];
            }
            return out();
          }
          case "qlick/button/add": {
            const c = cfgs[msg.remote_id];
            if (c.remote.buttons.some((b) => b.label === msg.name)) fail("This remote already has a button called " + msg.name + ".");
            const id = msg.name.toLowerCase().replace(/ /g, "_");
            c.remote.buttons.push({ id, label: msg.name, group: "added" }); c.own_buttons.push(id);
            return out();
          }
          case "qlick/button/rename":
            cfgs[msg.remote_id].remote.buttons.find((b) => b.id === msg.button).label = msg.name;
            return out();
          case "qlick/button/delete": {
            const c = cfgs[msg.remote_id];
            c.remote.buttons = c.remote.buttons.filter((b) => b.id !== msg.button);
            c.own_buttons = c.own_buttons.filter((b) => b !== msg.button);
            delete c.bindings[msg.button]; delete c.mappings[msg.button];
            return out();
          }
          case "qlick/import/remotes": return { remotes: window.__source };
          case "qlick/import/propose": return { matches: { play: "p", num_5: "f" } };
          case "qlick/import/apply": {
            const c = cfgs[msg.remote_id], failed = {};
            for (const [b, e] of Object.entries(msg.picks)) {
              if (e === null) delete c.bindings[b];
              else if (e.source_button === "bad") failed[b] = "not a valid trigger";
              else c.bindings[b] = [{ trigger: e.repeat ? "hold" : "press", of: e.source_button }];
            }
            return { ...out(), failed };
          }
          case "qlick/suggestions/propose": return JSON.parse(JSON.stringify(window.__proposed));
          case "qlick/suggestions/apply": {
            const c = cfgs[msg.remote_id], failed = {};
            for (const b of Object.keys(msg.picks)) {
              if (msg.picks[b] === null) delete c.mappings[b].actions[msg.activity_id];
              else if (b === "stop") failed[b] = "not a valid action";
              else (c.mappings[b] ||= { actions: {} }).actions[msg.activity_id] = [{ action: "s." + b }];
            }
            return { ...out(), failed };
          }
          case "qlick/binding/set": {
            if (JSON.stringify(msg.triggers).includes("bad")) fail("bindings." + msg.button + ": not a valid trigger");
            const c = cfgs[msg.remote_id];
            if (msg.triggers.length) c.bindings[msg.button] = msg.triggers; else delete c.bindings[msg.button];
            return out();
          }
          case "qlick/switch/set":
            if (window.__refuse) fail("That activity does not exist.");
            cfgs[msg.remote_id].mappings[msg.button] = { switch: msg.target };
            return out();
          case "qlick/switch/clear":
            delete cfgs[msg.remote_id].mappings[msg.button];
            return out();
          case "qlick/actions/set": {
            if (JSON.stringify(msg.actions).includes("bad")) fail("mappings.global." + msg.button + ": not a valid action");
            const { actions } = (cfgs[msg.remote_id].mappings[msg.button] ||= { actions: {} });
            if (msg.actions.length) actions[msg.scope] = msg.actions; else delete actions[msg.scope];
            return out();
          }
        }
        throw new Error("unexpected " + msg.type);
      },
    };
  }, MODEL);
  await page.addScriptTag({ content: PANEL });
  await page.evaluate(() => {
    const el = document.createElement("qlick-panel");
    document.body.appendChild(el);
    el.narrow = false; el.route = { path: "" }; el.panel = {};
    el.hass = window.__hass;
    window.__p = el;
  });
  const wait = (ms) => page.waitForTimeout(ms);
  await wait(300);
  const q = (fn) => page.evaluate(fn);
  const root = "window.__p.shadowRoot";
  const click = async (sel, ms = 60) => { await q(`${root}.querySelector(${JSON.stringify(sel)}).click()`); await wait(ms); };
  const choose = async (sel, value) => { await q(`(() => { const s = ${root}.querySelector(${JSON.stringify(sel)}); s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event("change")); })()`); await wait(80); };
  const editor = { triggers: 0, actions: 1 };
  const report = (el, value) => q(`${el}.dispatchEvent(new CustomEvent("value-changed", { detail: { value: ${JSON.stringify(value)} }, bubbles: true }))`);
  const editorOf = (which) => `${root}.querySelectorAll(".grid section ha-selector")[${editor[which]}]`;
  const fire = (which, value) => report(editorOf(which), value);
  const value = (which) => q(`JSON.stringify(${root}.querySelectorAll(".grid section ha-selector")[${editor[which]}].value)`);
  const save = () => click(".savebutton", 80);
  const revert = () => click(".revertbutton");
  const canSaveButton = () => q(`!${root}.querySelector(".savebutton").disabled`);
  const marked = () => q(`${root}.querySelector(".editor").classList.contains("dirty")`);
  const tab = (id) => click(`[data-tab="${id}"]`);
  const pick = (button) => click(`.item[data-button="${button}"]`);
  const chips = (b) => q(`[...${root}.querySelectorAll('.item[data-button="${b}"] .chip')].map(c => c.className.replace("chip", "").trim() + ":" + c.textContent).join("|")`);
  const visible = (sel) => q(`(() => { const e = ${root}.querySelector(${JSON.stringify(sel)}); return !!e && !e.closest("[hidden]"); })()`);
  const text = (sel) => q(`${root}.querySelector(${JSON.stringify(sel)})?.textContent`);
  const calls = () => q(`window.__calls`);
  const last = async () => (await calls()).at(-1);
  const sets = async () => (await calls()).filter((c) => /set$/.test(c.type));
  const state = (fn) => q(`(${fn})(window.__cfgs)`);
  const remote = async (id) => { await choose("#remote", id); };
  const status = () => text(".editor .savebar .what");
  let r;

  // ---- the page and its tabs ----
  r = await q(`(() => { const r = ${root}; return { title: r.querySelector("h1").textContent, opts: [...r.querySelectorAll("#remote option")].map(o => o.textContent).join("|"),
    buttons: r.querySelectorAll(".item").length, selectors: r.querySelectorAll(".grid ha-selector").length, model: r.querySelector(".pick .note").textContent,
    tabs: [...r.querySelectorAll(".tabs button")].map(t => t.textContent + ":" + t.getAttribute("aria-selected")).join("|") }; })()`);
  check("panel renders the remotes, the model, the buttons and two editors", r.title === "Qlick" && r.opts === "Lounge|Bedroom" && r.buttons === 40 && r.selectors === 2 && r.model.includes("Harmony One"), JSON.stringify(r));
  check("three tabs, opening on Activities", r.tabs === "Activities:true|Actions:false|Triggers:false", r.tabs);
  check("the empty message is hidden", !(await visible(".empty")));
  check("the Activities tab shows only the activities", (await visible(".acts")) && !(await visible(".item")) && !(await visible("#scope")));
  await tab("actions"); await pick("vol_up");
  check("the Actions tab has the scope choice and only the action editor", (await visible("#scope")) && !(await visible(".acts")) && (await q(`[...${root}.querySelectorAll(".grid section ha-selector")].map(s => !s.closest("[hidden]")).join()`)) === "false,true");
  await tab("triggers");
  check("the Triggers tab has no scope choice and only the trigger editor", !(await visible("#scope")) && (await q(`[...${root}.querySelectorAll(".grid section ha-selector")].map(s => !s.closest("[hidden]")).join()`)) === "true,false");
  check("the button stays selected across tabs, with its trigger loaded", (await text(".grid section:nth-of-type(2) h3")) === "Volume up on Lounge" && (await value("triggers")).includes("button.pressed"));
  check("the Save bar names the button and its triggers", (await status()) === "Volume up: triggers" && (await text(".savebutton")) === "Save triggers" && !(await marked()), await status());
  await tab("actions");
  check("or its actions", (await status()) === "Volume up: actions in Global (except Off)" && (await text(".savebutton")) === "Save actions", await status());
  check("the panel asks Home Assistant to load the editors' text", await q(`window.__loaded.join()`).then((t) => t.includes("fragment:config") && t.includes("backend:triggers")));

  // ---- editing actions ----
  await tab("actions");
  check("a button loads its saved action", (await value("actions")).includes("volume_up"));
  await fire("actions", [{ action: "media_player.volume_down" }]);
  r = { back: await value("actions"), off: !(await canSaveButton()), marked: await marked(), status: await status(), sets: (await sets()).length };
  check("editing hands the value back, enables Save and does not save", r.back.includes("volume_down") && !r.off && r.marked && r.status === "Volume up: actions in Global (except Off) \u2013 Unsaved changes" && r.sets === 0, JSON.stringify(r));
  await save();
  r = await sets();
  check("Save sends the action with the remote, button and scope", r.length === 1 && r[0].type === "qlick/actions/set" && r[0].remote_id === "r1" && r[0].button === "vol_up" && r[0].scope === "global", JSON.stringify(r));
  check("the bar says Saved and the highlight goes", (await status()) === "Volume up: actions in Global (except Off) \u2013 Saved." && !(await marked()) && !(await canSaveButton()), await status());
  await fire("actions", [{ bad: 1 }]); await save();
  r = await q(`[...${root}.querySelectorAll(".grid section .error")].map(e => e.textContent).join("")`);
  check("a refused action shows its message and stays unsaved", r.includes("not a valid action") && (await canSaveButton()) && (await marked()) && (await status()).includes("could not be saved"), r);
  await fire("actions", [{ bad: 2 }]);
  check("editing it again clears the message", (await status()).endsWith("Unsaved changes") && (await q(`[...${root}.querySelectorAll(".grid section .error")].map(e => e.textContent).join("")`)) === "", await status());
  await fire("actions", [{ bad: 1 }]); await save();
  await revert();
  r = await q(`[...${root}.querySelectorAll(".grid section .error")].map(e => e.textContent).join("")`);
  check("Revert restores the saved action and clears the error", (await value("actions")).includes("volume_down") && r === "", r);

  // ---- an unsaved edit is never dropped without asking ----
  await fire("actions", [{ action: "a.b" }]);
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`);
  await pick("mute"); await tab("triggers"); await remote("r2");
  r = await q(`({ sel: ${root}.querySelector(".item.sel").dataset.button, tab: ${root}.querySelector('[aria-selected="true"]').dataset.tab, remote: ${root}.querySelector("#remote").value, asked: window.__dialogs.length })`);
  check("declining keeps the button, the tab and the remote", r.sel === "vol_up" && r.tab === "actions" && r.remote === "r1" && r.asked === 3 && (await value("actions")).includes("a.b"), JSON.stringify(r));
  await q(`window.__answers.confirm = true`);
  await tab("triggers"); await tab("actions");
  check("accepting drops the edit", (await value("actions")).includes("volume_down"), await value("actions"));

  // ---- editing triggers ----
  await tab("triggers");
  await fire("triggers", [{ trigger: "bad" }]); await save();
  r = await q(`[...${root}.querySelectorAll(".grid section .error")].map(e => e.textContent).join("")`);
  check("a refused trigger shows its message", r.includes("not a valid trigger"), r);
  await fire("triggers", [{ trigger: "fine" }]); await save();
  r = await last();
  check("a trigger is saved without a scope", r.type === "qlick/binding/set" && r.button === "vol_up" && !("scope" in r), JSON.stringify(r));

  // ---- activities (r2 has none) ----
  await remote("r2"); await tab("activities");
  const rows = () => q(`[...${root}.querySelectorAll(".aitem .name")].map(n => n.textContent).join("|")`);
  const item = (id) => `.aitem[data-target="${id}"]`;
  const open = (id) => click(`${item(id)} .open`);
  const menu = (sel, choice) => q(`${root}.querySelector('${sel} .more').dispatchEvent(new CustomEvent("wa-select", { detail: { item: { value: "${choice}" } } }))`).then(() => wait(80));
  const choices = (sel) => q(`[...${root}.querySelectorAll('${sel} .more ha-dropdown-item')].map(i => i.textContent + (i.getAttribute("variant") || "")).join()`);
  const title = () => text(".detail h3");
  const typeName = (t) => q(`(() => { const i = ${root}.querySelector(".naming input"); i.value = ${JSON.stringify(t)}; i.dispatchEvent(new Event("input")); })()`);
  const add = async (name) => { await click(".new"); await typeName(name); await click(".naming .ok"); };
  check("Off and Help are always listed, and Off cannot be renamed or deleted", (await rows()) === "Off|Help" && (await title()) === "Off" && (await choices(item("off"))) === "", await rows());
  check("Off has buttons but no devices or actions", (await visible(".detail select")) && !(await visible(".detail ha-expansion-panel")) && !(await visible(".detail ha-entity-picker")));
  await click(".new"); await typeName(" "); await click(".naming .ok");
  check("a refused name shows why and keeps the field open", (await text(".naming .error")) === "An activity needs a name.");
  await typeName("Watch TV");
  await q(`${root}.querySelector(".naming input").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }))`); await wait(60);
  check("a new activity is opened", (await title()) === "Watch TV" && (await q(`${root}.querySelectorAll(".aitem.sel").length`)) === 1);
  await add("Music");
  check("new activities are listed before Off", (await rows()) === "Watch TV|Music|Off|Help", await rows());
  check("each activity has a menu", (await choices(item("music"))) === "Rename,Duplicate,Deletedanger", await choices(item("music")));
  await menu(item("music"), "Rename");
  r = await q(`${root}.querySelector('${item("music")} .naming input').value`);
  await typeName("Radio"); await click(".naming .ok");
  let sent = await last();
  check("Rename starts from the current name and keeps the id", r === "Music" && sent.activity_id === "music" && sent.name === "Radio" && (await rows()) === "Watch TV|Radio|Off|Help" && (await title()) === "Radio", JSON.stringify([r, sent]));

  // ---- the devices of an activity ----
  const event = (el, name, detail) => q(`${el}.dispatchEvent(new CustomEvent("${name}", { detail: ${JSON.stringify(detail)}, bubbles: true }))`).then(() => wait(60));
  const dev = (id) => `${root}.querySelector('.dev[data-device="${id}"]')`;
  const devs = () => q(`[...${root}.querySelectorAll(".dev")].map(d => d.dataset.device).join()`);
  const pickDevice = (el, value) => event(el, "value-changed", value ? { value } : {});
  const addDevice = (value) => pickDevice(`${root}.querySelector(".part > ha-entity-picker")`, value);
  const list = (s) => JSON.stringify(s.devices);
  const bar = () => text(".savebar .what");
  const saveActivity = () => click(".saveactivity", 120);
  const canSave = () => q(`!${root}.querySelector(".saveactivity").disabled`);
  const partError = (part) => text(`[data-error="${part}"]`);
  const outlined = () => q(`${root}.querySelector(".detail").classList.contains("dirty")`);
  const unsavedMark = (id) => visible(`${item(id)} .unsaved:not([hidden])`);
  const count = async () => (await calls()).length;
  let before = await count();
  check("the Save bar is in the activity's own card, names it, and has nothing to save", (await bar()) === "Radio" && (await text(".saveactivity")) === "Save activity" && !(await canSave()) && !(await outlined()) && await q(`!!${root}.querySelector(".detail .savebar")`), await bar());
  await addDevice("media_player.amp");
  check("adding a device saves nothing yet, and shows what is unsaved", (await count()) === before && (await devs()) === "media_player.amp" && (await bar()) === "Radio \u2013 Unsaved changes" && (await outlined()) && (await canSave()) && (await unsavedMark("music")), await bar());
  await saveActivity();
  sent = await last();
  check("Save saves it", sent.type === "qlick/devices/set" && sent.activity_id === "music" && list(sent) === '[{"entity_id":"media_player.amp","ready":"at_once"}]' && (await count()) === before + 1, JSON.stringify(sent));
  check("and the bar says so", (await bar()) === "Radio \u2013 Saved." && !(await outlined()) && !(await canSave()) && !(await unsavedMark("music")), await bar());
  await addDevice("switch.tv");
  r = await q(`(() => { const p = ${dev("switch.tv")}.querySelector("ha-entity-picker"); return { value: p.value, not: p.excludeEntities.join(), domains: p.includeDomains.join(), all: ${root}.querySelector(".part > ha-entity-picker").excludeEntities.join() }; })()`);
  check("each device has a picker, and none can be chosen twice", r.value === "switch.tv" && r.not === "media_player.amp" && r.all === "media_player.amp,switch.tv" && r.domains.startsWith("media_player,remote,switch"), JSON.stringify(r));
  await saveActivity();
  check("the list shows the number of devices", (await text(item("music"))).includes("2 devices"), await text(item("music")));

  // ---- when a device is ready ----
  const when = (id) => `${dev(id)}.querySelector(".when")`;
  const ms = `${dev("switch.tv")}.querySelector(".ms")`;
  const options = (id) => q(`${when(id)}.options.map(o => o.value).join()`);
  const delayed = (id) => q(`${dev(id)}.classList.contains("delayed")`);
  check("a device is ready at once by default", (await q(`${when("media_player.amp")}.value`)) === "at_once" && !(await delayed("media_player.amp")));
  check("a device is ready at once or after a delay", (await options("media_player.amp")) === "at_once,delay");
  before = await count();
  await event(when("switch.tv"), "selected", { value: "delay" });
  check("choosing a delay fills in one to start from", (await delayed("switch.tv")) && (await q(`${ms}.value`)) === 5000);
  await q(`window.__row = ${dev("switch.tv")}`);
  await event(ms, "value-changed", { value: 40250 });
  r = await text('.dev[data-device="switch.tv"] .seconds');
  check("typing shows the seconds and keeps the row", r === "= 40.25 s" && await q(`window.__row === ${dev("switch.tv")} && window.__row.isConnected`), r);
  await event(`${root}.querySelector(".detail ha-sortable")`, "item-moved", { oldIndex: 1, newIndex: 0 });
  check("dragging changes the order, still unsaved", (await devs()) === "switch.tv,media_player.amp" && (await count()) === before);
  await saveActivity();
  sent = await last();
  check("one Save sends the order and the rules together", (await count()) === before + 1 && list(sent) === '[{"entity_id":"switch.tv","ready":40250},{"entity_id":"media_player.amp","ready":"at_once"}]', list(sent));
  await event(ms, "value-changed", {}); await saveActivity();
  check("a refused delay shows why by the devices and stays unsaved", (await partError("devices")).includes("300000") && (await bar()).includes("Not everything could be saved") && !(await visible(".banner")) && (await canSave()), await bar());
  await click(".revertactivity");
  check("Revert brings back what is saved", (await q(`${ms}.value`)) === 40250 && (await partError("devices")) === "" && (await bar()) === "Radio" && !(await outlined()), await bar());
  await pickDevice(`${dev("media_player.amp")}.querySelector("ha-entity-picker")`, "media_player.box");
  check("another device can take one's place", (await devs()) === "switch.tv,media_player.box");
  await pickDevice(`${dev("media_player.box")}.querySelector("ha-entity-picker")`);
  check("clearing its picker removes a device", (await devs()) === "switch.tv");
  await addDevice("media_player.amp");
  check("putting everything back leaves nothing to save", (await devs()) === "switch.tv,media_player.amp" && !(await canSave()) && !(await outlined()));
  await addDevice("media_player.box"); await saveActivity();
  await remote("r1"); await remote("r2"); await open("music");
  check("the devices are shown again when the remote is opened", (await devs()) === "switch.tv,media_player.amp,media_player.box" && (await q(`${ms}.value`)) === 40250);
  await open("watch_tv"); await addDevice("switch.tv");
  check("a device starts with the rule it has in another activity", (await q(`${ms}.value`)) === 40250);
  await click(".revertactivity"); await open("music");

  // ---- what an activity runs when it starts and ends ----
  const panel = (phase) => `${root}.querySelector('ha-expansion-panel[data-phase="${phase}"]')`;
  const editPhase = (phase, v) => event(`${panel(phase)}.querySelector("ha-selector")`, "value-changed", { value: v });
  const phaseValue = (phase) => q(`JSON.stringify(${panel(phase)}.querySelector("ha-selector").value)`);
  const header = (phase) => q(`${panel(phase)}.header + ":" + (${panel(phase)}.secondary || "") + ":" + ${panel(phase)}.expanded`);
  const haSelect = (sel) => `${root}.querySelector(".inputform ${sel}")`;
  const offers = (sel, key) => q(`${haSelect(sel)}.options.map(o => o.${key}).join()`);
  check("an empty list starts closed", (await header("startup")) === "No actions::false" && (await header("shutdown")) === "No actions::false");
  await q(`window.__sel = ${panel("startup")}.querySelector("ha-selector")`);
  await editPhase("startup", [{ action: "x.y" }]);
  check("only the button for an input change shows at first", (await text(".addinput")) === "Add input change" && !(await visible(".inputform")));
  await click(".addinput");
  check("it opens a form with the activity's media players and nothing chosen", (await offers(".player", "label")) === "Amplifier,media_player.box" && (await offers(".input", "value")) === "" && !(await visible(".addinput")) && (await q(`${root}.querySelector(".doaddinput").disabled`)));
  await event(haSelect(".player"), "selected", { value: "media_player.box" });
  r = await offers(".input", "value");
  await event(haSelect(".player"), "selected", { value: "media_player.amp" });
  check("each media player offers its own inputs", r === "Net" && (await offers(".input", "value")) === "CD,HDMI 1", r);
  await click(".canceladdinput");
  check("Cancel closes the form and adds nothing", !(await visible(".inputform")) && (await visible(".addinput")) && (await phaseValue("startup")) === '[{"action":"x.y"}]');
  await click(".addinput");
  await event(haSelect(".player"), "selected", { value: "media_player.amp" });
  await event(haSelect(".input"), "selected", { value: "HDMI 1" });
  before = await count();
  await click(".doaddinput");
  const step = { action: "qlick.select_input", data: { entity_id: "media_player.amp", input: "HDMI 1" }, alias: "Set Amplifier to HDMI 1" };
  const both = JSON.stringify([{ action: "x.y" }, step]);
  check("adding puts a step at the end of the list, unsaved, and closes the form", (await phaseValue("startup")) === both && (await header("startup")) === "2 actions:unsaved changes:false" && (await count()) === before && !(await visible(".inputform")), await header("startup"));
  const inputStep = (input, alias) => ({ action: step.action, data: { ...step.data, input }, ...(alias ? { alias } : {}) });
  const names = () => q(`${panel("startup")}.querySelector("ha-selector").value.map(s => (s.if ? s.then[0] : s).alias || "none").join()`);
  await editPhase("startup", [{ action: "x.y" }, inputStep("CD", step.alias)]);
  check("the step's name follows a change of its input", (await names()) === "none,Set Amplifier to CD", await names());
  await editPhase("startup", [{ if: [], then: [inputStep("HDMI 1", "Set Amplifier to CD")] }]);
  check("also when the step is moved inside another", (await names()) === "Set Amplifier to HDMI 1", await names());
  await editPhase("startup", [inputStep("HDMI 1", "Movie sound")]);
  await editPhase("startup", [inputStep("CD", "Movie sound")]);
  check("a name the user typed stays", (await names()) === "Movie sound", await names());
  await editPhase("startup", [inputStep("CD")]);
  await editPhase("startup", [inputStep("HDMI 1")]);
  check("and so does no name", (await names()) === "none", await names());
  await editPhase("startup", [{ action: "x.y" }, step]);
  await editPhase("shutdown", [{ action: "z.z" }]);
  await event(when("media_player.amp"), "selected", { value: "delay" });
  check("changing something else keeps both lists and the editor", (await phaseValue("startup")) === both && (await phaseValue("shutdown")).includes("z.z") && await q(`window.__sel === ${panel("startup")}.querySelector("ha-selector") && window.__sel.isConnected`));
  await editPhase("shutdown", [{ action: "bad" }]);
  await saveActivity();
  r = (await calls()).slice(before).map((c) => c.type + ":" + (c.phase || "")).join();
  check("one Save sends every part that changed", r === "qlick/devices/set:,qlick/activity_actions/set:startup,qlick/activity_actions/set:shutdown", r);
  check("a refused part says why and stays unsaved; the others are saved", (await partError("shutdown")) === "not a valid action" && (await phaseValue("shutdown")).includes("bad") && (await header("shutdown")).includes("unsaved") && (await header("startup")) === "2 actions::false" && (await bar()).includes("Not everything") && !(await visible(".banner")), await header("startup"));
  before = await count(); await saveActivity();
  check("saving again sends only what is still unsaved", (await count()) === before + 1 && (await last()).phase === "shutdown");
  await q(`window.__dialogs = []; window.__answers.confirm = false`);
  await open("watch_tv"); await tab("actions"); await choose("#remote", "r1"); await click(".new");
  check("leaving an unsaved activity asks first", (await q(`window.__dialogs.length`)) === 4 && (await title()) === "Radio" && (await phaseValue("shutdown")).includes("bad") && (await q(`${root}.querySelector("#remote").value`)) === "r2");
  await click(".revertactivity");
  check("Revert brings back the saved list", (await phaseValue("shutdown")) === "[]" && !(await canSave()) && (await partError("shutdown")) === "");
  await addDevice("switch.x"); await open("watch_tv");
  check("an unsaved device asks too", (await q(`window.__dialogs.length`)) === 5 && (await title()) === "Radio");
  await q(`window.__answers.confirm = true`);
  await open("watch_tv");
  check("each activity has its own lists, and no input change without media players", (await title()) === "Watch TV" && (await bar()) === "Watch TV" && (await header("startup")) === "No actions::false" && (await phaseValue("startup")) === "[]" && !(await visible(".addinput")) && (await devs()) === "");
  await open("music");
  check("a list with actions starts open, and the dropped device is gone", (await header("startup")) === "2 actions::true" && (await header("shutdown")) === "No actions::false" && !(await devs()).includes("switch.x"), await header("startup"));

  // ---- the menu of an activity that is not open, and copying ----
  await addDevice("switch.y");
  await menu(item("watch_tv"), "Rename"); await typeName("Television"); await click(".naming .ok");
  check("renaming another activity keeps the open one and its unsaved changes", (await rows()) === "Television|Radio|Off|Help" && (await title()) === "Radio" && (await devs()).includes("switch.y") && (await canSave()), await rows());
  await menu(item("watch_tv"), "Rename"); await typeName("Watch TV"); await click(".naming .ok");
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`); await menu(item("music"), "Duplicate");
  check("Duplicate asks about unsaved changes first", (await q(`window.__dialogs.length`)) === 1 && !(await visible(".naming")) && (await canSave()));
  await q(`window.__answers.confirm = true`); await menu(item("music"), "Duplicate");
  r = await q(`(() => { const i = ${root}.querySelector(".naming input"); return [i.value, i.selectionEnd - i.selectionStart, ${root}.querySelector(".naming .ok").textContent, i.closest(".naming").previousElementSibling.dataset.target].join("|"); })()`);
  check("it asks for a name, below the activity", r === "Radio (Duplicate)|17|Duplicate|music", r);
  await typeName("Radio"); await click(".naming .ok");
  check("a name in use shows why and keeps the field open", (await text(".naming .error")).includes("already an activity called Radio"));
  await typeName("Radio two"); await click(".naming .ok");
  sent = await last();
  check("the copy is saved and opened, with the same devices and actions", sent.type === "qlick/activity/copy" && sent.activity_id === "music" && (await title()) === "Radio two" && (await rows()) === "Watch TV|Radio|Radio two|Off|Help" && (await devs()) === "switch.tv,media_player.amp,media_player.box" && (await phaseValue("startup")) === both, await rows());
  await open("music"); await addDevice("switch.y"); await menu(item("radio_two"), "Delete");
  check("deleting another activity keeps the open one and its unsaved changes", (await rows()) === "Watch TV|Radio|Off|Help" && (await title()) === "Radio" && (await canSave()), await rows());

  // ---- the order of the activities ----
  const drag = (oldIndex, newIndex) => event(`${root}.querySelector(".alist ha-sortable")`, "item-moved", { oldIndex, newIndex });
  check("activities can be dragged, and Off can't", (await q(`[...${root}.querySelectorAll(".alist ha-sortable .aitem .handle")].length`)) === 2 && !(await visible(`${item("off")} .handle`)) && !(await q(`!!${root}.querySelector('ha-sortable ${item("off")}')`)));
  await drag(1, 0);
  sent = await last();
  check("dragging saves the order at once, and keeps the open activity's unsaved changes", sent.type === "qlick/activity/move" && sent.activity_id === "music" && sent.position === 0 && (await rows()) === "Radio|Watch TV|Off|Help" && (await title()) === "Radio" && (await canSave()), await rows());
  await q(`window.__refuse = true`); await drag(0, 1); await q(`window.__refuse = false`);
  check("a refused order goes back and says why", (await rows()) === "Radio|Watch TV|Off|Help" && (await text(".banner")).includes("does not exist"), await rows());
  await drag(0, 1);
  await click(".revertactivity");

  // ---- on a wide screen, the list scrolls and what is open stays in view ----
  const box = (sel) => q(`(() => { const e = ${root}.querySelector('${sel}'), b = e.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, scrolled: e.scrollTop, more: e.scrollHeight > e.clientHeight }; })()`);
  const high = await q(`window.innerHeight`);
  await tab("actions"); await pick("off");
  r = await box(".buttons");
  check("the button list ends within the window and scrolls", r.more && r.scrolled === 0 && r.bottom <= high, JSON.stringify(r));
  await q(`${root}.querySelector('.item[data-button="clear"]').scrollIntoView({ block: "nearest" })`);
  r = { before: await box(".buttons") }; await pick("clear"); r.after = await box(".buttons"); r.editor = await box(".editor");
  check("choosing a button far down keeps the list there and its editor in view", r.before.scrolled > 0 && r.after.scrolled === r.before.scrolled && r.editor.top >= 0 && r.editor.top < high / 2, JSON.stringify(r));
  await pick("off");
  r = await box('.item[data-button="off"]');
  check("a button chosen elsewhere is brought into view in the list", r.top >= 0 && r.bottom <= high, JSON.stringify(r));
  await tab("activities");

  // ---- a narrow screen shows the list or one activity ----
  const seen = () => q(`["alist", "detail", "back"].filter(c => ${root}.querySelector("." + c).getClientRects().length).join()`);
  check("a wide screen shows both", (await seen()) === "alist,detail", await seen());
  await q(`window.__p.narrow = true`); await tab("actions"); await tab("activities");
  const look = () => q(`(() => { const s = [...${root}.querySelectorAll(".aitem")].map(e => getComputedStyle(e)); return new Set(s.map(x => x.backgroundColor + x.borderTopColor)).size; })()`);
  check("no activity in the list of a narrow screen looks chosen", (await look()) === 1);
  r = await seen(); await open("music");
  check("a narrow one starts with the list and opens an activity in its place", r === "alist" && (await seen()) === "detail,back", r);
  await click(".back");
  check("the way back shows the list again", (await seen()) === "alist");

  // ---- and the list of buttons, or one button ----
  const parts = () => q(`[".buttons", ".editor", ".editor .back", ".newbutton", "#scope"].filter(c => ${root}.querySelector(c)?.getClientRects().length).join()`);
  await tab("actions");
  check("a narrow screen starts with the buttons too", (await parts()) === ".buttons,#scope", await parts());
  await pick("mute");
  check("a button opens in place of the list, and the scope can still be changed", (await parts()) === ".editor,.editor .back,#scope", await parts());
  await fire("actions", [{ action: "u.u" }]);
  await click(".editor .back");
  check("going back keeps the edit and marks its button", (await parts()) === ".buttons,#scope" && (await visible('.item[data-button="mute"] .unsaved')) && (await value("actions")).includes("u.u"), await parts());
  before = await q(`window.__dialogs.length`);
  await pick("mute");
  check("choosing it again goes on with it, without asking", (await parts()).startsWith(".editor") && (await value("actions")).includes("u.u") && (await q(`window.__dialogs.length`)) === before);
  await revert(); await tab("triggers");
  check("another tab starts with the list", (await parts()) === ".buttons,.newbutton", await parts());
  await pick("back");
  check("the tools for the list are hidden while a button is open", (await parts()) === ".editor,.editor .back", await parts());
  await tab("activities");
  await q(`window.__p.narrow = false`);
  check("but beside its details, the open one does", (await look()) === 2);

  // ---- switch buttons ----
  const chooser = ".detail .sw select";
  const offered = async (id) => { await open(id); return q(`[...${root}.querySelector("${chooser}").options].map(o => o.value)`); };
  const shown = async (id) => { await open(id); return q(`[...${root}.querySelectorAll(".detail .swbtn")].map(b => b.dataset.switch).join("|")`); };
  const assign = async (id, button) => { await open(id); await choose(chooser, button); };
  before = await count();
  await assign("watch_tv", "num_1");
  check("a chosen button is shown, unsaved", (await count()) === before + 1 && (await shown("watch_tv")) === "num_1" && (await bar()).includes("Unsaved"), await bar());
  await saveActivity();
  sent = await last();
  check("Save makes it switch", sent.type === "qlick/switch/set" && sent.target === "watch_tv" && sent.button === "num_1", JSON.stringify(sent));
  await assign("watch_tv", "num_2"); await saveActivity();
  check("an activity can have several buttons", (await shown("watch_tv")) === "num_1|num_2" && (await shown("music")) === "", await shown("watch_tv"));
  await assign("off", "off");
  check("Off has its own Save", (await text(".saveactivity")) === "Save Off" && (await bar()).startsWith("Off"), await bar());
  await saveActivity();
  sent = (await sets()).at(-1);
  check("Off is sent as null", sent.target === null && sent.button === "off" && (await shown("off")) === "off", JSON.stringify(sent));
  await open("@current");
  check("Help has only its buttons, an explanation and its own Save", (await title()) === "Help" && (await text(".saveactivity")) === "Save Help" && (await visible(".detail select")) && (await text(".detail")).includes("starts the current activity again") && !(await visible(".detail ha-expansion-panel")) && !(await visible(".detail ha-entity-picker")) && (await choices(item("@current"))) === "" && !(await visible(`${item("@current")} .handle`)));
  await assign("@current", "help"); await saveActivity();
  sent = (await sets()).at(-1);
  check("a Help button is sent as a switch to where the remote is", sent.type === "qlick/switch/set" && sent.target === "@current" && sent.button === "help" && (await shown("@current")) === "help" && (await text(item("@current"))).includes("Button: Help"), JSON.stringify(sent));
  await tab("actions"); await pick("help");
  check("the Actions tab says so, and leads there", (await chips("help")) === ":Help|shared:no trigger" && (await text(".switches")).includes("starts the current activity again") && !(await visible(".editor .savebar")), await chips("help"));
  await click(".switches button");
  check("the link opens Help", (await visible(".acts")) && (await title()) === "Help");
  check("a button that switches already is not offered again", !(await offered("music")).includes("num_1") && !(await offered("watch_tv")).includes("num_1") && (await offered("music")).includes("num_3"));
  check("a switch button without a trigger is marked", (await shown("watch_tv")) && (await text(".detail .chip")) === "no trigger");
  await open("watch_tv"); await click('.detail [data-switch="num_2"] .remove'); await saveActivity();
  sent = await last();
  check("removing a button clears only that switch", sent.type === "qlick/switch/clear" && sent.button === "num_2" && (await shown("watch_tv")) === "num_1" && (await offered("music")).includes("num_2"), JSON.stringify(sent));
  await q(`window.__refuse = true`); await assign("music", "num_3"); await saveActivity(); await q(`window.__refuse = false`);
  check("a refused switch shows why and stays unsaved", (await partError("buttons")) === "That activity does not exist." && (await shown("music")) === "num_3" && (await canSave()));
  await click(".revertactivity");
  check("Revert takes it away again", (await shown("music")) === "" && (await offered("music")).includes("num_3"));
  await state(`(c) => { c.r2.mappings.mute = { actions: { global: [{ action: "g.g" }] } }; }`); await remote("r1"); await remote("r2");
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`);
  const notes = (b) => q(`[...${root}.querySelectorAll('.detail [data-switch="${b}"] .chip')].map((e) => e.textContent).join("|")`);
  await assign("music", "mute");
  check("choosing a button with actions doesn't ask, but says that they will be deleted", (await q(`window.__dialogs.length`)) === 0 && (await notes("mute")) === "no trigger|actions will be deleted", await notes("mute"));
  r = await count(); await saveActivity();
  r = { sent: (await count()) - r, d: await q(`window.__dialogs.join()`) };
  check("Save asks; declining saves nothing and keeps the change", r.sent === 0 && r.d === "Delete actions? Saving deletes the actions of Mute, in every activity." && (await shown("music")) === "mute" && (await canSave()), JSON.stringify(r));
  await click(".revertactivity"); await q(`window.__dialogs.length = 0`);
  await state(`(c) => { c.r2.repeating = ["play"]; }`); await remote("r1"); await remote("r2");
  await assign("music", "play");
  check("a button that repeats says so before it is saved", (await notes("play")) === "no trigger|repeats while held", await notes("play"));
  await saveActivity(); await click(".detail .remove"); await saveActivity();
  check("a button without actions is saved without asking", (await q(`window.__dialogs.length`)) === 0 && (await shown("music")) === "" && !(await canSave()));
  await state(`(c) => { delete c.r2.repeating; for (const b of ["stop", "pause"]) c.r2.mappings[b] = { actions: { global: [{ action: "g.g" }] } }; }`); await remote("r1"); await remote("r2");
  await q(`window.__answers.confirm = true`);
  await assign("music", "stop"); await assign("music", "pause"); await saveActivity();
  r = await q(`window.__dialogs.join("|")`);
  check("it asks once for all of them, and saves", /^Delete actions\? Saving deletes the actions of \w+ and \w+, in every activity\.$/.test(r) && (await notes("stop")) === "no trigger" && !(await canSave()), r);
  await state(`(c) => { for (const b of ["stop", "pause"]) delete c.r2.mappings[b]; }`); await remote("r1"); await remote("r2");
  await assign("music", "play");
  await click(".detail .remove");
  check("taking it away again leaves nothing to save", !(await canSave()));
  await tab("actions"); await pick("num_1");
  check("the button list says what a switch button does, in any scope", (await chips("num_1")) === ":switches to Watch TV|shared:no trigger", await chips("num_1"));
  check("its editor explains it and offers no action editor", (await text(".switches")).includes("Switches to Watch TV, from any state") && !(await visible(".editor .savebar")) && (await q(`[...${root}.querySelectorAll(".grid section ha-selector")].every(s => s.closest("[hidden]"))`)));
  await tab("triggers");
  check("its trigger can still be edited", await visible(".editor .savebar"));
  await tab("actions"); await click(".switches button");
  check("the link opens the activity it switches to", (await visible(".acts")) && (await title()) === "Watch TV");

  // ---- an action per activity ----
  await tab("actions"); await pick("mute");
  r = await q(`[...${root}.querySelectorAll("#scope option")].map(o => o.textContent).join("|")`);
  check("the scopes are global and the activities, without Off", r === "Global (except Off)|Watch TV|Radio", r);
  check("a set action without a trigger is marked", (await chips("mute")) === "bound:set|shared:no trigger", await chips("mute"));
  await choose("#scope", "watch_tv");
  r = await text(".grid section:nth-of-type(2)");
  check("in an activity the action starts empty and says the global one runs", (await value("actions")) === "[]" && r.includes("Action in Watch TV") && r.includes("the global action runs"), r);
  check("the button list shows it uses the global action", (await chips("mute")).startsWith("shared:global"), await chips("mute"));
  await fire("actions", [{ action: "w.w" }]);
  await q(`window.__answers.confirm = false`); await choose("#scope", "global");
  r = await q(`${root}.querySelector("#scope").value`);
  await q(`window.__answers.confirm = true`);
  check("declining the discard prompt keeps the scope", r === "watch_tv", r);
  await save();
  r = await state(`(c) => JSON.stringify(c.r2.mappings.mute)`);
  check("it is saved for that activity only", r === JSON.stringify({ actions: { global: [{ action: "g.g" }], watch_tv: [{ action: "w.w" }] } }), r);

  // ---- suggesting actions ----
  await q(`window.__proposed = { groups: [
    { id: "volch", label: "Volume and channel", devices: [
      { id: "amp", matches: { vol_down: "mp.amp/down", vol_up: "mp.amp/up", mute: "mp.amp/mute" } }, { id: "box", matches: { vol_up: "button.up" } } ] },
    { id: "transport", label: "Playback", devices: [{ id: "box", matches: { play: "mp.box/play", stop: "mp.box/stop" } }] },
    { id: "keypad", label: "Keypad", devices: [] }],
    devices: {
      amp: { name: "Onkyo", integration: "Onkyo AVR", choices: [{ id: "mp.amp/up", label: "Turn up the volume", under: "Onkyo" }, { id: "mp.amp/down", label: "Turn down the volume", under: "Onkyo" }, { id: "mp.amp/mute", label: "Mute or unmute", under: "Onkyo" }] },
      box: { name: "Shield", choices: [{ id: "button.up", label: "Volume Up", under: "Buttons" }, { id: "mp.box/play", label: "Play", under: "Player" }, { id: "mp.box/stop", label: "Stop", under: "Player" }] } } }`);
  // Each button's row: its name, and what is chosen in its drop-down, or the text it has instead.
  const fills = (box) => q(`[...${root}.querySelectorAll("${box} .frow")].filter(f => f.querySelector(".lbl")).map(f => f.querySelector(".lbl").textContent + ": " + (f.querySelector("select")?.selectedOptions[0].textContent ?? f.querySelector(".note").textContent)).join("|")`);
  const group = (id) => `.suggest select[data-group="${id}"]`;
  const row = (button) => `.suggest select[data-button="${button}"]`;
  await choose("#scope", "global");
  check("suggesting needs an activity", !(await visible(".suggestbtn")));
  // Mute has a global action and an action for the activity here, and Volume down a global one.
  await state(`(c) => { c.r2.mappings.vol_down = { actions: { global: [{ action: "g.d" }] } }; c.r2.mappings.ch_up = { switch: null }; }`); await remote("r1"); await remote("r2");
  await choose("#scope", "watch_tv"); await click(".suggestbtn", 100);
  r = await q(`[...${root}.querySelectorAll(".suggest .fhead")].map(g => g.textContent + (g.querySelector("select")?.value ?? "-")).join("|")`);
  check("each group starts blank", (await visible(".suggest")) && (await text(".suggest h3")) === "Suggest actions for Watch TV" && r === "Power and screen-|Navigation-|Volume and channelNoneOnkyo (Onkyo AVR)Shield|PlaybackNoneShield|KeypadNo matching device-" && (await text(".suggest .go")) === "Save 0 changes" && await q(`${root}.querySelector(".suggest .go").disabled`), r);
  // Every button is there from the start, so that nothing moves when a device is chosen.
  const volch = async () => (await fills(".suggest")).split("|").filter(t => /^(Volume|Mute|Channel)/.test(t)).join("|");
  const columns = () => q(`[...${root}.querySelectorAll(".fcols")].filter(c => c.offsetParent).flatMap(c => [...c.children]).map(c => [...c.querySelectorAll("h4")].map(e => e.textContent).join("+") + ":" + c.querySelectorAll(".lbl").length + ":" + c.offsetHeight).join("|")`);
  const cols = await columns();
  check("the groups are in two equal columns, in their order", /^Power and screen\+Navigation\+Volume and channel:20:\d+\|Playback\+Keypad(\+Added buttons)?:\d+:\d+$/.test(cols), cols);
  r = await volch();
  check("without a device it shows what the buttons have", r === "Volume up: None|Volume down: Keep existing|Mute: Keep existing|Channel up: switches to Off|Channel down: None" && !!(await q(`!!${root}.querySelector('${row("mute")}') && !${root}.querySelector('${row("vol_up")}')`)), r);
  await choose(row("mute"), "@remove"); await choose(group("volch"), "amp");
  check("choosing a device keeps what was set to None, and moves nothing", (await volch()).includes("Mute: None") && (await columns()) === cols, (await volch()) + await columns());
  await choose(row("mute"), "");
  r = await volch();
  check("a device fills in what fits, a button that does something keeps it, and a switch button has no choice", r === "Volume up: Turn up the volume|Volume down: Keep existing|Mute: Keep existing|Channel up: switches to Off|Channel down: None", r);
  const changing = (box) => q(`[...${root}.querySelectorAll("${box} .frow.change .lbl")].map(e => e.textContent).join("|")`);
  r = [await changing(".suggest"), await q(`[...${root}.querySelectorAll('${row("mute")} > option')].map(o => o.textContent).join("|")`)];
  check("a row that changes is marked, and an action of the activity itself can be removed", r[0] === "Volume up" && r[1] === "Keep existing|None", r.join(" / "));
  await choose(row("mute"), "@remove");
  check("removing one counts, and marks its row", (await changing(".suggest")) === "Volume up|Mute" && (await text(".suggest .go")) === "Save 2 changes");
  await choose(row("mute"), "");
  check("only what changes is counted", (await text(".suggest .go")) === "Save 1 change", await text(".suggest .go"));
  r = await q(`(() => { const s = ${root}.querySelector('${row("vol_down")}'); return [...s.children].map(o => o.localName === "optgroup" ? o.label + "(" + [...o.children].map(c => c.textContent).join() + ")" : o.textContent).join("|"); })()`);
  check("a button can have anything that the device offers", r === "Keep existing|Onkyo(Turn up the volume,Turn down the volume,Mute or unmute)", r);
  check("the focus stays on the device", await q(`${root}.activeElement?.dataset.group === "volch"`));
  await choose(row("vol_down"), "mp.amp/down"); await choose(group("transport"), "box"); await choose(row("play"), "");
  check("an existing action can be replaced, and one can be left out", (await text(".suggest .go")) === "Save 3 changes" && (await fills(".suggest")).includes("Volume down: Turn down the volume") && (await fills(".suggest")).includes("Play: None"), await fills(".suggest"));
  await click(".suggest .go", 100);
  sent = await last();
  check("one button saves them, for this activity", sent.type === "qlick/suggestions/apply" && sent.activity_id === "watch_tv" && JSON.stringify(sent.picks) === '{"vol_up":"mp.amp/up","vol_down":"mp.amp/down","stop":"mp.box/stop"}' && (await chips("vol_up")).startsWith("bound:set"), JSON.stringify(sent));
  r = await fills(".suggest");
  check("a refused one stays, with the reason, and what is saved is now kept", (await text(".suggest .error")).startsWith("Saved 2. 1 could not") && (await text(".suggest .frow .error")) === "not a valid action" && r.includes("Volume up: Keep existing|Volume down: Keep existing") && r.includes("Stop: Stop") && (await text(".suggest .go")) === "Save 1 change", r);
  await choose(row("stop"), ""); await choose(row("play"), "mp.box/play"); await click(".suggest .go", 100);
  check("when all are saved, the box closes and says so", !(await visible(".suggest")) && (await q(`window.__toasts.at(-1)`)) === "Saved 1 change for Watch TV." && !(await visible(".banner")), await q(`window.__toasts.join()`));
  await click(".suggestbtn", 100); await choose(group("volch"), "amp"); before = await count(); await click(".suggest .cancel");
  check("Cancel closes it and saves nothing", !(await visible(".suggest")) && (await count()) === before);
  await click(".suggestbtn", 100); await choose(group("volch"), "amp"); await choose(row("mute"), "@remove"); await click(".suggest .go", 100);
  sent = await last(); r = await state(`(c) => JSON.stringify(c.r2.mappings.mute)`);
  check("None removes the activity's own action, and leaves the global one", JSON.stringify(sent.picks) === '{"mute":null}' && r === '{"actions":{"global":[{"action":"g.g"}]}}', JSON.stringify(sent.picks) + r);
  await click(".suggestbtn", 100); await choose(group("volch"), "amp");
  check("a global action can't be removed here", !(await q(`!!${root}.querySelector('${row("mute")} option[value="@remove"]')`)));
  await click(".suggest .cancel"); await pick("vol_up");
  // Home Assistant's action editor writes into the list that it shows, without an event.
  const writeInto = (el) => q(`{ for (const a of ${el}.value) a.data = {}; }`);
  await writeInto(editorOf("actions")); await tab("triggers"); await tab("actions"); r = await q(`window.__dialogs.length`);
  await writeInto(editorOf("actions")); await pick("vol_down"); await writeInto(editorOf("actions")); await pick("vol_up");
  check("what the editor writes into its own list is not an edit", (await q(`window.__dialogs.length`)) === r && !(await marked()));
  await fire("actions", [{ action: "s.vol_up", x: 1 }]);
  check("what it reports is", (await canSaveButton()) && (await marked()));
  await q(`window.__told = []; document.addEventListener("hass-notification", (ev) => window.__told.push(ev.detail.message))`);
  for (const detail of [{ message: "Successfully deleted", action: { text: "Undo" } }, { message: "Copied" }])
    await q(`${editorOf("actions")}.dispatchEvent(new CustomEvent("hass-notification", { detail: ${JSON.stringify(detail)}, bubbles: true, composed: true }))`);
  check("the editor's message about a delete is not shown, and others are", (await q(`window.__told.join()`)) === "Copied");
  await save(); await writeInto(editorOf("actions")); await pick("vol_down");
  check("nor is it an edit after a Save", (await q(`window.__dialogs.length`)) === r);
  const phaseEditor = `${panel("startup")}.querySelector("ha-selector")`;
  await tab("activities"); before = await phaseValue("startup"); await editPhase("startup", [{ action: "z.z" }]); await writeInto(phaseEditor);
  r = await q(`document.querySelector("qlick-panel")._edit.draft.startup[0].data === undefined`);
  check("the same goes for the actions of an activity", r && (await outlined()) && (await canSave()));
  await click(".revertactivity"); await tab("actions");
  await click(".suggestbtn", 100); await choose(group("volch"), "box"); await choose(group("volch"), "");
  check("a group can go back to blank", (await volch()).startsWith("Volume up: Keep existing|") && (await text(".suggest .go")) === "Save 0 changes");
  await choose("#scope", "music");
  check("choosing another activity closes it", !(await visible(".suggest")));
  await pick("play"); await fire("actions", [{ action: "u.u" }]);
  await q(`window.__answers.confirm = false`); await click(".suggestbtn", 100);
  check("it does not drop an unsaved edit without asking", !(await visible(".suggest")) && (await value("actions")).includes("u.u"));
  await q(`window.__answers.confirm = true`); await click(".suggestbtn", 100);
  await tab("triggers");
  check("leaving the tab closes it", !(await visible(".suggest")));
  await state(`(c) => { for (const b of ["vol_up", "vol_down", "play", "ch_up"]) delete c.r2.mappings[b]; c.r2.mappings.mute.actions.watch_tv = [{ action: "w.w" }]; }`); await remote("r1"); await remote("r2");
  await tab("actions"); await choose("#scope", "watch_tv");

  // ---- problems ----
  await state(`(c) => { c.r2.bindings.mute = [{ trigger: "state", entity_id: "event.gone" }]; c.r2.problems = [
    { where: "bindings.mute", button: "mute", kind: "trigger", scope: null, category: "missing_entity", text: "missing entity in trigger" },
    { where: "mappings.watch_tv.mute", button: "mute", kind: "action", scope: "watch_tv", category: "bad", text: "bad action" },
    { where: "mappings.watch_tv.mute", button: "mute", kind: "action", scope: "watch_tv", category: "missing_device", text: "missing device in action" },
    { where: "bindings.ghost", button: "ghost", kind: "trigger", scope: null, category: "not_on_remote", text: "not on this remote" }]; }`);
  await pick("mute"); // the problems refresh, without reloading the remote
  r = await q(`[...${root}.querySelectorAll(".banner[data-problem]")].map(l => l.textContent + ":" + l.classList.contains("link")).join("|")`);
  check("selecting a button again refreshes the problems; each line names its button and activity",
    r === "Mute: missing entity in trigger:true|Mute in Watch TV: bad action:true|Mute in Watch TV: missing device in action:true|ghost: not on this remote:false", r);
  r = await q(`(() => { const c = ${root}.querySelector('.item[data-button="mute"] .chip'); return c.className + ":" + c.title + ":" + c.querySelectorAll("ha-icon").length; })()`);
  check("an action with problems gets a red label with an icon and its categories", r === "chip bad:bad action; missing device in action:1", r);
  await remote("r1"); await remote("r2"); // load the trigger set above
  await click(".banner.link");
  check("clicking a trigger's problem opens it on the Triggers tab", (await visible(".grid section")) && !(await visible("#scope")) && (await chips("mute")) === "bad:set", await chips("mute"));
  await tab("activities");
  await q(`${root}.querySelectorAll(".banner.link")[1].click()`); await wait(80);
  r = await q(`({ scope: ${root}.querySelector("#scope")?.value, sel: ${root}.querySelector(".item.sel").dataset.button })`);
  check("clicking an action's problem opens it in its activity", r.scope === "watch_tv" && r.sel === "mute" && (await value("actions")).includes("w.w"), JSON.stringify(r));
  await state(`(c) => { c.r2.problems = [{ where: "activities.music.shutdown", button: null, kind: "shutdown", scope: "music", category: "bad", text: "bad action" }]; }`);
  await pick("play");
  check("a problem of an activity's own actions names the activity", (await text(".banner.link")) === "Radio, when it ends: bad action", await text(".banner.link"));
  await click(".banner.link");
  check("clicking it opens that activity and list, which are marked", (await title()) === "Radio" && (await header("shutdown")) === "No actions:bad action:true" && (await q(`${root}.querySelector('${item("music")}').classList.contains("bad")`)), await header("shutdown"));
  await tab("actions");
  await state(`(c) => { c.r2.problems = []; }`); await pick("mute"); await pick("play");
  check("the red label goes once the problem is gone", (await chips("mute")) === "bound:set", await chips("mute"));

  // ---- deleting an activity ----
  await tab("activities");
  await q(`window.__answers.confirm = false`); await open("watch_tv"); await menu(item("watch_tv"), "Delete");
  r = await rows();
  await q(`window.__answers.confirm = true`); await open("watch_tv"); await menu(item("watch_tv"), "Delete");
  check("Delete asks first, then removes the activity", r === "Watch TV|Radio|Off|Help" && (await rows()) === "Radio|Off|Help", await rows());
  await tab("actions");
  r = await q(`${root}.querySelector("#scope").value`);
  check("its scope is gone and its button is an ordinary one again", r === "global" && (await chips("num_1")) === "", await chips("num_1"));

  // ---- buttons of the remote's own ----
  const heads = () => q(`[...${root}.querySelectorAll(".grid section h4")].map(x => x.textContent).join("|")`);
  const selected = () => q(`${root}.querySelector(".item.sel")?.dataset.button`);
  check("there is no New button outside the Triggers tab, and no empty heading", !(await visible(".newbutton")) && !(await heads()).includes("Added buttons"));
  await tab("triggers"); await pick("play");
  check("a button of the model has no menu", !(await visible(".item .more")));
  await fire("triggers", [{ trigger: "unsaved" }]);
  await q(`window.__answers.confirm = false`); await click(".newbutton");
  check("New button does not drop an unsaved edit without asking", !(await visible(".bar .naming")) && (await value("triggers")).includes("unsaved"));
  await q(`window.__answers.confirm = true`); await click(".newbutton");
  await typeName("Play"); await click(".bar .naming .ok");
  check("a name in use shows why and keeps the field open", (await text(".bar .naming .error")) === "This remote already has a button called Play.", await text(".bar .naming .error"));
  await typeName("Netflix"); await click(".bar .naming .ok");
  sent = await last();
  check("a new button is saved, listed under its own heading and opened", sent.type === "qlick/button/add" && sent.name === "Netflix" && (await heads()).includes("Added buttons") && (await selected()) === "netflix" && (await value("triggers")) === "[]" && (await visible(".newbutton")), await heads());
  await fire("triggers", [{ trigger: "fine" }]); await save();
  check("its trigger is saved like any other", (await last()).button === "netflix" && (await chips("netflix")) === "bound:set");
  const own = '.item[data-button="netflix"]';
  check("a button of your own has a menu", (await choices(own)) === "Rename,Deletedanger", await choices(own));
  await pick("mute"); await fire("triggers", [{ trigger: "unsaved" }]);
  await menu(own, "Rename");
  r = await q(`${root}.querySelector('${own} input').value`);
  await typeName("Films"); await click(".naming .ok");
  sent = await last();
  check("Rename starts from the name and keeps the id", r === "Netflix" && sent.button === "netflix" && sent.name === "Films" && (await text(`${own} .name`)) === "Films", JSON.stringify([r, sent]));
  check("and keeps the open button and its unsaved changes", (await selected()) === "mute" && (await value("triggers")).includes("unsaved") && (await canSaveButton()));
  await revert(); await menu(own, "Rename"); await pick("play"); await pick("netflix");
  check("choosing another button ends the rename", !(await visible(".naming")) && (await visible(`${own} .more`)));
  await tab("actions");
  check("it is in the Actions tab, without a menu", (await selected()) === "netflix" && !(await visible(".item .more")));
  await tab("activities");
  check("it can be made a switch button", (await offered("music")).includes("netflix"));
  await tab("triggers");
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`); await menu(own, "Delete");
  r = { asked: await q(`window.__dialogs.join()`), still: await visible('.item[data-button="netflix"]') };
  await q(`window.__answers.confirm = true`); await menu(own, "Delete");
  check("Delete asks first, then removes the button", r.asked.includes("Films") && r.still && !(await visible('.item[data-button="netflix"]')) && !(await visible(".editor .savebar")), JSON.stringify(r));
  await tab("actions");

  // ---- HAIR import ----
  await state(`(c) => { c.r2.bindings = { num_5: [{ trigger: "x" }] }; }`); await remote("r1"); await remote("r2");
  check("the import is not offered on the Actions tab", !(await visible(".bar .importbtn")));
  await tab("triggers");
  check("the import is offered on the Triggers tab when HAIR has remotes", await visible(".bar .importbtn"));
  await click(".bar .importbtn", 150);
  r = await q(`(() => { const box = ${root}.querySelector(".import"); const sel = (b) => box.querySelector('select[data-button="' + b + '"]');
    return { open: !box.hidden, rows: box.querySelectorAll("select[data-button]").length, groups: [...box.querySelectorAll("h4")].map(e => e.textContent).join("|"), kept: sel("num_5").selectedOptions[0].textContent, stray: box.textContent.includes("null"), play: sel("play").value, five: sel("num_5").value, mute: sel("mute").value,
      go: box.querySelector("button.go").textContent, opts: [...sel("mute").options].map(o => o.textContent).join("|") }; })()`);
  check("it opens with the name matches preselected, except for a button that has a trigger", r.open && r.rows === 40 && r.play === "p" && r.five === "" && r.kept === "Keep existing" && r.mute === "" && r.go === "Import 1 change", JSON.stringify(r));
  check("it has the remote's groups, and no stray text", r.groups.includes("Volume and channel|") && !r.stray, JSON.stringify(r));
  check("each row offers the buttons of the HAIR remote", r.opts === "None|Play|Five|Bad|Hold", r.opts);
  await choose('.import select[data-button="mute"]', "bad"); await choose('.import select[data-button="num_5"]', "f");
  await click(".import button.go", 150);
  r = await q(`(() => { const box = ${root}.querySelector(".import"); return { open: !box.hidden, msg: box.querySelector(".error")?.textContent,
    bound: ${root}.querySelectorAll(".item .chip.bound").length, errs: [...box.querySelectorAll(".frow .error")].map(e => e.textContent).join(), go: box.querySelector("button.go").textContent }; })()`);
  check("a partly refused import keeps the screen open and says which failed", r.open && r.msg.includes("Imported 2") && r.errs === "not a valid trigger" && r.bound === 2 && r.go === "Import 1 change", JSON.stringify(r));
  await choose('.import select[data-button="mute"]', "");
  check("with nothing picked, Import is disabled", await q(`${root}.querySelector(".import button.go").disabled`));
  await click(".import .cancel");
  check("Cancel closes it", !(await visible(".import")));
  await click(".bar .importbtn", 150); await choose('.import select[data-button="num_5"]', "@remove");
  check("None marks a row to remove its trigger", (await changing(".import")) === "5" && (await text(".import button.go")) === "Import 1 change", await changing(".import"));
  await click(".import button.go", 150); r = await state(`(c) => JSON.stringify(Object.keys(c.r2.bindings))`);
  check("and removes it", !(await visible(".import")) && r === '["play"]' && (await q(`window.__toasts.at(-1)`)) === "Imported 1 change from HAIR.", r + await q(`window.__toasts.join()`));

  // which buttons repeat while held
  await q(`(() => { const c = window.__cfgs.r2; for (const b of c.remote.buttons) b.repeats = b.id === "vol_up" || b.id === "vol_down"; c.mappings.up = { switch: null }; })()`);
  await remote("r1"); await remote("r2"); await tab("triggers"); await click(".bar .importbtn", 150);
  const ticked = (b) => q(`${root}.querySelector('.import input[data-repeat="${b}"]')?.checked ?? null`);
  const pickFor = (b, v) => choose(`.import select[data-button="${b}"]`, v);
  check("there is nothing to tick for a button without a choice", (await ticked("vol_up")) === null && (await ticked("play")) === null);
  for (const b of ["vol_up", "vol_down", "mute", "stop"]) await pickFor(b, "p");
  await pickFor("up", "p"); await pickFor("down", "f"); await pickFor("left", "h");
  r = {}; for (const b of ["vol_up", "vol_down", "mute", "stop", "up", "down", "left"]) r[b] = await ticked(b);
  check("Repeat while held starts ticked where that is normal, also for a switch button, and is not offered if there is no choice",
    JSON.stringify(r) === '{"vol_up":true,"vol_down":true,"mute":false,"stop":false,"up":false,"down":null,"left":null}', JSON.stringify(r));
  r = await q(`[...${root}.querySelectorAll(".import .frow .repeat")].map((e) => { const row = e.parentElement.parentElement; const a = e.getBoundingClientRect(), b = row.getBoundingClientRect(); return b.height <= 42 && a.right <= b.right && e.scrollWidth <= e.clientWidth; }).join()`);
  check("the checkbox fits in its row", r === "true,true,true,true,true", r);
  await click('.import input[data-repeat="vol_down"]'); await click('.import input[data-repeat="mute"]');
  await pickFor("vol_down", ""); r = await ticked("vol_down"); await pickFor("vol_down", "p");
  check("it goes with the choice, and keeps what was ticked", r === null && (await ticked("vol_down")) === false);
  await click(".import button.go", 150);
  r = await q(`JSON.stringify(window.__calls.filter((c) => c.type === "qlick/import/apply").at(-1).picks)`);
  r = Object.entries(JSON.parse(r)).map(([b, p]) => `${b}:${p.source_button}:${p.repeat}`).sort().join(" ");
  check("Import sends which buttons repeat", r === "down:f:false left:h:true mute:p:true num_5:f:false stop:p:false up:p:false vol_down:p:false vol_up:p:true", r);

  await click(".bar .importbtn", 150); await tab("actions");
  check("leaving the tab closes it too", !(await visible(".import")));

  r = await q(`(() => { try { return localStorage.getItem("qlick.lastRemote"); } catch (e) { return "unavailable"; } })()`);
  check("the chosen remote is remembered (or storage is unavailable without a crash)", r === "r2" || r === "unavailable", String(r));

  // ---- the questions ----
  await tab("actions"); await pick("clear"); await fire("actions", [{ action: "x.y" }]);
  await q(`window.__params.length = 0; window.__dialogs.length = 0; window.__hold = true; window.__answers.confirm = true`);
  await tab("triggers"); await remote("r1");
  r = await q(`({ tab: ${root}.querySelector('[aria-selected="true"]').dataset.tab, remote: ${root}.querySelector("#remote").value, asked: window.__dialogs.length, how: window.__params.join() })`);
  check("nothing happens until the answer, and a second question meanwhile is a no", r.tab === "actions" && r.remote === "r2" && r.asked === 1 && r.how === "Leave,Stay,false" && (await value("actions")).includes("x.y"), JSON.stringify(r));
  await q(`window.__hold = false; window.__answer()`); await wait(80);
  check("Leave drops the changes and goes on", (await q(`${root}.querySelector('[aria-selected="true"]').dataset.tab`)) === "triggers" && !(await canSaveButton()));
  r = await q(`window.__native.length`);
  await tab("actions"); await fire("actions", [{ action: "x.y" }]);
  await q(`window.__helpers = window.loadCardHelpers; window.loadCardHelpers = undefined`); await tab("triggers");
  check("without Home Assistant's dialog it asks with the browser's", r === 0 && (await q(`window.__native.join()`)).startsWith("Unsaved changes") && (await value("actions")).includes("x.y"), String(r));
  await q(`window.loadCardHelpers = window.__helpers`); await revert();

  // The sidebar icon script: loaded in a fresh page, as Home Assistant loads it on every page.
  const ICON = fs.readFileSync(path.join(ROOT, "www", "qlick-icon.js"), "utf8");
  const iconPage = await browser.newPage();
  await iconPage.setContent("<html><body></body></html>");
  await iconPage.evaluate(ICON);
  const icon = await iconPage.evaluate(async () => ({
    viaIcons: await window.customIcons.qlick.getIcon("remote"),
    viaIconsets: await window.customIconsets.qlick("remote"),
    unknown: await window.customIcons.qlick.getIcon("nope"),
    list: await window.customIcons.qlick.getIconList(),
  }));
  check("the icon is registered in both places and gives the same path", icon.viaIcons.path.length > 200 && icon.viaIcons.path === icon.viaIconsets.path);
  check("the icon path is a closed 24x24 path", /^M[\d. ]+/.test(icon.viaIcons.path) && icon.viaIcons.path.endsWith("Z"));
  check("an unknown icon name gives an empty path and no error", icon.unknown.path === "");
  check("the icon list names the remote", icon.list.length === 1 && icon.list[0].name === "remote");
  const drawn = await iconPage.evaluate((d) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "24");
    svg.setAttribute("height", "24");
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", d);
    svg.appendChild(p);
    document.body.appendChild(svg);
    const box = p.getBBox();
    return { w: box.width, h: box.height };
  }, icon.viaIcons.path);
  check("the glyph fills most of its 24x24 box", drawn.h > 20 && drawn.w > 10, JSON.stringify(drawn));

  check("no page errors", errors.length === 0, errors.join(" | "));
  if (process.env.QLICK_SCREENSHOT) await page.screenshot({ path: process.env.QLICK_SCREENSHOT });
  await browser.close();
  console.log(failures ? `${failures} FAILED` : "ALL PASSED");
  process.exit(failures ? 1 : 0);
})();
