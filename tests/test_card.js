// Use the remote card in headless Chromium, on the width of a phone, with a fake Home Assistant.
const { MODEL, check, openPage, finish } = require("./browser.js");

// Another model: a small, wide remote without an area for the user's own buttons.
const WIDE = {
  id: "wide", name: "Wide", groups: [{ id: "g", label: "G" }],
  buttons: ["a", "b", "c"].map((id) => ({ id, label: id.toUpperCase(), group: "g" })),
  image: { view: [0, 0, 400, 100], outline: "M0,0H400V100H0Z", keys: { a: { box: [20, 30, 40, 40] }, b: { box: [180, 30, 40, 40] }, c: { box: [340, 30, 40, 40] } } },
};

(async () => {
  const { browser, page, errors, asked } = await openPage({
    viewport: { width: 390, height: 800 }, hasTouch: true, definitions: { "wide.json": WIDE },
    html: "<html><head><meta name='viewport' content='width=device-width'></head><body style='margin: 0; --header-height: 0px'></body></html>",
  });
  await page.evaluate(() => {
    // Home Assistant's card is a block. Its own style does not reach into the shadow root.
    customElements.define("ha-card", class extends HTMLElement { connectedCallback() { this.style.display = "block"; } });
    window.__sent = [];
    window.__delay = 0;
    window.__hass = (attributes, state = "on") => ({
      entities: { "remote.tv": { entity_id: "remote.tv", platform: "other" }, "remote.lounge": { entity_id: "remote.lounge", platform: "qlick" } },
      states: attributes ? { "remote.lounge": { state, attributes } } : {},
      callService: async (domain, service, data) => {
        window.__sent.push([domain, service, data.entity_id, ...data.command, ...(data.hold_secs > 0 ? ["held"] : [])].join(" "));
        await new Promise((done) => setTimeout(done, window.__delay));
        if (window.__refuse) throw new Error("refused");
      },
    });
    window.__show = (more = {}, state) => { window.__card.hass = window.__hass({ model: "harmony_one", own_buttons: [], switching: false, current_activity: null, ...more }, state); };
    window.__make = (config = {}) => {
      const card = window.__card = document.createElement("qlick-remote-card");
      card.setConfig({ type: "custom:qlick-remote-card", entity: "remote.lounge", ...config });
      document.body.replaceChildren(card);
      return card;
    };
  });
  await page.addScriptTag({ type: "module", url: "/qlick_static/qlick-remote-card.js?v=1.2.3" });
  page.setDefaultTimeout(3000);
  const q = (fn, arg) => page.evaluate(fn, arg);
  const wait = (ms) => page.waitForTimeout(ms);
  const card = page.locator("qlick-remote-card");
  const show = async (...args) => { await q((a) => window.__show(...a), args); await wait(80); };
  const fresh = async (...args) => { await q(() => { window.__make(); }); await show(...args); await card.locator("svg").waitFor(); await wait(80); };
  const height = async () => Math.round((await card.locator("svg").boundingBox()).height);
  const sent = () => q(() => window.__sent.splice(0));
  const line = () => card.locator(".activity").textContent();
  const key = (id) => card.locator(`.key[data-button="${id}"]`);
  const shape = (id) => key(id).locator(".shape").boundingBox();
  let r;

  // ---- what Home Assistant asks ----
  r = await q(() => {
    const type = customElements.get("qlick-remote-card");
    let refused = "";
    try { new type().setConfig({}); } catch (err) { refused = err.message; }
    return { listed: window.customCards.map((c) => c.type).join(), stub: type.getStubConfig(window.__hass()).entity, form: type.getConfigForm().schema.map((s) => s.name).join(), refused };
  });
  check("the card is listed, starts from a Qlick remote and refuses a config without one", r.listed === "qlick-remote-card" && r.stub === "remote.lounge" && r.form === "entity,glow_color,glow_strength,own_button_look" && r.refused === "Choose a Qlick remote.", JSON.stringify(r));
  check("nothing else is loaded until a card is shown", asked.join() === "/qlick_static/qlick-remote-card.js?v=1.2.3", asked.join());

  // ---- the remote ----
  await fresh();
  check("the view and the definition are loaded with the version of the card", asked.slice(1).join() === "/qlick_static/qlick-remote-view.js?v=1.2.3,/qlick_remotes/harmony_one.json?v=1.2.3", asked.join());
  check("every button is on it", (await card.locator(".key").count()) === MODEL.buttons.length);
  check("without own buttons, the touchscreen is left out", (await card.locator(".edge").count()) === 2 && (await card.locator(".screen").count()) === 0);
  const NARROW = 390 - 24;
  const short = 904 - 217; // what is left of the image
  r = await height();
  check("the remote is as high as the one that was tested on a phone", Math.abs(r - 800) < 5, r);
  check("nothing is wider than the screen", await q(() => document.documentElement.scrollWidth <= innerWidth));

  const PIECES = MODEL.image.pieces;
  const fill = (id) => key(id).locator(".shape").evaluate((e) => getComputedStyle(e).fill);
  check("buttons that are one piece are drawn as one, with one glow", (await card.locator(".piece").count()) === PIECES.length && (await card.locator(".glow path").count()) === MODEL.buttons.length - PIECES.length && (await fill("vol_up")) === "rgba(0, 0, 0, 0)", await fill("vol_up"));
  check("volume and channel say which is which", (await card.locator(".label").allTextContents()).join() === "Vol,Ch");
  check("only a rocker is shaded as one", (await card.locator(".piece.rocker").count()) === 3);

  // ---- the line above it ----
  check("the line says Off", (await line()) === "Off");
  await show({ current_activity: "Watch TV" });
  check("or the current activity", (await line()) === "Watch TV");
  await show({ current_activity: "Watch TV", switching: true });
  check("or that a switch is in progress", (await line()) === "Switching\u2026");

  // ---- tapping ----
  for (const b of MODEL.buttons) await key(b.id).locator(".shape").click();
  r = await sent();
  check("a tap presses each button through the entity", r.join() === MODEL.buttons.map((b) => `remote send_command remote.lounge ${b.id}`).join(), r.join());
  await wait(400);
  await key("play").locator(".shape").click();
  check("the button lights up", await key("play").evaluate((e) => e.classList.contains("lit")));
  check("and not the rest of its piece", (await fill("play")) === "rgb(0, 154, 199)" && (await fill("pause")) === "rgba(0, 0, 0, 0)", await fill("play"));
  await wait(450);
  check("for a moment", (await card.locator(".lit").count()) === 0);
  await sent();
  const tap = (x, y) => page.mouse.click(x, y);
  let [one, two] = [await shape("num_1"), await shape("num_2")];
  await tap(one.x + one.width + 5, one.y + one.height / 2);
  await tap(two.x - 5, one.y + one.height / 2);
  check("beside a button, the nearest one is pressed", (await sent()).map((s) => s.split(" ").at(-1)).join() === "num_1,num_2");
  const off = await shape("off");
  await tap(off.x + off.width * 4, off.y + off.height / 2);
  check("far from every button, nothing is", (await sent()).length === 0);
  await key("ok").focus(); await page.keyboard.press("Enter");
  check("the keyboard works too", (await sent()).join() === "remote send_command remote.lounge ok");

  // ---- holding ----
  let last; // what was sent, without the entity
  const holdAt = async (at, ms, then = () => page.mouse.up()) => {
    await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
    await page.mouse.down(); await wait(ms); await then(); await wait(50);
    last = (await sent()).map((s) => s.split(" ").slice(3).join(" "));
    return last.length;
  };
  const hold = async (id, ...more) => holdAt(await shape(id), ...more);
  r = await hold("vol_up", 1000);
  check("holding a button that normally repeats repeats it, as held", r >= 4 && r <= 9 && last.every((s) => s === "vol_up held"), last.join());
  await wait(400);
  check("letting go ends that, and nothing stays lit", (await sent()).length === 0 && (await card.locator(".lit").count()) === 0);
  await q(() => { window.__delay = 300; });
  r = await hold("vol_up", 1000);
  check("a repeat waits for the last one", r <= 3, r);
  await wait(400);
  check("so nothing is left to run after letting go", (await sent()).length === 0);
  await q(() => { window.__delay = 0; });
  check("any other button is held once, and letting go is not a press", (await hold("play", 1200)) === 1 && last.join() === "play held", last.join());
  r = 0;
  await hold("play", 600, async () => { r = await q(() => window.__sent.length); await page.mouse.up(); });
  check("before it is let go", r === 1, r);
  check("a tap that takes a little longer is still a press", (await hold("play", 350)) === 1 && last.join() === "play", last.join());
  check("a short press of a repeating one too", (await hold("vol_up", 100)) === 1 && last.join() === "vol_up", last.join());
  r = await hold("vol_up", 600, () => page.mouse.move(2, 2));
  await wait(300);
  check("leaving the button ends it", r > 0 && (await sent()).length === 0, r);
  await page.mouse.up();
  await q(() => { window.__refuse = true; });
  check("a refused press isn't repeated", (await hold("vol_up", 900)) === 1);
  await q(() => { window.__refuse = false; });
  r = await hold("vol_up", 600, () => q(() => window.__card.remove()));
  await wait(300);
  check("so does closing the dashboard", r > 0 && (await sent()).length === 0, r);
  await page.mouse.up();

  // ---- with a finger ----
  await fresh();
  const touch = await page.context().newCDPSession(page);
  const finger = (type, x, y) => touch.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  const press = async (id, moves, ms) => {
    const at = await shape(id);
    const [x, y] = [at.x + at.width / 2, at.y + at.height / 2];
    await finger("touchStart", x, y); await wait(ms);
    for (const dy of moves) await finger("touchMove", x, y + dy);
    await wait(200); await finger("touchEnd"); await wait(100);
    return { sent: (await sent()).length, scrolled: await q(() => { const y = scrollY; scrollTo(0, 0); return y; }) };
  };
  r = await press("vol_up", [], 800);
  check("holding repeats with a finger too", r.sent >= 4 && r.scrolled === 0, JSON.stringify(r));
  r = await press("vol_up", [-5, -15, -40, -80], 800);
  check("a finger that moves while it holds does not scroll the page", r.sent >= 4 && r.scrolled === 0, JSON.stringify(r));
  r = await press("vol_up", [-5, -15, -40, -80, -120], 20);
  check("swiping over a button scrolls, and presses nothing", r.sent === 0 && r.scrolled > 50, JSON.stringify(r));
  r = await press("play", [], 800);
  check("holding any other button with a finger holds it once", r.sent === 1, JSON.stringify(r));

  // ---- own buttons ----
  const own = (n) => Array.from({ length: n }, (_, i) => ({ id: `own_${i}`, name: `Own ${i}` }));
  const names = () => card.locator(".own").allTextContents().then((t) => t.join());
  await fresh({ own_buttons: own(3) });
  check("with own buttons, the touchscreen is there and has them in their order", (await card.locator(".edge").count()) === 0 && (await names()) === "Own 0,Own 1,Own 2" && (await card.locator(".screen .own").count()) === 3);
  r = await card.locator(".screen").evaluate((e) => getComputedStyle(e).gridTemplateColumns.split(" ").length);
  check("in one column while they fit, without pages", r === 1 && (await card.locator(".page").count()) === 0, r);
  await card.locator(".own").nth(1).click();
  check("tapping one presses it and lights it", (await sent()).join() === "remote send_command remote.lounge own_1" && (await card.locator(".own.lit").count()) === 1);
  await holdAt(await card.locator(".own").nth(2).boundingBox(), 800);
  check("holding one holds it", last.join() === "own_2 held" && (await card.locator(".own.lit").count()) === 0, last.join());
  await card.locator(".own").nth(2).focus(); await page.keyboard.press("Enter"); await wait(50);
  check("the keyboard presses one, also after holding it", (await sent()).join() === "remote send_command remote.lounge own_2");
  await show({ own_buttons: own(11) });
  r = await card.locator(".screen").evaluate((e) => getComputedStyle(e).gridTemplateColumns.split(" ").length);
  check("in two if not, and more than that makes pages", r === 2 && (await card.locator(".own").count()) === 8 && (await card.locator(".pages").textContent()) === "1 / 2", r);
  r = await card.locator(".own").evaluateAll((all) => Math.min(...all.map((e) => e.getBoundingClientRect().height)));
  check("they stay large enough to tap", r >= 42, r);
  await card.locator('[aria-label="Next page"]').click();
  check("the arrows turn the pages", (await names()) === "Own 8,Own 9,Own 10" && (await card.locator('[aria-label="Next page"]').isDisabled()));
  await show({ own_buttons: own(2) });
  check("after deleting some, no page is empty", (await names()) === "Own 0,Own 1");
  for (const id of ["off", "ok", "num_0"]) await key(id).locator(".shape").click();
  check("the keys are where they are drawn", (await sent()).map((s) => s.split(" ").at(-1)).join() === "off,ok,num_0");


  // ---- their icons ----
  const icons = () => card.locator(".own ha-icon").evaluateAll((all) => all.map((e) => `${e.parentElement.dataset.button} ${e.getAttribute("icon")}`).join());
  const pair = own(2);
  pair[1].icon = "mdi:movie";
  await show({ own_buttons: pair });
  check("an own button shows its icon, if it has one", (await icons()) === "own_1 mdi:movie" && (await names()) === "Own 0,Own 1", await icons());
  pair[1].icon = "mdi:power";
  await show({ own_buttons: pair });
  check("and follows it", (await icons()) === "own_1 mdi:power");

  // ---- the light ----
  const settings = async (config) => { await q((c) => window.__card.setConfig({ entity: "remote.lounge", ...c }), config); await wait(50); };
  const light = () => card.locator(".remoteview").evaluate((e) => {
    const of = (sel) => getComputedStyle(e.shadowRoot.querySelector(sel));
    return { glow: of(".glow").display === "none" ? "none" : `${of(".glow").fill} ${of(".glow").opacity}`, look: e.dataset.look, own: of(".own").backgroundImage };
  });
  r = await light();
  check("the glow starts white and medium, with a lit edge", r.glow === "rgb(255, 255, 255) 0.65" && r.look === "edge", JSON.stringify(r));
  const [edge, tall] = [r.own, await height()];
  await settings({ glow_color: "#18b4e0", glow_strength: "strong", own_button_look: "surface" });
  r = await light();
  check("the settings change it at once, and move nothing", r.glow === "rgb(24, 180, 224) 1" && r.look === "surface" && r.own !== edge && (await height()) === tall, JSON.stringify(r));
  await q(() => document.body.style.setProperty("--deep-purple-color", "rgb(1, 2, 3)"));
  await settings({ glow_color: "deep-purple" });
  check("a color of Home Assistant's own can be chosen by name", (await light()).glow === "rgb(1, 2, 3) 0.65", (await light()).glow);
  // The glow of a key, from the image, and of an own button, from its shadow, in pixels.
  const glows = () => card.locator(".remoteview").evaluate((e) => {
    const root = e.shadowRoot, image = root.querySelector(".stage svg");
    const scale = image.getBoundingClientRect().width / image.viewBox.baseVal.width;
    const { strokeWidth, opacity } = getComputedStyle(root.querySelector(".glow"));
    const key = [2 * root.querySelector("feGaussianBlur").stdDeviationX.baseVal * scale, (Number(strokeWidth.match(/[\d.]+/)[0]) / 2) * scale, Number(opacity)];
    const shadow = getComputedStyle(root.querySelector(".own"), "::before").boxShadow;
    const [, , blur, spread] = shadow.match(/-?[\d.]+px/g).map(parseFloat);
    return { key, own: [blur, spread, Number(shadow.match(/\/ ([\d.]+)/)?.[1] ?? shadow.match(/rgba\(.*, ([\d.]+)\)/)?.[1] ?? 1)], shadow };
  });
  const alike = ({ key: a, own: b }) => a.every((v, i) => Math.abs(v - b[i]) < 0.05);
  const seen = [];
  for (const glow_strength of ["none", "soft", "medium", "strong"]) {
    await settings({ glow_strength });
    seen.push(await glows());
  }
  await card.locator("ha-icon-button").nth(0).dispatchEvent("click"); await wait(50);
  seen.push(await glows());
  await card.locator("ha-icon-button").nth(1).dispatchEvent("click"); await wait(50);
  check("a lit edge has the same glow as the keys, in every strength and size", seen.every(alike) && new Set(seen.slice(0, 4).map((s) => s.shadow)).size === 4 && seen[4].own[0] < seen[3].own[0], JSON.stringify(seen.filter((s) => !alike(s))));
  // The brightness of the surface where the text is, and the contrast between them.
  const surface = () => card.locator(".own").first().evaluate((e) => {
    const { backgroundImage, color } = getComputedStyle(e);
    const luminance = (rgb) => rgb.map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
    const back = luminance(backgroundImage.match(/color\(srgb ([\d. ]+)/)[1].trim().split(" ").map(Number));
    return { back, contrast: (back + 0.05) / (luminance(color.match(/\d+/g).map((v) => v / 255)) + 0.05) };
  });
  for (const glow_color of ["#ffffff", "#18b4e0", "#f44336"]) {
    r = [];
    for (const glow_strength of ["none", "soft", "medium", "strong"]) {
      await settings({ glow_color, glow_strength, own_button_look: "surface" });
      r.push(await surface());
    }
    check(`a lit surface is brighter with every strength, and its text can be read (${glow_color})`, r.every((s, i) => s.contrast >= 4.5 && (!i || s.back > r[i - 1].back)), JSON.stringify(r));
  }
  check("a lit surface has no light around it", await card.locator(".own").first().evaluate((e) => getComputedStyle(e).boxShadow === "none" && getComputedStyle(e, "::before").content === "none"));
  await settings({ glow_strength: "none" });
  check("there can be no glow", (await light()).glow === "none");
  await card.locator(".own").first().click();
  check("tapping still lights a button", await card.locator(".own.lit").evaluate((e) => getComputedStyle(e).backgroundColor) === "rgb(0, 154, 199)");
  await sent();
  r = await q(() => [{ glow_strength: "loud" }, { own_button_look: "x" }, { glow_color: [1, 2, 3] }].map((c) => {
    try { window.__card.setConfig({ entity: "remote.lounge", ...c }); return ""; } catch (err) { return err.message; }
  }));
  check("a setting that can't be used is refused", r[0].includes("none, soft, medium, strong") && r[1].includes("edge, surface") && r[2].includes("colour"), r.join("|"));

  // ---- the size ----
  await fresh();
  const less = () => card.locator("ha-icon-button").nth(0).dispatchEvent("click");
  const more = () => card.locator("ha-icon-button").nth(1).dispatchEvent("click");
  const disabled = () => card.locator("ha-icon-button").evaluateAll((all) => all.map((b) => !!b.disabled).join());
  for (let i = 0; i < 12; i++) await less();
  r = await height();
  check("the remote can be made smaller, down to the size that can still be used", Math.abs(r - 650) < 5 && (await disabled()) === "true,false", r);
  await more();
  r = await height();
  check("and larger", r > 660 && r < 720, r);
  await fresh();
  check("the size is remembered", (await height()) === r, await height());
  for (let i = 0; i < 20; i++) await more();
  r = await height();
  check("up to the width of the screen", Math.abs(r - (NARROW / 246) * short) < 2 && (await disabled()) === "false,true", r);
  await page.setViewportSize({ width: 200, height: 800 }); await wait(100);
  check("on a very narrow screen, the width wins", (await disabled()) === "true,true" && await q(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize({ width: 390, height: 800 }); await wait(100);
  check("which does not change what was chosen", (await height()) === r);

  // ---- another model ----
  await q(() => localStorage.clear());
  await fresh({ model: "wide", own_buttons: own(2) });
  r = await card.locator(".below").boundingBox();
  const wide = await card.locator("svg").boundingBox();
  check("without an area for them, the own buttons are below the remote", r.y >= wide.y + wide.height && (await names()) === "Own 0,Own 1");
  await key("b").locator(".shape").click();
  check("its buttons work", (await sent()).join() === "remote send_command remote.lounge b");
  for (let i = 0; i < 300 && !(await disabled()).endsWith("true"); i++) await more();
  r = { height: await height(), page: await q(() => document.documentElement.scrollWidth) };
  check("a wide remote grows to the height of the screen, and scrolls by itself", Math.abs(r.height - 680) < 2 && r.page === 390, JSON.stringify(r));
  await show();
  await wait(100);
  check("the card follows the entity to another model", (await card.locator(".key").count()) === 40);

  // ---- when it can't be used ----
  await sent();
  await show({}, "unavailable");
  await key("ok").locator(".shape").click({ force: true });
  check("an unavailable remote says so, and can't be pressed", (await line()) === "Unavailable" && (await sent()).length === 0 && (await card.locator(".key").count()) === 40);
  await q(() => { window.__card.hass = window.__hass(); });
  check("a missing one too", (await card.locator(".note").textContent()) === "There is no remote.lounge now.");
  await q(() => { window.__make().hass = window.__hass({}); });
  check("so does a remote that is not Qlick's", (await card.locator(".note").textContent()) === "remote.lounge is not a Qlick remote.");
  check("no page errors", errors.length === 0, errors.join(" | "));
  await q(() => { window.__make(); window.__show({ model: "gone" }); }); await wait(100);
  const requests = asked.length;
  await show({ model: "gone", switching: true });
  check("a missing definition says so, and is not asked for again and again", (await card.locator(".note").textContent()).includes("the image of gone did not load (404)") && asked.length === requests, await card.locator(".note").textContent());

  if (process.env.QLICK_SCREENSHOT) {
    await fresh({ own_buttons: own(11), current_activity: "Watch TV" });
    await page.screenshot({ path: process.env.QLICK_SCREENSHOT, fullPage: true });
    await fresh({ current_activity: "Watch TV" });
    await page.screenshot({ path: process.env.QLICK_SCREENSHOT.replace(".png", "_cut.png"), fullPage: true });
  }
  await finish(browser);
})().catch((err) => { console.error(err); process.exit(1); });
