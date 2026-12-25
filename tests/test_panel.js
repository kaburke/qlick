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
  await page.setContent("<html><body></body></html>");

  await page.evaluate((model) => {
    customElements.define("ha-selector", class extends HTMLElement {});
    window.__calls = [];
    window.__answers = { confirm: true };
    window.__dialogs = [];
    window.confirm = (t) => { window.__dialogs.push(t); return window.__answers.confirm; };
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
    window.__hair = [{ id: "h1", name: "Onkyo Ctrl Remote", triggers: [
      { name: "Play", entity_id: "event.p" }, { name: "Five", entity_id: "event.f" }, { name: "Bad", entity_id: "event.bad" } ] }];
    window.__loaded = [];
    window.__hass = {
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
          case "qlick/activity/rename":
            cfgs[msg.remote_id].activities.find((a) => a.id === msg.activity_id).name = msg.name;
            return out();
          case "qlick/devices/set":
            if (window.__refuse) fail("Devices must be a list of entity ids.");
            cfgs[msg.remote_id].activities.find((a) => a.id === msg.activity_id).devices = msg.devices.map((d) => ({ entity_id: d }));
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
          case "qlick/hair/remotes": return { remotes: window.__hair };
          case "qlick/hair/propose": return { matches: { play: "event.p", num_5: "event.f" } };
          case "qlick/hair/import": {
            const c = cfgs[msg.remote_id], failed = {};
            for (const [b, e] of Object.entries(msg.picks)) {
              if (e === "event.bad") failed[b] = "not a valid trigger";
              else c.bindings[b] = [{ trigger: "state", entity_id: e }];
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
  const fire = (which, value) => q(`${root}.querySelectorAll("section ha-selector")[${editor[which]}].dispatchEvent(new CustomEvent("value-changed", { detail: { value: ${JSON.stringify(value)} }, bubbles: true }))`);
  const value = (which) => q(`JSON.stringify(${root}.querySelectorAll("section ha-selector")[${editor[which]}].value)`);
  const editorButton = (text) => `[...${root}.querySelectorAll("section .row button")].find(b => b.textContent === "${text}")`;
  const save = async () => { await q(`${editorButton("Save")}.click()`); await wait(80); };
  const revert = () => q(`${editorButton("Revert")}.click()`);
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
  const status = () => q(`${root}.querySelector("section .row .note").textContent`);
  let r;

  // ---- the page and its tabs ----
  r = await q(`(() => { const r = ${root}; return { title: r.querySelector("h1").textContent, opts: [...r.querySelectorAll("#remote option")].map(o => o.textContent).join("|"),
    buttons: r.querySelectorAll(".item").length, selectors: r.querySelectorAll("ha-selector").length, model: r.querySelector(".pick .note").textContent,
    tabs: [...r.querySelectorAll(".tabs button")].map(t => t.textContent + ":" + t.getAttribute("aria-selected")).join("|") }; })()`);
  check("panel renders the remotes, the model, the buttons and two editors", r.title === "Qlick" && r.opts === "Lounge|Bedroom" && r.buttons === 40 && r.selectors === 2 && r.model.includes("Harmony One"), JSON.stringify(r));
  check("three tabs, opening on Activities", r.tabs === "Activities:true|Actions:false|Triggers:false", r.tabs);
  check("the empty message is hidden", !(await visible(".empty")));
  check("the Activities tab shows only the activities", (await visible(".acts")) && !(await visible(".item")) && !(await visible("#scope")));
  await tab("actions"); await pick("vol_up");
  check("the Actions tab has the scope choice and only the action editor", (await visible("#scope")) && !(await visible(".acts")) && (await q(`[...${root}.querySelectorAll("section ha-selector")].map(s => !s.closest("[hidden]")).join()`)) === "false,true");
  await tab("triggers");
  check("the Triggers tab has no scope choice and only the trigger editor", !(await visible("#scope")) && (await q(`[...${root}.querySelectorAll("section ha-selector")].map(s => !s.closest("[hidden]")).join()`)) === "true,false");
  check("the button stays selected across tabs, with its trigger loaded", (await text("section:nth-of-type(2) h3")) === "Volume up on Lounge" && (await value("triggers")).includes("button.pressed"));
  check("the panel asks Home Assistant to load the editors' text", await q(`window.__loaded.join()`).then((t) => t.includes("fragment:config") && t.includes("backend:triggers")));

  // ---- editing actions ----
  await tab("actions");
  check("a button loads its saved action", (await value("actions")).includes("volume_up"));
  await fire("actions", [{ action: "media_player.volume_down" }]);
  r = { back: await value("actions"), off: await q(`${editorButton("Save")}.disabled`), status: await status(), sets: (await sets()).length };
  check("editing hands the value back, enables Save and does not save", r.back.includes("volume_down") && !r.off && r.status === "Unsaved changes." && r.sets === 0, JSON.stringify(r));
  await save();
  r = await sets();
  check("Save sends the action with the remote, button and scope", r.length === 1 && r[0].type === "qlick/actions/set" && r[0].remote_id === "r1" && r[0].button === "vol_up" && r[0].scope === "global", JSON.stringify(r));
  check("status says Saved", (await status()) === "Saved.", await status());
  await fire("actions", [{ bad: 1 }]); await save();
  r = await q(`[...${root}.querySelectorAll("section .error")].map(e => e.textContent).join("")`);
  check("a refused action shows its message and stays unsaved", r.includes("not a valid action") && !(await q(`${editorButton("Save")}.disabled`)), r);
  await revert();
  r = await q(`[...${root}.querySelectorAll("section .error")].map(e => e.textContent).join("")`);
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
  r = await q(`[...${root}.querySelectorAll("section .error")].map(e => e.textContent).join("")`);
  check("a refused trigger shows its message", r.includes("not a valid trigger"), r);
  await fire("triggers", [{ trigger: "fine" }]); await save();
  r = await last();
  check("a trigger is saved without a scope", r.type === "qlick/binding/set" && r.button === "vol_up" && !("scope" in r), JSON.stringify(r));

  // ---- activities (r2 has none) ----
  await remote("r2"); await tab("activities");
  const rows = () => q(`[...${root}.querySelectorAll(".arow .name")].map(n => n.textContent).join("|")`);
  const row = (id) => `.arow[data-target="${id}"]`;
  const typeName = (t) => q(`(() => { const i = ${root}.querySelector(".naming input"); i.value = ${JSON.stringify(t)}; i.dispatchEvent(new Event("input")); })()`);
  const add = async (name) => { await click(".new"); await typeName(name); await click(".naming .ok"); };
  check("Off is always listed and cannot be renamed or deleted", (await rows()) === "Off" && !(await visible(`${row("off")} .rename`)) && !(await visible(`${row("off")} .delete`)), await rows());
  await click(".new"); await typeName(" "); await click(".naming .ok");
  check("a refused name shows why and keeps the field open", (await text(".naming .error")) === "An activity needs a name.");
  await typeName("Watch TV");
  await q(`${root}.querySelector(".naming input").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }))`); await wait(60);
  await add("Music");
  check("new activities are listed before Off", (await rows()) === "Watch TV|Music|Off", await rows());
  await click(`${row("music")} .rename`);
  r = await q(`${root}.querySelector(".naming input").value`);
  await typeName("Radio"); await click(".naming .ok");
  let sent = await last();
  check("Rename starts from the current name and keeps the id", r === "Music" && sent.activity_id === "music" && sent.name === "Radio" && (await rows()) === "Watch TV|Radio|Off", JSON.stringify([r, sent]));

  // ---- the devices of an activity ----
  const devSel = (id) => `${root}.querySelector('${row(id)} ha-selector')`;
  const setDevices = async (id, v) => { await q(`${devSel(id)}.dispatchEvent(new CustomEvent("value-changed", { detail: { value: ${JSON.stringify(v)} }, bubbles: true }))`); await wait(60); };
  r = await q(`({ off: ${devSel("off")} === null, domains: ${devSel("music")}.selector.entity.filter.domain.join(), many: ${devSel("music")}.selector.entity.multiple, hass: !!${devSel("music")}.hass })`);
  check("each activity has a device editor, and Off has none", r.off && r.many && r.hass && r.domains.startsWith("media_player,remote,switch"), JSON.stringify(r));
  await q(`window.__sel = ${devSel("music")}`);
  await setDevices("music", ["media_player.amp", "switch.tv"]);
  sent = await last();
  check("choosing devices saves them straight away", sent.type === "qlick/devices/set" && sent.activity_id === "music" && sent.devices.join() === "media_player.amp,switch.tv", JSON.stringify(sent));
  check("the editor is kept when the tab is drawn again", await q(`window.__sel === ${devSel("music")} && window.__sel.isConnected`));
  await q(`window.__refuse = true`); await setDevices("music", ["x"]); await q(`window.__refuse = false`);
  check("refused devices show why and go back to the saved ones", (await text(".banner")).includes("entity ids") && (await q(`${devSel("music")}.value.join()`)) === "media_player.amp,switch.tv");
  await remote("r1"); await remote("r2");
  check("the devices are shown again when the remote is opened", (await q(`${devSel("music")}.value.join()`)) === "media_player.amp,switch.tv" && (await q(`${devSel("watch_tv")}.value.length`)) === 0);

  // ---- switch buttons ----
  const offered = (id) => q(`[...${root}.querySelector('${row(id)} select').options].map(o => o.value)`);
  const shown = (id) => q(`[...${root}.querySelectorAll('${row(id)} .swbtn')].map(b => b.dataset.switch).join("|")`);
  await choose(`${row("watch_tv")} select`, "num_1");
  sent = await last();
  check("adding a button saves it straight away", sent.type === "qlick/switch/set" && sent.target === "watch_tv" && sent.button === "num_1", JSON.stringify(sent));
  await choose(`${row("watch_tv")} select`, "num_2");
  check("an activity can have several buttons", (await shown("watch_tv")) === "num_1|num_2" && (await shown("music")) === "", await shown("watch_tv"));
  await choose(`${row("off")} select`, "off");
  sent = await last();
  check("Off is sent as null", sent.target === null && sent.button === "off" && (await shown("off")) === "off", JSON.stringify(sent));
  check("a button that switches already is not offered again", !(await offered("music")).includes("num_1") && !(await offered("watch_tv")).includes("num_1") && (await offered("music")).includes("num_3"));
  check("a switch button without a trigger is marked", (await text(`${row("watch_tv")} .chip`)) === "no trigger");
  await click(`${row("watch_tv")} [data-switch="num_2"] .remove`);
  sent = await last();
  check("removing a button clears only that switch", sent.type === "qlick/switch/clear" && sent.button === "num_2" && (await shown("watch_tv")) === "num_1" && (await offered("music")).includes("num_2"), JSON.stringify(sent));
  await q(`window.__refuse = true`); await choose(`${row("music")} select`, "num_3"); await q(`window.__refuse = false`);
  check("a refused switch shows why and changes nothing", (await text(".banner")) === "That activity does not exist." && (await shown("music")) === "" && (await q(`${root}.querySelector('${row("music")} select').value`)) === "");
  await state(`(c) => { c.r2.mappings.mute = { actions: { global: [{ action: "g.g" }] } }; }`); await remote("r1"); await remote("r2");
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`);
  await choose(`${row("music")} select`, "mute");
  r = await q(`({ d: window.__dialogs.join(), v: ${root}.querySelector('${row("music")} select').value })`);
  check("adding a button with actions asks first; declining changes nothing", r.d.includes("Mute") && r.d.includes("Radio") && r.v === "" && (await state(`(c) => "actions" in c.r2.mappings.mute`)), JSON.stringify(r));
  await q(`window.__answers.confirm = true; window.__dialogs.length = 0`);
  await choose(`${row("music")} select`, "play");
  check("adding a button without actions does not ask", (await q(`window.__dialogs.length`)) === 0 && (await shown("music")) === "play");
  await click(`${row("music")} .remove`);
  await tab("actions"); await pick("num_1");
  check("the button list says what a switch button does, in any scope", (await chips("num_1")) === ":switches to Watch TV|shared:no trigger", await chips("num_1"));
  check("its editor explains it and offers no action editor", (await text(".switches")).includes("Switches to Watch TV, from any state") && !(await visible("section .row")) && (await q(`[...${root}.querySelectorAll("section ha-selector")].every(s => s.closest("[hidden]"))`)));
  await tab("triggers");
  check("its trigger can still be edited", await visible("section .row"));
  await tab("actions"); await click(".switches button");
  check("the link goes to the Activities tab", await visible(".acts"));

  // ---- an action per activity ----
  await tab("actions"); await pick("mute");
  r = await q(`[...${root}.querySelectorAll("#scope option")].map(o => o.textContent).join("|")`);
  check("the scopes are global and the activities, without Off", r === "Global (except Off)|Watch TV|Radio", r);
  check("a set action without a trigger is marked", (await chips("mute")) === "bound:set|shared:no trigger", await chips("mute"));
  await choose("#scope", "watch_tv");
  r = await text("section:nth-of-type(2)");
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
  check("clicking a trigger's problem opens it on the Triggers tab", (await visible("section")) && !(await visible("#scope")) && (await chips("mute")) === "bad:set", await chips("mute"));
  await tab("activities");
  await q(`${root}.querySelectorAll(".banner.link")[1].click()`); await wait(80);
  r = await q(`({ scope: ${root}.querySelector("#scope")?.value, sel: ${root}.querySelector(".item.sel").dataset.button })`);
  check("clicking an action's problem opens it in its activity", r.scope === "watch_tv" && r.sel === "mute" && (await value("actions")).includes("w.w"), JSON.stringify(r));
  await state(`(c) => { c.r2.problems = []; }`); await pick("play");
  check("the red label goes once the problem is gone", (await chips("mute")) === "bound:set", await chips("mute"));

  // ---- deleting an activity ----
  await tab("activities");
  await q(`window.__answers.confirm = false`); await click(`${row("watch_tv")} .delete`);
  r = await rows();
  await q(`window.__answers.confirm = true`); await click(`${row("watch_tv")} .delete`);
  check("Delete asks first, then removes the activity", r === "Watch TV|Radio|Off" && (await rows()) === "Radio|Off", await rows());
  await tab("actions");
  r = await q(`${root}.querySelector("#scope").value`);
  check("its scope is gone and its button is an ordinary one again", r === "global" && (await chips("num_1")) === "", await chips("num_1"));

  // ---- buttons of the remote's own ----
  const heads = () => q(`[...${root}.querySelectorAll("section h4")].map(x => x.textContent).join("|")`);
  const selected = () => q(`${root}.querySelector(".item.sel")?.dataset.button`);
  check("there is no New button outside the Triggers tab, and no empty heading", !(await visible(".newbutton")) && !(await heads()).includes("Added buttons"));
  await tab("triggers"); await pick("play");
  check("a button of the model cannot be renamed or deleted", !(await visible(".etools")));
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
  await click(".etools .rename");
  r = await q(`${root}.querySelector(".etools input").value`);
  await typeName("Films"); await click(".etools .ok");
  sent = await last();
  check("Rename starts from the name and keeps the id", r === "Netflix" && sent.button === "netflix" && sent.name === "Films" && (await text(".item.sel .name")) === "Films", JSON.stringify([r, sent]));
  await click(".etools .rename"); await pick("mute"); await pick("netflix");
  check("choosing another button ends the rename", !(await visible(".etools input")) && (await visible(".etools .rename")));
  await tab("actions");
  check("it is in the Actions tab, without Rename and Delete", (await selected()) === "netflix" && !(await visible(".etools")));
  await tab("activities");
  check("it can be made a switch button", (await offered("music")).includes("netflix"));
  await tab("triggers");
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`); await click(".etools .delete");
  r = { asked: await q(`window.__dialogs.join()`), still: await visible('.item[data-button="netflix"]') };
  await q(`window.__answers.confirm = true`); await click(".etools .delete");
  check("Delete asks first, then removes the button", r.asked.includes("Films") && r.still && !(await visible('.item[data-button="netflix"]')) && !(await visible("section .row")), JSON.stringify(r));
  await tab("actions");

  // ---- HAIR import ----
  await state(`(c) => { c.r2.bindings = {}; }`); await remote("r1"); await remote("r2");
  check("the import is not offered on the Actions tab", !(await visible(".bar .importbtn")));
  await tab("triggers");
  check("the import is offered on the Triggers tab when HAIR has remotes", await visible(".bar .importbtn"));
  await click(".bar .importbtn", 150);
  r = await q(`(() => { const box = ${root}.querySelector(".import"); const sel = (b) => box.querySelector('select[data-button="' + b + '"]');
    return { open: !box.hidden, rows: box.querySelectorAll(".irow").length, play: sel("play").value, five: sel("num_5").value, mute: sel("mute").value,
      go: box.querySelector("button.go").textContent, opts: [...sel("mute").options].map(o => o.textContent).join("|") }; })()`);
  check("it opens with the name matches preselected", r.open && r.rows === 40 && r.play === "event.p" && r.five === "event.f" && r.mute === "" && r.go === "Import 2 triggers", JSON.stringify(r));
  check("each row offers the HAIR remote's triggers", r.opts === "none|Play|Five|Bad", r.opts);
  await choose('.import select[data-button="mute"]', "event.bad");
  await click(".import button.go", 150);
  r = await q(`(() => { const box = ${root}.querySelector(".import"); return { open: !box.hidden, msg: box.querySelector(".error")?.textContent,
    bound: ${root}.querySelectorAll(".item .chip.bound").length, errs: [...box.querySelectorAll(".irow .error")].map(e => e.textContent).join(), go: box.querySelector("button.go").textContent }; })()`);
  check("a partly refused import keeps the screen open and says which failed", r.open && r.msg.includes("Imported 2") && r.errs === "not a valid trigger" && r.bound === 2 && r.go === "Import 1 trigger", JSON.stringify(r));
  await choose('.import select[data-button="mute"]', "");
  check("with nothing picked, Import is disabled", await q(`${root}.querySelector(".import button.go").disabled`));
  await q(`[...${root}.querySelectorAll(".import button")].find(b => b.textContent === "Cancel").click()`);
  check("Cancel closes it", !(await visible(".import")));
  await click(".bar .importbtn", 150); await tab("actions");
  check("leaving the tab closes it too", !(await visible(".import")));

  r = await q(`(() => { try { return localStorage.getItem("qlick.lastRemote"); } catch (e) { return "unavailable"; } })()`);
  check("the chosen remote is remembered (or storage is unavailable without a crash)", r === "r2" || r === "unavailable", String(r));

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
