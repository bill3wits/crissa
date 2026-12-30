// The Control Panel page's ask for a locked POST (12-27): the view's ask when it carries one, else (a stale view) the ask
// only when the POST is not answered within ASK_LATE_MS. Argument 1: the view's ask ("" or the line). Prints JSON.
const fs = require("fs");
const path = require("path");
let JSDOM, VirtualConsole;
try { ({ JSDOM, VirtualConsole } = require(process.env.JSDOM_PATH || "jsdom")); }
catch (e) { process.stderr.write(String(e)); process.exit(3); }
const ROOT = path.resolve(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "display", "crissa-panel.html"), "utf8");
const viewAsk = process.argv[2] || "";
const askLate = process.argv[3] || "";   // the view's ask_late ("" = the pass came from Secure)
const house = { ok: true, visit_lamp: "sage", security: { mode: "secure", label: "Security: Secure", lock: true, ask: viewAsk, ask_late: askLate, ask_late_ms: askLate ? 700 : 0, camera: "turning",
  modes: [{ mode: "secure", label: "Secure", about: "", on: true, face: false }, { mode: "on", label: "On", about: "", on: false, face: true }] } };
let delay = 0;
const dom = new JSDOM(html, {
  runScripts: "dangerously", pretendToBeVisual: true, url: "http://127.0.0.1:8097/", virtualConsole: new VirtualConsole(),
  beforeParse(w) {
    w.confirm = () => true;
    w.fetch = (url, opt) => {
      let out = { ok: true };
      if (String(url).startsWith("/v1/house")) out = house;
      else if (String(url).startsWith("/v1/brain")) {
        return new Promise(res => setTimeout(() => res({ status: 200, json: () => Promise.resolve({ ok: true, note: "done" }) }), delay));
      }
      return Promise.resolve({ status: 200, json: () => Promise.resolve(out) });
    };
  },
});
const w = dom.window;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const toastText = () => { const t = w.document.getElementById("toast"); return t && t.style.display !== "none" ? t.textContent : ""; };
(async () => {
  await sleep(600);
  const out = { view_ask: viewAsk };
  for (const [name, d] of [["fast", 0], ["slow", 2000]]) {
    delay = d;
    w.document.getElementById("toast").style.display = "none"; w.document.getElementById("toast").textContent = "";
    const p = w.fetch("/v1/brain", { method: "POST", body: JSON.stringify({ choice: "x" }) });
    await sleep(150);  const at150 = toastText();
    await sleep(800);  const at950 = toastText();
    await p;           await sleep(50);
    out[name] = { at150, at950, after_answer: toastText() };
  }
  process.stdout.write(JSON.stringify(out));
  process.exit(0);
})();
