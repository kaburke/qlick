// Use the setup panel in headless Chromium, with the buttons on the image of the remote.
const { MODEL, check, finish } = require("./browser.js");
const { openPanel } = require("./panel_page.js");

(async () => {
  const { browser, page, errors, asked } = await openPanel();
  page.setDefaultTimeout(3000);
  const panel = page.locator("qlick-panel");
  const q = (fn, arg) => page.evaluate(fn, arg);
  const wait = (ms = 60) => page.waitForTimeout(ms);
  const tab = async (id) => { await panel.locator(`[data-tab="${id}"]`).click(); await wait(); };
  const key = (id) => panel.locator(`.key[data-button="${id}"]`);
  const pick = async (id) => { await key(id).locator(".shape").click(); await wait(); };
  const marks = (id) => key(id).getAttribute("class");
  const words = (id) => key(id).getAttribute("aria-label");
  const badges = () => panel.locator(".imagebox > .remoteview .badge ha-icon").evaluateAll((all) => all.map((e) => e.getAttribute("icon")).join());
  const title = () => panel.locator(".editor h3 .name").textContent();
  const edit = async (which, value) => {
    await panel.locator(".editor ha-selector").nth(["triggers", "holdTriggers", "actions"].indexOf(which)).evaluate((e, v) => e.dispatchEvent(new CustomEvent("value-changed", { detail: { value: v } })), value);
    await wait();
  };
  const last = () => q(() => window.__calls.at(-1));
  const own = () => panel.locator(".aside .item .name").allTextContents().then((t) => t.join());
  let r;
  await panel.locator(".tabs button").first().waitFor();

  // ---- the image and what it shows ----
  await tab("actions");
  check("the image has every button, and there is no list", (await key("off").count()) === 1 && (await panel.locator(".imagebox .key[tabindex]").count()) === MODEL.buttons.length && (await panel.locator(".item").count()) === 0);
  check("it is the same version as the panel", asked.includes("/qlick_static/qlick-remote-view.js?v=1.2.3") && asked.includes("/qlick_remotes/harmony_one.json?v=1.2.3"), asked.join());
  check("a button with an action is marked, and one without is not", (await marks("vol_up")) === "key set" && (await marks("mute")) === "key untriggered" && (await words("mute")) === "Mute: No action is set, no trigger" && (await words("vol_up")) === "Volume up: An action is set", await marks("vol_up"));
  await q(() => {
    const c = window.__cfgs.r1;
    c.activities = [{ id: "tv", name: "TV", icon: "mdi:television", devices: [] }, { id: "music", name: "Music", icon: null, devices: [] }];
    Object.assign(c.mappings, { off: { switch: null }, help: { switch: "@current" }, num_1: { switch: "tv" }, num_2: { switch: "music" }, play: { actions: { press: { tv: [{ action: "a.b" }] } } }, stop: { actions: { press: { tv: [{ action: "a.b" }] } } }, ok: { actions: { press: { global: [{ action: "a.b" }] }, hold: { tv: [{ action: "a.b" }] } } } });
    Object.assign(c.bindings, { off: { hold: [{ trigger: "t" }] }, play: { press: [{ trigger: "t" }] }, ok: { press: [{ trigger: "t" }] } });
    c.problems = [{ where: "mappings.tv.stop.press", button: "stop", scope: "tv", kind: "action", category: "missing", text: "missing entity in action" }];
  });
  await panel.locator("#remote").selectOption("r2"); await wait(100);
  check("another remote of the same model does not load the image again", asked.filter((a) => a.includes("harmony_one")).length === 1);
  await tab("triggers");
  check("in the Triggers tab, a button without a trigger is dashed too", (await marks("mute")) === "key untriggered" && (await marks("vol_up")) === "key untriggered", await marks("mute"));
  await panel.locator("#remote").selectOption("r1"); await wait(100);
  await tab("actions");
  check("a switch button has the icon of what it switches to", (await badges()) === "mdi:power,mdi:help-circle,mdi:television,mdi:play-circle", await badges());
  check("a switch button says where to, and that it has no trigger", (await marks("num_1")) === "key switch untriggered" && (await words("num_1")) === "1: switches to TV, no trigger" && (await marks("off")) === "key switch", await words("num_1"));
  check("Hold with actions in any scope but no trigger is dashed too, in full words", (await marks("ok")) === "key set untriggered" && (await words("ok")) === "OK: An action is set, no Hold trigger", await words("ok"));
  await panel.locator("#scope").selectOption("tv"); await wait();
  check("in an activity: its own action, the global one, and a problem", (await marks("play")) === "key set" && (await marks("vol_up")) === "key global" && (await marks("stop")) === "key bad untriggered" && (await words("stop")).startsWith("Stop: missing entity in action") && (await badges()).includes("mdi:alert-circle"), await marks("stop"));
  await tab("triggers");
  check("in the Triggers tab, only the outline says whether there is a trigger", (await marks("play")) === "key" && (await words("play")) === "Play: A trigger is set" && (await marks("num_1")) === "key untriggered" && (await words("num_1")) === "1: No trigger is set" && (await badges()) === "", await badges());
  check("and so is a button that misses only its Hold trigger", (await marks("ok")) === "key untriggered" && (await words("ok")) === "OK: A trigger is set, no Hold trigger", await words("ok"));
  r = await panel.locator(".legend > span").allTextContents();
  check("the legend follows the tab", r.join() === "Trigger set,Missing a trigger,Problem,Unsaved changes" && (await panel.locator(".legend .sample .key").first().getAttribute("class")) === "key", r.join());
  await tab("actions");
  const high = () => panel.locator(".bar").evaluate((e) => [e.offsetHeight, e.nextElementSibling.offsetTop].join());
  r = [await high()];
  await tab("triggers"); r.push(await high());
  await tab("actions");
  check("the row above the buttons is as high in both tabs", r[0] === r[1] && r[0].startsWith("33,"), r.join(" "));
  check("a legend entry looks like what it explains", (await panel.locator(".legend .sample .key.global").count()) === 1 && (await panel.locator(".legend .sample .key.untriggered").count()) === 1 && (await panel.locator(".legend > span").count()) === 7);

  // ---- choosing and editing ----
  await pick("play");
  check("a click opens the button, with a ring around it", (await title()) === "Play on Lounge" && (await marks("play")) === "key set chosen" && (await key("play").getAttribute("aria-pressed")) === "true");
  await edit("actions", [{ action: "x.y" }]);
  check("an unsaved change is marked on it", (await badges()).includes("mdi:pencil") && (await words("play")).endsWith("unsaved changes") && (await marks("play")) === "key set unsaved chosen");
  r = await key("play").evaluate((e) => [".shape", "text"].map((s) => getComputedStyle(e.querySelector(s)).fill).join(" "));
  check("in the warning colour", r === "rgb(255, 166, 0) rgb(28, 28, 28)", r);
  await q(() => { window.__answers.confirm = false; window.__dialogs.length = 0; });
  await pick("mute");
  check("another button asks first", (await title()) === "Play on Lounge" && (await marks("mute")) === "key untriggered" && (await q(() => window.__dialogs.length)) === 1);
  await q(() => { window.__answers.confirm = true; });
  await panel.locator(".savebutton").click(); await wait(100);
  check("saving removes the mark", !(await badges()).includes("mdi:pencil") && (await last()).button === "play");
  await key("num_4").scrollIntoViewIfNeeded();
  const one = await key("num_4").locator(".shape").boundingBox();
  await page.mouse.click(one.x - 5, one.y + 5); await wait();
  check("a click just beside a button counts for it", (await title()) === "4 on Lounge");
  await key("ok").focus(); await page.keyboard.press("Enter"); await wait();
  check("the keyboard works too, and keeps its place", (await title()) === "OK on Lounge" && await q(() => window.__p._image.view.element.shadowRoot.activeElement?.dataset.button === "ok"));

  // ---- buttons that are one piece ----
  const pencil = async (id) => {
    await pick(id);
    await edit("actions", [{ action: "x.z" }]);
    const [at, of] = [await panel.locator(".imagebox > .remoteview .badge.unsaved").boundingBox(), await key(id).locator(".shape").boundingBox()];
    await panel.locator(".revertbutton").click(); await wait();
    return (at.y + at.height / 2 - of.y) / of.height;
  };
  r = [await pencil("vol_up"), await pencil("vol_down")];
  check("the pencil of the lower one is at its bottom, away from the label", r[0] < 0.2 && r[1] > 0.8, r.join());
  check("the groove between two buttons is only for the card", !(await panel.locator(".imagebox .groove").first().isVisible()));
  check("the label is between them", (await panel.locator(".imagebox .label.printed").allTextContents()).join() === "Vol,Ch");

  // ---- the size ----
  r = await panel.locator(".imagebox .stage").first().boundingBox();
  const low = r.height;
  check("in a low window it keeps the size that can still be used, and the card scrolls", Math.abs(low - 855) < 5 && await panel.locator(".buttons").evaluate((e) => e.scrollHeight > e.clientHeight && e.getBoundingClientRect().bottom <= innerHeight), low);
  await page.setViewportSize({ width: 1100, height: 1400 }); await wait(150);
  r = await panel.locator(".imagebox .stage").first().boundingBox();
  check("in a high one it grows, and everything fits", r.height > low + 50 && (await panel.locator(".aside").boundingBox()).x > r.x + r.width && await panel.locator(".buttons").evaluate((e) => e.scrollHeight <= e.clientHeight), r.height);
  await page.setViewportSize({ width: 1100, height: 900 }); await wait(150);

  // ---- own buttons ----
  await tab("triggers");
  for (const name of ["Netflix", "Lights", "Fan"]) {
    await panel.locator(".newbutton").click(); await panel.locator(".naming input").fill(name); await panel.locator(".naming .ok").click(); await wait(100);
  }
  check("own buttons are beside the image, and a new one is opened", (await own()) === "Netflix,Lights,Fan" && (await title()) === "Fan on Lounge" && (await panel.locator(".aside .item.sel .name").textContent()) === "Fan" && (await panel.locator(".key.chosen").count()) === 0);
  const move = async (oldIndex, newIndex) => { await panel.locator(".aside ha-sortable").evaluate((e, d) => e.dispatchEvent(new CustomEvent("item-moved", { detail: d, bubbles: true })), { oldIndex, newIndex }); await wait(100); };
  check("they can be dragged by a handle", (await panel.locator(".aside .item .handle").count()) === 3);
  await move(2, 0);
  r = await last();
  check("dragging one saves its place", r.type === "qlick/button/move" && r.button === "fan" && r.position === 0 && (await own()) === "Fan,Netflix,Lights", JSON.stringify(r));
  await q(() => { window.__refuse = true; });
  await move(0, 2);
  check("a refused move goes back and says why", (await own()) === "Fan,Netflix,Lights" && (await panel.locator(".banner").first().textContent()).includes("no such place"));
  await q(() => { window.__refuse = false; });
  await tab("actions");
  check("in the Actions tab they are only to choose", (await own()) === "Fan,Netflix,Lights" && (await panel.locator(".aside .handle, .aside .more").count()) === 0);
  await panel.locator(".aside .item").nth(1).click(); await wait();
  check("a click opens one", (await title()) === "Netflix on Lounge");

  await q(() => {
    const c = window.__cfgs.r1;
    c.activities[1].name = "Listen to music in the whole house";
    c.mappings.netflix = { switch: "music" };
  });
  await panel.locator("#remote").selectOption("r2"); await wait(100);
  await panel.locator("#remote").selectOption("r1"); await wait(100);
  r = await panel.locator('.aside .item[data-button="netflix"]').evaluate((e) => {
    const [name, labels] = [".name", ".labels"].map((s) => e.querySelector(s).getBoundingClientRect());
    return { below: labels.top >= name.bottom, name: name.height, wide: e.scrollWidth > e.clientWidth };
  });
  check("labels that don't fit beside a name go below it", r.below && r.name < 30 && !r.wide, JSON.stringify(r));
  await q(() => { const c = window.__cfgs.r1; c.activities[1].name = "Music"; delete c.mappings.netflix; });
  await panel.locator("#remote").selectOption("r2"); await wait(100);
  await panel.locator("#remote").selectOption("r1"); await wait(100);
  await panel.locator(".aside .item").nth(1).click(); await wait();

  // ---- the list ----
  const view = panel.locator(".viewbtn");
  check("there is a button for the list", (await view.textContent()) === "Show list");
  await view.click(); await wait();
  r = await panel.locator(".item .name").allTextContents();
  check("the list has all buttons, with the same one open, and the own ones in their order", r.length === 43 && r.slice(-3).join() === "Fan,Netflix,Lights" && (await panel.locator(".item.sel .name").textContent()) === "Netflix" && (await panel.locator(".imagebox").count()) === 0 && (await view.textContent()) === "Show image", r.join());
  check("the choice is remembered", (await q(() => localStorage.getItem("qlick.buttonView"))) === "list");
  await view.click(); await wait();
  check("and back to the image", (await panel.locator(".imagebox .key[tabindex]").count()) === 40 && (await panel.locator(".item").count()) === 3);

  // ---- icons ----
  await tab("activities");
  const icons = () => panel.locator(".aitem .open ha-icon").evaluateAll((all) => all.map((e) => e.getAttribute("icon")).join());
  check("the list of activities shows the same icons", (await icons()) === "mdi:television,mdi:play-circle,mdi:power,mdi:help-circle", await icons());
  await panel.locator('.aitem[data-target="music"] .open').click(); await wait();
  const icon = async (value) => { await panel.locator(".iconpart ha-selector").evaluate((e, v) => e.dispatchEvent(new CustomEvent("value-changed", { detail: { value: v } })), value); await wait(); };
  const save = async () => { await panel.locator(".saveactivity").click(); await wait(120); };
  const bar = () => panel.locator(".detail .savebar .what").textContent();
  const shown = () => panel.locator(".iconpart ha-selector").evaluate((e) => e.value);
  check("an activity without an icon has nothing to save", (await shown()) === undefined && (await bar()) === "Music");
  await icon("mdi:music");
  check("an icon is a draft until Save", (await shown()) === "mdi:music" && (await bar()).includes("Unsaved changes") && (await icons()).includes("mdi:play-circle"));
  await save();
  r = await last();
  check("Save saves it", r.type === "qlick/icon/set" && r.target === "music" && r.icon === "mdi:music" && (await icons()).startsWith("mdi:television,mdi:music") && (await bar()).endsWith("Saved."), JSON.stringify(r));
  await icon("bad"); await save();
  check("a refused one says why, beside it", (await panel.locator('[data-error="icon"]').textContent()).startsWith("An icon needs") && (await bar()).includes("Not everything"));
  await icon(undefined); await save();
  r = await last();
  check("it can be removed", r.icon === null && (await shown()) === undefined && (await bar()).endsWith("Saved."), JSON.stringify(r));
  await panel.locator('.aitem[data-target="off"] .open').click(); await wait();
  check("Off has an icon too", (await shown()) === "mdi:power" && (await bar()) === "Off", await bar());
  await icon("mdi:sleep"); await save();
  r = await last();
  check("which can be changed", r.type === "qlick/icon/set" && r.target === null && r.icon === "mdi:sleep" && (await icons()).includes("mdi:sleep,mdi:help-circle"), JSON.stringify(r));
  await panel.locator('.aitem[data-target="@current"] .open').click(); await wait();
  await icon(undefined); await save();
  r = await last();
  check("and Help's can be removed", r.target === "@current" && r.icon === null && (await shown()) === undefined && (await icons()).endsWith("mdi:sleep,mdi:play-circle"), JSON.stringify(r));

  // ---- a phone ----
  await page.setViewportSize({ width: 360, height: 700 });
  await q(() => { window.__p.narrow = true; });
  await tab("actions"); await wait(100);
  r = { image: await panel.locator(".imagebox .stage").first().boundingBox(), own: await panel.locator(".aside").boundingBox(), width: await q(() => document.documentElement.scrollWidth) };
  check("on a phone the own buttons are below the image, and nothing is too wide", r.own.y >= r.image.y + r.image.height && r.width <= 360, JSON.stringify(r));
  check("no button has a ring there", (await panel.locator(".key.chosen").count()) === 0);
  await pick("mute");
  check("a tap opens the button in place of the image", (await title()) === "Mute on Lounge" && !(await panel.locator(".imagebox").isVisible()));
  await panel.locator(".editor .back").click(); await wait();
  check("and back", await panel.locator(".imagebox").isVisible());

  if (process.env.QLICK_SCREENSHOT) await page.screenshot({ path: process.env.QLICK_SCREENSHOT, fullPage: true });
  check("no page errors", errors.length === 0, errors.join(" | "));

  // ---- without the image ----
  await page.unroute("**/*");
  await q(() => { window.__cfgs.r2.remote.id = "gone"; });
  await page.route("**/gone.json*", (route) => route.fulfill({ status: 404, body: "" }));
  await panel.locator("#remote").selectOption("r2"); await wait(150);
  check("without its image, the panel says so and shows the list", (await panel.locator(".item").count()) === 40 && (await panel.locator(".buttons .note").first().textContent()).includes("could not be shown") && !(await view.isVisible()));
  await finish(browser);
})().catch((err) => { console.error(err); process.exit(1); });
