// What the browser tests share: a page that gets Qlick's files as Home Assistant serves them.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "custom_components", "qlick");
const FOLDERS = { "/qlick_static/": "www", "/qlick_remotes/": "remotes" }; // as in ha/frontend.py
const TYPES = { ".js": "text/javascript", ".json": "application/json" };
const MODEL = JSON.parse(fs.readFileSync(path.join(ROOT, "remotes", "harmony_one.json"), "utf8"));

let failures = 0;
const check = (name, cond, extra = "") => {
  if (!cond) failures++;
  console.log(`${cond ? "PASS" : "FAIL"}  ${name}${cond ? "" : "  " + extra}`);
};

// Open a page with this HTML. Returns it with the errors it reports and the addresses it asks
// for. `definitions` has definition files that are not in the folder.
async function openPage({ html, definitions = {}, ...options }) {
  const browser = await chromium.launch();
  const page = await browser.newPage(options);
  const errors = [];
  const asked = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/") return route.fulfill({ contentType: "text/html", body: html });
    asked.push(url.pathname + url.search);
    const name = path.basename(url.pathname);
    if (definitions[name]) return route.fulfill({ json: definitions[name] });
    const folder = FOLDERS[url.pathname.slice(0, -name.length)];
    const file = folder && path.join(ROOT, folder, name);
    if (!file || !fs.existsSync(file)) return route.fulfill({ status: 404, body: "" });
    return route.fulfill({ contentType: TYPES[path.extname(name)], body: fs.readFileSync(file) });
  });
  await page.goto("http://qlick.test/");
  return { browser, page, errors, asked };
}

const finish = async (browser) => {
  await browser.close();
  console.log(failures ? `\n${failures} FAILED` : "\nALL PASSED");
  process.exit(failures ? 1 : 0);
};

const readFile = (folder, name) => fs.readFileSync(path.join(ROOT, folder, name), "utf8");

module.exports = { MODEL, check, openPage, readFile, finish };
