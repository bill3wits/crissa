// Drive the browser Wall page (display/crissa-wall.html) in jsdom for the plug-in boards chooser (build 28, E9): the menu's Krew
// key, with two boards answered by the player, shows one row per board and posts the picked one; with one board it opens it at
// once. Prints what a person would see as JSON. Run by tests/test_plugins_chooser_20261210.py. Exit 3 when jsdom is missing.
const fs = require("fs");
const path = require("path");
let JSDOM, VirtualConsole;
try { ({ JSDOM, VirtualConsole } = require(process.env.JSDOM_PATH || "jsdom")); }
catch (e) { process.stderr.write(String(e)); process.exit(3); }
const ROOT = path.resolve(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "display", "crissa-wall.html"), "utf8");
const BOARDS = [{ id: "krew", name: "Krew", url: "http://127.0.0.1:9129/" }, { id: "sample", name: "Sample Pack", url: "http://127.0.0.1:9300/" }];
let mode = "two";
const posts = [], opened = [];
const dom = new JSDOM(html, {
  runScripts: "dangerously", pretendToBeVisual: true, url: "http://127.0.0.1:8219/",
  virtualConsole: new VirtualConsole(),
  beforeParse(w) {
    w.confirm = () => true;
    w.open = (url) => { opened.push(url);
      const o = { location: { set href(u) { opened.push(u); } }, close() { opened.push("closed"); } }; return o; };
    w.fetch = (url, opt) => {
      let out = { ok: true };
      if (String(url).startsWith("/v1/menu")) {
        if (opt && opt.method === "POST") {
          const b = JSON.parse(opt.body); posts.push(b);
          if (b.action === "krew_open") {
            if (b.board) out = { ok: true, url: BOARDS.find(x => x.id === b.board).url };
            else if (mode === "one") out = { ok: true, url: BOARDS[0].url };
            else out = { ok: true, choose: BOARDS, note: "Pick a plug-in board." };
          }
        } else out = { ok: true, krew: { action: "krew_open", label: "Krew" }, panel: {}, composer: {} };
      }
      return Promise.resolve({ status: 200, json: () => Promise.resolve(out) });
    };
  },
});
const w = dom.window, d = w.document;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const $ = id => d.getElementById(id);
const click = el => el.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
const rows = () => Array.from($("cmenu").querySelectorAll("button, a")).map(b => b.textContent);
const R = {};
(async () => {
  await sleep(300);
  click($("ckey")); await sleep(200);
  click($("m-krew")); await sleep(200);
  R.rows = rows();
  click($("m-board-sample")); await sleep(200);
  R.posted = posts.filter(p => p.action === "krew_open" && p.board);
  R.opened = opened.filter(u => u.startsWith("http"));
  mode = "one"; opened.length = 0;
  click($("ckey")); await sleep(200);
  click($("m-krew")); await sleep(200);
  R.one = { opened: opened.filter(u => u.startsWith("http")), rows_after: Array.from($("cmenu").querySelectorAll("[id^=m-board-]")).map(b => b.id) };
  process.stdout.write(JSON.stringify(R));
  process.exit(0);
})();
