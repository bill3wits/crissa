// Runs display/crissa-agent-text.js in a headless chrome on a small page; prints one JSON line. Used by test_agent_text_pages_20261108.py.
const fs = require("fs");
const { chromium } = require(process.env.PLAYWRIGHT_CORE);
(async () => {
  const js = fs.readFileSync(process.argv[2], "utf8");
  const b = await chromium.launch({ executablePath: process.env.CHROME, headless: true, args: ["--no-sandbox"] });
  const pg = await b.newPage();
  await pg.setContent(`<!doctype html><html><head><title>Crissa Wall</title></head><body>
    <p id="a">Crissa stops listening; her window closes. Say something to her.</p>
    <a id="l" title="Crissa's store: packs for her" href="#">Store</a>
    <div data-avatar-tile="1"><span id="k">Crissa desk v2 · her pictures</span></div>
    <select id="s"><option>Crissa desk v2</option></select><script>${js}<\/script></body></html>`);
  const out = {};
  const read = () => pg.evaluate(() => ({ a: document.getElementById("a").textContent, l: document.getElementById("l").title,
    k: document.getElementById("k").textContent, s: document.getElementById("s").textContent.trim(), t: document.title }));
  out.before = await read();
  await pg.evaluate(() => agentText.set({ name: "Bash", pronoun: { subject: "he", object: "him", possessive: "his" } }));
  out.bash = await read();
  await pg.evaluate(() => { const p = document.createElement("p"); p.id = "n"; p.textContent = "She is back at her desk."; document.body.appendChild(p); });
  await pg.waitForTimeout(150);
  out.added = await pg.evaluate(() => document.getElementById("n").textContent);
  await pg.evaluate(() => { document.getElementById("a").firstChild.nodeValue = "Crissa is ready; she listens."; });
  await pg.waitForTimeout(150);
  out.changed = await pg.evaluate(() => document.getElementById("a").textContent);
  await pg.evaluate(() => agentText.set(null));
  out.back = await read();
  out.backAdded = await pg.evaluate(() => document.getElementById("n").textContent);
  console.log(JSON.stringify(out));
  await b.close();
})().catch(e => { console.error(String(e)); process.exit(1); });
