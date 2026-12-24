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
    const mk = (id, name) => ({ id, name, remote: model, activities: [], bindings: {}, mappings: { global: {} }, problems: [] });
    const cfgs = { r1: mk("r1", "Lounge"), r2: mk("r2", "Bedroom") };
    cfgs.r1.bindings.vol_up = [{ trigger: "button.pressed" }];
    cfgs.r1.mappings.global.vol_up = [{ action: "media_player.volume_up" }];
    cfgs.r2.problems = [{ where: "bindings.mute", button: "mute", kind: "trigger", category: "bad", text: "bad trigger", message: "not a valid trigger" }];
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
            cfgs[msg.remote_id].activities.push({ id: msg.name.toLowerCase().replace(/ /g, "_"), name: msg.name });
            return out();
          }
          case "qlick/activity/rename":
            cfgs[msg.remote_id].activities.find((a) => a.id === msg.activity_id).name = msg.name;
            return out();
          case "qlick/activity/delete": {
            const c = cfgs[msg.remote_id];
            c.activities = c.activities.filter((a) => a.id !== msg.activity_id);
            delete c.mappings[msg.activity_id];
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
          case "qlick/mapping/switch":
            (cfgs[msg.remote_id].mappings[msg.scope] ||= {})[msg.button] = { switch: msg.activity_id };
            return out();
          case "qlick/mapping/set": {
            if (JSON.stringify(msg.actions).includes("bad")) fail("mappings.global." + msg.button + ": not a valid action");
            const m = (cfgs[msg.remote_id].mappings[msg.scope] ||= {});
            if (msg.actions.length) m[msg.button] = msg.actions; else delete m[msg.button];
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
  const sels = `${root}.querySelectorAll("ha-selector")`;
  const rowBtn = (i) => `[...${root}.querySelectorAll(".row button")][${i}]`;
  const fire = (i, value) => q(`${sels}[${i}].dispatchEvent(new CustomEvent("value-changed", { detail: { value: ${JSON.stringify(value)} }, bubbles: true }))`);

  let r = await q(`(() => { const r = ${root};
    return { title: r.querySelector("h1").textContent, opts: [...r.querySelectorAll("#remote option")].map(o => o.textContent),
      buttons: r.querySelectorAll(".item").length, selectors: r.querySelectorAll("ha-selector").length,
      model: r.querySelector(".pick .note").textContent, empty: r.querySelector(".empty").hidden }; })()`);
  check("panel renders the remotes and the first one's buttons", r.title === "Qlick" && r.opts.join("|") === "Lounge|Bedroom" && r.buttons === 40, JSON.stringify(r));
  check("two editors, model shown, empty message hidden", r.selectors === 2 && r.model.includes("Harmony One") && r.empty === true, JSON.stringify(r));

  await q(`${root}.querySelector('[data-button="vol_up"]').click()`);
  r = await q(`(() => { const s = ${sels}; return { trig: JSON.stringify(s[0].value), act: JSON.stringify(s[1].value),
    head: ${root}.querySelectorAll("h3")[1].textContent, chips: [...${root}.querySelectorAll('[data-button="vol_up"] .chip')].map(c => c.textContent).join() }; })()`);
  check("a button loads its saved trigger and action", r.trig.includes("button.pressed") && r.act.includes("volume_up") && r.head === "Volume up on Lounge" && r.chips === "trigger,action", JSON.stringify(r));

  await fire(1, [{ action: "media_player.volume_down" }]);
  r = await q(`(() => ({ back: JSON.stringify(${sels}[1].value), save: ${rowBtn(0)}.disabled, status: ${root}.querySelector(".row .note").textContent,
    sets: window.__calls.filter(c => c.type.includes("/set")).length }))()`);
  check("editing hands the value back, enables Save and does not save", r.back.includes("volume_down") && !r.save && r.status === "Unsaved changes." && r.sets === 0, JSON.stringify(r));

  await q(`${rowBtn(0)}.click()`); await wait(100);
  r = await q(`(() => ({ sets: window.__calls.filter(c => c.type.includes("/set")), status: ${root}.querySelector(".row .note").textContent }))()`);
  check("Save sends only the changed part, with the remote id", r.sets.length === 1 && r.sets[0].type === "qlick/mapping/set" && r.sets[0].remote_id === "r1" && r.sets[0].button === "vol_up", JSON.stringify(r.sets));
  check("status says Saved", r.status === "Saved.", r.status);

  await fire(1, [{ bad: 1 }]);
  await q(`${rowBtn(0)}.click()`); await wait(100);
  r = await q(`(() => ({ errs: [...${root}.querySelectorAll(".error")].map(e => e.textContent), dirty: !${rowBtn(0)}.disabled }))()`);
  check("a refused action shows its message and stays unsaved", r.errs.some((t) => t.includes("not a valid action")) && r.dirty, JSON.stringify(r));
  await q(`${rowBtn(1)}.click()`);
  r = await q(`(() => ({ act: JSON.stringify(${sels}[1].value), err: [...${root}.querySelectorAll(".error")].map(e => e.textContent).join("") }))()`);
  check("Revert restores the saved action and clears the error", r.act.includes("volume_down") && r.err === "", JSON.stringify(r));

  await fire(0, [{ trigger: "bad" }]); await fire(1, [{ action: "light.toggle" }]);
  const before = await q(`window.__calls.length`);
  await q(`${rowBtn(0)}.click()`); await wait(100);
  r = await q(`(() => ({ sets: window.__calls.slice(${before}).map(c => c.type), errs: [...${root}.querySelectorAll(".error")].map(e => e.textContent) }))()`);
  check("a refused trigger stops the save before the action is sent", r.sets.join() === "qlick/binding/set" && r.errs[0].includes("not a valid trigger"), JSON.stringify(r));
  await q(`${rowBtn(1)}.click()`);

  await fire(1, [{ action: "a.b" }]);
  await q(`window.__answers.confirm = false; window.__dialogs.length = 0`);
  await q(`${root}.querySelector('[data-button="mute"]').click()`);
  r = await q(`(() => ({ head: ${root}.querySelectorAll("h3")[1].textContent, d: window.__dialogs.length }))()`);
  check("declining the discard prompt keeps the button", r.head === "Volume up on Lounge" && r.d === 1, JSON.stringify(r));
  await q(`${root}.querySelector("select").value = "r2"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(50);
  r = await q(`({ sel: ${root}.querySelector("select").value, d: window.__dialogs.length })`);
  check("declining also keeps the remote when switching remotes", r.sel === "r1" && r.d === 2, JSON.stringify(r));
  await q(`window.__answers.confirm = true`);
  await q(`${root}.querySelector("select").value = "r2"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  r = await q(`(() => ({ sel: ${root}.querySelector("select").value, banners: [...${root}.querySelectorAll(".banner:not([hidden])")].map(b => b.textContent), mark: ${root}.querySelectorAll(".item .chip").length, editor: ${root}.querySelector("div[hidden]") !== null }))()`);
  check("accepting switches remote; its problems show; its buttons are unmarked", r.sel === "r2" && r.banners.some((t) => t === "Mute: bad trigger") && r.mark === 0, JSON.stringify(r));

  r = await q(`(() => { try { return localStorage.getItem("qlick.lastRemote"); } catch (e) { return "unavailable"; } })()`);
  r = await q(`window.__loaded.join()`);
  check("the panel asks Home Assistant to load the editors' text", r.includes("fragment:config") && r.includes("backend:triggers"), r);

  // ---- problem pills ----
  await q(`window.__cfgs.r2.bindings.mute = [{ trigger: "state", entity_id: "event.gone" }];
           window.__cfgs.r2.mappings.global.mute = [{ action: "x.y" }];
           window.__cfgs.r2.problems = [{ where: "bindings.mute", button: "mute", kind: "trigger", category: "missing_entity", text: "missing entity in trigger" },
             { where: "mappings.global.mute", button: "mute", kind: "action", category: "bad", text: "bad action" },
             { where: "mappings.global.mute", button: "mute", kind: "action", category: "missing_device", text: "missing device in action" }];`);
  await q(`${root}.querySelector("select").value = "r1"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector("select").value = "r2"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  r = await q(`(() => { const chips = [...${root}.querySelectorAll('[data-button="mute"] .chip')];
    return { cls: chips.map(c => c.className).join("|"), titles: chips.map(c => c.title).join("|"), icons: ${root}.querySelectorAll('[data-button="mute"] .chip.bad ha-icon').length }; })()`);
  check("a trigger or action with a problem gets a red pill with an icon and its categories", r.cls === "chip bad|chip bad" && r.icons === 2 && r.titles === "missing entity in trigger|bad action; missing device in action", JSON.stringify(r));
  await q(`window.__cfgs.r2.problems = [{ where: "bindings.mute", button: "mute", kind: "trigger", category: "bad", text: "bad trigger", message: "m" }]`);
  await q(`${root}.querySelector("select").value = "r1"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector("select").value = "r2"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  r = await q(`[...${root}.querySelectorAll('[data-button="mute"] .chip')].map(c => c.className).join("|")`);
  check("only the pill with the problem turns red", r === "chip bad|chip", r);
  await q(`window.__cfgs.r2.bindings = {}; window.__cfgs.r2.mappings.global = {}; window.__cfgs.r2.problems = [];`);
  await q(`${root}.querySelector("select").value = "r1"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector("select").value = "r2"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);

  // ---- problems refresh when a button is selected ----
  await q(`window.__cfgs.r2.bindings.mute = [{ trigger: "state", entity_id: "event.e" }]; window.__cfgs.r2.problems = [];`);
  await q(`${root}.querySelector("select").value = "r1"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector("select").value = "r2"; ${root}.querySelector("select").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector('[data-button="mute"]').click()`); await wait(100);
  r = await q(`[...${root}.querySelectorAll('[data-button="mute"] .chip')].map(c => c.className).join("|")`);
  check("a bound button starts with a plain pill", r === "chip bound", r);
  await q(`window.__cfgs.r2.problems = [{ where: "bindings.mute", button: "mute", kind: "trigger", category: "missing_entity", text: "missing entity in trigger" }]`);
  await q(`${root}.querySelector('[data-button="mute"]').click()`); await wait(100);
  r = await q(`(() => ({ pills: [...${root}.querySelectorAll('[data-button="mute"] .chip')].map(c => c.className).join("|"), banner: [...${root}.querySelectorAll(".banner:not([hidden])")].map(b => b.textContent).join() }))()`);
  check("selecting the same button again turns the pill red and shows the banner", r.pills === "chip bad" && r.banner === "Mute: missing entity in trigger", JSON.stringify(r));
  await q(`window.__cfgs.r2.problems = [{ where: "bindings.mute", button: "mute", kind: "trigger", category: "missing_entity", text: "missing entity in trigger" },
    { where: "bindings.ghost", button: "ghost", kind: "trigger", category: "not_on_remote", text: "not on this remote" }]`);
  await q(`${root}.querySelector('[data-button="off"]').click()`); await wait(100);
  r = await q(`(() => { const lines = [...${root}.querySelectorAll(".banner[data-problem]")];
    return { texts: lines.map(l => l.textContent), links: lines.map(l => l.classList.contains("link")) }; })()`);
  check("a problem line names the button and the category; a button that is not on the remote is not a link",
    JSON.stringify(r.texts) === JSON.stringify(["Mute: missing entity in trigger", "ghost: not on this remote"]) && r.links.join() === "true,false", JSON.stringify(r));
  await q(`${root}.querySelector(".banner.link").click()`); await wait(100);
  r = await q(`${root}.querySelector(".item.sel")?.getAttribute("data-button")`);
  check("clicking a problem line opens that button", r === "mute", String(r));
  await q(`${root}.querySelector('[data-button="off"]').click()`); await wait(100);
  await q(`window.__cfgs.r2.problems = []`);
  await q(`${root}.querySelector('[data-button="off"]').click()`); await wait(100);
  r = await q(`[...${root}.querySelectorAll('[data-button="mute"] .chip')].map(c => c.className).join("|")`);
  check("selecting another button clears it once the problem is gone", r === "chip bound", r);
  await q(`window.__cfgs.r2.bindings = {}`);

  // ---- HAIR import (remote r2 is open; no bindings) ----
  r = await q(`(() => ({ btn: !${root}.querySelector(".pick button").hidden }))()`);
  check("the import button shows when HAIR has remotes", r.btn === true, JSON.stringify(r));
  await q(`${root}.querySelector(".pick button").click()`); await wait(150);
  r = await q(`(() => { const r = ${root}; const box = r.querySelector(".import");
    const sel = (b) => box.querySelector('select[data-button="' + b + '"]');
    return { open: !box.hidden, rows: box.querySelectorAll(".irow").length, play: sel("play").value, five: sel("num_5").value, mute: sel("mute").value,
      go: box.querySelector("button.go").textContent, opts: [...sel("mute").options].map(o => o.textContent).join("|") }; })()`);
  check("it opens with the name matches preselected", r.open && r.rows === 40 && r.play === "event.p" && r.five === "event.f" && r.mute === "" && r.go === "Import 2 triggers", JSON.stringify(r));
  check("each row offers the HAIR remote's triggers", r.opts === "none|Play|Five|Bad", r.opts);
  await q(`(() => { const s = ${root}.querySelector('.import select[data-button="mute"]'); s.value = "event.bad"; s.dispatchEvent(new Event("change")); })()`);
  await q(`${root}.querySelector(".import button.go").click()`); await wait(150);
  r = await q(`(() => { const box = ${root}.querySelector(".import");
    return { open: !box.hidden, msg: box.querySelector(".error")?.textContent, bound: [...${root}.querySelectorAll(".item .chip.bound")].length,
      errs: [...box.querySelectorAll(".irow .error")].map(e => e.textContent), go: box.querySelector("button.go").textContent }; })()`);
  check("a partly refused import keeps the screen open and says which failed", r.open && r.msg.includes("Imported 2") && r.errs.join() === "not a valid trigger" && r.bound === 2 && r.go === "Import 1 trigger", JSON.stringify(r));
  await q(`(() => { const s = ${root}.querySelector('.import select[data-button="mute"]'); s.value = ""; s.dispatchEvent(new Event("change")); })()`);
  r = await q(`${root}.querySelector(".import button.go").disabled`);
  check("with nothing picked, Import is disabled", r === true, String(r));
  await q(`[...${root}.querySelectorAll(".import button")].find(b => b.textContent === "Cancel").click()`);
  r = await q(`${root}.querySelector(".import").hidden`);
  check("Cancel closes it", r === true);

  r = await q(`(() => { try { return localStorage.getItem("qlick.lastRemote"); } catch (e) { return "unavailable"; } })()`);
  check("the chosen remote is remembered (or storage is unavailable without a crash)", r === "r2" || r === "unavailable", String(r));

  // ---- activities (remote r2 is open; it has none) ----
  const acts = `${root}.querySelector(".acts")`;
  const act = (cls) => `${acts}.querySelector("button.${cls}")`;
  const pickScope = async (id) => { await q(`(() => { const s = ${acts}.querySelector("select"); s.value = ${JSON.stringify(id)}; s.dispatchEvent(new Event("change")); })()`); await wait(50); };
  const typeName = (text) => q(`(() => { const i = ${acts}.querySelector("input"); i.value = ${JSON.stringify(text)}; i.dispatchEvent(new Event("input")); })()`);
  r = await q(`({ ren: ${act("rename")}.disabled, del: ${act("delete")}.disabled, fresh: ${act("new")}.disabled, text: ${acts}.textContent })`);
  check("without activities only New is available", r.ren && r.del && !r.fresh && r.text.includes("No activities yet"), JSON.stringify(r));
  await q(`${act("new")}.click()`);
  await typeName(" ");
  await q(`${act("ok")}.click()`); await wait(50);
  r = await q(`({ err: ${acts}.querySelector(".error")?.textContent, open: !!${acts}.querySelector("input") })`);
  check("a refused name shows why and keeps the field open", r.open && r.err === "An activity needs a name.", JSON.stringify(r));
  await typeName("Watch TV");
  await q(`${acts}.querySelector("input").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }))`); await wait(50);
  await q(`${act("new")}.click()`); await typeName("Music"); await q(`${act("ok")}.click()`); await wait(50);
  r = await q(`(() => { const s = ${acts}.querySelector("select"); return { opts: [...s.options].map(o => o.textContent).filter(t => ["Watch TV", "Music"].includes(t)).join("|"), sel: s.value }; })()`);
  check("new activities are listed and the newest is chosen", r.opts === "Watch TV|Music" && r.sel === "music", JSON.stringify(r));
  await q(`${act("rename")}.click()`);
  r = await q(`${acts}.querySelector("input").value`);
  await typeName("Radio"); await q(`${act("ok")}.click()`); await wait(50);
  let sent = await q(`window.__calls.at(-1)`);
  check("Rename starts from the current name and keeps the id", r === "Music" && sent.activity_id === "music" && sent.name === "Radio", JSON.stringify([r, sent]));
  await q(`window.__answers.confirm = false; ${act("delete")}.click()`); await wait(50);
  r = await q(`window.__cfgs.r2.activities.length`);
  await q(`window.__answers.confirm = true; ${act("delete")}.click()`); await wait(50);
  check("Delete asks first, then removes the chosen activity", r === 2 && (await q(`window.__cfgs.r2.activities.map(a => a.id).join()`)) === "watch_tv", String(r));

  // ---- an action per activity (r2 has Watch TV) ----
  const save = async () => { await q(`[...${root}.querySelectorAll("section .row button")].find(b => b.textContent === "Save").click()`); await wait(100); };
  const chips = (b) => q(`[...${root}.querySelectorAll('.item[data-button="${b}"] .chip')].map(c => c.className + ":" + c.textContent).join("|")`);
  await q(`window.__cfgs.r2.bindings = {}; window.__cfgs.r2.mappings.global = { mute: [{ action: "g.g" }] }; window.__cfgs.r2.problems = [];`);
  await q(`${root}.querySelector("#remote").value = "r1"; ${root}.querySelector("#remote").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector("#remote").value = "r2"; ${root}.querySelector("#remote").dispatchEvent(new Event("change"))`); await wait(100);
  await q(`${root}.querySelector('.item[data-button="mute"]').click()`); await wait(50);
  r = await q(`({ scope: ${acts}.querySelector("select").value, act: JSON.stringify(${sels}[1].value), del: ${act("delete")}.disabled })`);
  check("a remote opens on Global, which cannot be deleted", r.scope === "global" && r.act.includes("g.g") && r.del === true, JSON.stringify(r));
  await pickScope("watch_tv");
  r = await q(`({ act: JSON.stringify(${sels}[1].value), text: ${root}.querySelectorAll("section")[1].textContent })`);
  check("in an activity the action starts empty and says the global one is used", r.act === "[]" && r.text.includes("in Watch TV") && r.text.includes("the global setting is used"), JSON.stringify(r));
  check("the button list shows it runs the shared action", (await chips("mute")) === "chip shared:global", await chips("mute"));
  await fire(1, [{ action: "w.w" }]);
  await q(`window.__answers.confirm = false`); await pickScope("global");
  r = await q(`${acts}.querySelector("select").value`);
  await q(`window.__answers.confirm = true`);
  check("declining the discard prompt keeps the activity", r === "watch_tv", r);
  await save();
  sent = await q(`window.__calls.at(-1)`);
  check("Save sends the activity as the scope", sent.type === "qlick/mapping/set" && sent.scope === "watch_tv" && sent.button === "mute", JSON.stringify(sent));
  r = await q(`JSON.stringify(window.__cfgs.r2.mappings)`);
  check("and the shared action is untouched", r === JSON.stringify({ global: { mute: [{ action: "g.g" }] }, watch_tv: { mute: [{ action: "w.w" }] } }), r);
  check("the button now has its own action", (await chips("mute")) === "chip :action" || (await chips("mute")) === "chip:action", await chips("mute"));
  await pickScope("global");
  await q(`window.__cfgs.r2.problems = [{ where: "mappings.watch_tv.mute", button: "mute", kind: "action", scope: "watch_tv", category: "bad", text: "bad action" }]`);
  await q(`${root}.querySelector('.item[data-button="off"]').click()`); await wait(100);
  r = await q(`${root}.querySelector(".banner[data-problem]").textContent`);
  await q(`${root}.querySelector(".banner.link").click()`); await wait(100);
  sent = await q(`({ scope: ${acts}.querySelector("select").value, sel: ${root}.querySelector(".item.sel").getAttribute("data-button") })`);
  check("a problem names its activity, and clicking it goes there", r === "Mute in Watch TV: bad action" && sent.scope === "watch_tv" && sent.sel === "mute", JSON.stringify([r, sent]));
  await q(`window.__cfgs.r2.problems = []`);
  await q(`${act("delete")}.click()`); await wait(100);
  r = await q(`({ scope: ${acts}.querySelector("select").value, act: JSON.stringify(${sels}[1].value) })`);
  check("deleting the chosen activity goes back to Global", r.scope === "global" && r.act.includes("g.g"), JSON.stringify(r));

  // ---- a button that switches activity (r2 has no activities left) ----
  const choose = async (sel, value) => { await q(`(() => { const s = ${root}.querySelector("${sel}"); s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event("change")); })()`); await wait(20); };
  await choose("#kind", "switch");
  r = await q(`[...${root}.querySelector("#target").options].map(o => o.textContent).join("|")`);
  check("without activities a button can only switch to Off", r === "Off", r);
  await save();
  sent = await q(`window.__calls.at(-1)`);
  check("a switch to Off is saved as null and listed", sent.type === "qlick/mapping/switch" && sent.activity_id === null && (await chips("mute")).endsWith(":to Off"), JSON.stringify([sent, await chips("mute")]));
  await q(`${root}.querySelector('.item[data-button="off"]').click()`); await wait(50);
  await q(`${root}.querySelector('.item[data-button="mute"]').click()`); await wait(50);
  r = await q(`({ kind: ${root}.querySelector("#kind").value, to: ${root}.querySelector("#target").selectedOptions[0].textContent, save: ${root}.querySelector("section .row button").disabled })`);
  check("it loads back as a switch to Off", r.kind === "switch" && r.to === "Off" && r.save === true, JSON.stringify(r));
  await choose("#kind", "actions"); await fire(1, [{ action: "g.g" }]); await save();
  for (const name of ["Watch TV", "Music"]) { await q(`${act("new")}.click()`); await typeName(name); await q(`${act("ok")}.click()`); await wait(50); }
  await pickScope("global");
  await choose("#kind", "switch"); await choose("#target", "music");
  await choose("#kind", "actions");
  r = await q(`({ act: JSON.stringify(${sels}[1].value), status: ${root}.querySelector("section .row .note").textContent })`);
  check("changing to a switch and back loses nothing", r.act.includes("g.g") && r.status === "", JSON.stringify(r));
  await choose("#kind", "switch"); await choose("#target", "music");
  r = await q(`${sels}[1].parentElement.hidden`);
  await save();
  sent = await q(`window.__calls.at(-1)`);
  check("a switch hides the action editor and is saved as a switch", r === true && sent.type === "qlick/mapping/switch" && sent.activity_id === "music" && sent.scope === "global" && sent.button === "mute", JSON.stringify(sent));
  check("the button list says where it goes", (await chips("mute")).endsWith(":to Music"), await chips("mute"));
  await pickScope("music"); await q(`${act("delete")}.click()`); await wait(100);
  r = await q(`({ target: ${root}.querySelector("#target").selectedOptions[0].textContent, opts: ${root}.querySelector("#target").options.length })`);
  check("a switch to a deleted activity says so", r.target === "(deleted activity)" && r.opts === 3, JSON.stringify(r));
  await choose("#kind", "actions"); await fire(1, [{ action: "n.n" }]); await save();
  r = await q(`JSON.stringify(window.__cfgs.r2.mappings.global.mute)`);
  check("a switch can be turned back into an action", r === JSON.stringify([{ action: "n.n" }]), r);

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
