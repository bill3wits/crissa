// Fault (bb), 12-05: every state the Setup walk waits in must show its keys. Loads display/crissa-init.html in a headless
// chrome on each case of scripts/setup-keys-cases.py (the kit's own GET /v1/init snapshot), and prints one JSON line:
// [{name, missing: [[verb, label], ...], shown: [...]}]. A key counts when a VISIBLE button (not inside an inert or hidden
// section) carries its verb (data-verb) or its label. Used by tests/test_setup_keys_every_state_20261205.py.
const fs = require("fs");
const { chromium } = require(process.env.PLAYWRIGHT_CORE);
(async () => {
  const html = fs.readFileSync(process.argv[2], "utf8");
  const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
  const b = await chromium.launch({ executablePath: process.env.CHROME, headless: true, args: ["--no-sandbox"] });
  const out = [];
  for (const c of cases) {
    if (c.error) { out.push({ name: c.name, error: c.error }); continue; }
    const ctx = await b.newContext();
    const pg = await ctx.newPage();
    await pg.route("**/*", (route) => {
      const u = new URL(route.request().url());
      if (u.pathname === "/init") return route.fulfill({ status: 200, contentType: "text/html", body: html });
      if (u.pathname === "/v1/init" && route.request().method() === "GET")
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(c.snap) });
      if (u.pathname.startsWith("/v1/")) return route.fulfill({ status: 200, contentType: "application/json", body: "{\"ok\": true}" });
      return route.fulfill({ status: 404, body: "" });
    });
    const errs = [];
    pg.on("pageerror", (e) => errs.push(String(e).slice(0, 160)));
    await pg.goto("http://setup.test/init");
    await pg.waitForTimeout(1500);
    // only the LIVE section counts (a Skip of another section is not this card's Skip); the stepped plate (#plate) too
    const sec = { room: "room", hours: "hours", face: "face", files: "files", voice_id: "vid" }[c.step] || c.step;
    const shown = await pg.evaluate((sec) => {
      const live = document.getElementById("op-" + sec) ? sec : "vid";     // no face section: the photos are in Voice ID's
      return [...document.querySelectorAll("#op-" + live + " button, #plate button, #op-kk button")].filter((x) => {
      if (x.closest("[inert]") || x.closest("[hidden]")) return false;
      const r = x.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && getComputedStyle(x).visibility !== "hidden";
    }).map((x) => [x.dataset.verb || "", (x.textContent || "").trim()]); }, sec);
    const missing = c.keys.filter(([verb, label]) => !shown.some(([v, t]) => v === verb || t === label));
    out.push({ name: c.name, missing, shown, errors: errs });
    await ctx.close();
  }
  console.log(JSON.stringify(out));
  await b.close();
})().catch((e) => { console.error(String(e)); process.exit(1); });
