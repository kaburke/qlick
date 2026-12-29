// The setup panel on a page of its own, with fake editors and a fake backend. `view` is how the
// buttons are shown, "image" or "list", as if it was chosen before.
const { MODEL, openPage } = require("./browser.js");

async function openPanel({ view } = {}) {
  const { browser, page, errors, asked } = await openPage({
    viewport: { width: 1100, height: 900 },
    html: "<html><body style='--primary-color: #0099cc; --divider-color: #cccccc'></body></html>",
  });

  await page.evaluate(({ model, view }) => {
    customElements.define("ha-selector", class extends HTMLElement {});
    if (view) localStorage.setItem("qlick.buttonView", view);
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
    const mk = (id, name) => ({ id, name, remote: model, activities: [], bindings: {}, mappings: {}, problems: [], icons: { off: "mdi:power", help: "mdi:help-circle" } });
    const cfgs = { r1: mk("r1", "Lounge"), r2: mk("r2", "Bedroom") };
    cfgs.r1.bindings.vol_up = { press: [{ trigger: "button.pressed" }] };
    cfgs.r1.mappings.vol_up = { actions: { press: { global: [{ action: "media_player.volume_up" }] } } };
    cfgs.r2.problems = [{ where: "bindings.mute.press", button: "mute", gesture: "press", kind: "trigger", category: "bad", text: "bad trigger", message: "not a valid trigger" }];
    for (const c of Object.values(cfgs)) {
      c.own_buttons = [];
      c.remote = { ...model, groups: [...model.groups, { id: "added", label: "Added buttons" }], buttons: [...model.buttons] };
    }
    window.__cfgs = cfgs;
    const source = (id, name, ...choices) => ({ id, name, choices });
    const all = ["press", "repeat", "hold"];
    window.__source = [{ id: "h1", name: "Onkyo Ctrl Remote", buttons: [
      source("p", "Play", ...all), source("f", "Five", "press"), source("bad", "Bad", ...all), source("h", "Hold", "repeat") ] }];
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
        const fail = (m, part = "config") => { throw { code: `invalid_${part}`, message: m }; };
        const isBad = (lists) => Object.keys(lists).find((g) => JSON.stringify(lists[g]).includes("bad"));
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
          case "qlick/icon/set": {
            if (msg.icon === "bad") fail("An icon needs a name such as mdi:movie.");
            const c = cfgs[msg.remote_id], key = msg.target === null ? "off" : msg.target === "@current" ? "help" : null;
            if (key) c.icons[key] = msg.icon;
            else c.activities.find((a) => a.id === msg.target).icon = msg.icon;
            return out();
          }
          case "qlick/button/move": {
            if (window.__refuse) fail("There is no such place in the list of buttons.");
            const c = cfgs[msg.remote_id], own = c.own_buttons;
            own.splice(msg.position, 0, ...own.splice(own.indexOf(msg.button), 1));
            c.remote.buttons = [...c.remote.buttons.filter((b) => !own.includes(b.id)), ...own.map((id) => c.remote.buttons.find((b) => b.id === id))];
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
              else for (const lists of Object.values(m.actions || {})) delete lists[msg.activity_id];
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
              else c.bindings[b] = { press: [{ trigger: "press", of: e.source_button }], ...(e.choice === "press" ? {} : { hold: [{ trigger: e.choice, of: e.source_button }] }) };
            }
            return { ...out(), failed };
          }
          case "qlick/suggestions/propose": return JSON.parse(JSON.stringify(window.__proposed));
          case "qlick/suggestions/apply": {
            const c = cfgs[msg.remote_id], failed = {};
            for (const b of Object.keys(msg.picks)) {
              if (msg.picks[b] === null) delete c.mappings[b].actions.press[msg.activity_id];
              else if (b === "stop") failed[b] = "not a valid action";
              else ((c.mappings[b] ||= { actions: {} }).actions.press ||= {})[msg.activity_id] = [{ action: "s." + b }];
            }
            return { ...out(), failed };
          }
          case "qlick/binding/set": {
            if (window.__refuse) fail("That button does not exist.");
            if (isBad(msg.triggers)) fail("bindings." + msg.button + ": not a valid trigger", isBad(msg.triggers));
            const { bindings } = cfgs[msg.remote_id];
            bindings[msg.button] = { ...bindings[msg.button], ...msg.triggers };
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
            if (isBad(msg.actions)) fail("mappings.global." + msg.button + ": not a valid action", isBad(msg.actions));
            const { actions } = (cfgs[msg.remote_id].mappings[msg.button] ||= { actions: {} });
            for (const [g, list] of Object.entries(msg.actions)) (actions[g] ||= {})[msg.scope] = list;
            return out();
          }
        }
        throw new Error("unexpected " + msg.type);
      },
    };
  }, { model: MODEL, view });
  await page.addScriptTag({ type: "module", url: "/qlick_static/qlick-panel.js?v=1.2.3" });
  await page.evaluate(() => {
    const el = document.createElement("qlick-panel");
    document.body.appendChild(el);
    el.narrow = false; el.route = { path: "" }; el.panel = {};
    el.hass = window.__hass;
    window.__p = el;
  });
  return { browser, page, errors, asked };
}

module.exports = { openPanel };
