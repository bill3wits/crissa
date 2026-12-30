"""The work sheet's walkthrough ships at its fastest pace, says when the work is already done, and the manual names the dial.

His words 12-23: "Let's set that finance template tool default to its highest play speed. See if it keeps up with her.
It could be confusing when she is complete [but they] see it working so long ... the tool call finishes well before the
display walkthrough"; "She should know to tell them of the dial should they complain. Just default we ship set to fastest
so they learn". The work is never slowed by the sheet; only the replay's stay on each step changes."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "display" / "crissa-work.html").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "lib"))


def _options():
    sel = re.search(r'<select id="selDwell".*?</select>', PAGE, re.S).group(0)
    return re.findall(r'<option value="(\d+)"( selected)?>([^<]+)</option>', sel)


def test_the_shipped_pace_is_the_fastest_one_the_dial_offers():
    opts = _options()
    timed = [int(v) for v, _, _ in opts if int(v) > 0]
    chosen = [int(v) for v, s, _ in opts if s]
    assert chosen == [min(timed)], (chosen, timed)


def test_the_dial_still_offers_every_pace_and_manual():
    assert [int(v) for v, _, _ in _options()] == [1500, 3000, 5000, 0]


def test_a_persons_own_choice_of_pace_is_still_kept():
    assert 'localStorage.getItem("work_dwell")' in PAGE and 'localStorage.setItem("work_dwell"' in PAGE


def test_the_sheet_says_when_the_work_is_done_and_it_is_only_replaying():
    assert "function workDone(" in PAGE
    assert "The work is done. This is the replay" in PAGE
    assert "Replaying the steps so far" in PAGE
    assert "replayed calmly" not in PAGE


def test_the_fill_tools_manifest_names_the_pace_dial_and_the_manual_prints_it():
    import crissa_manual as m
    man = json.loads((ROOT / "modules" / "tools" / "fill_template" / "tool.json").read_text(encoding="utf-8"))
    tell = man.get("tell") or ""
    assert "Pace" in tell and "Fast" in tell and "never slowed" in tell
    assert not re.search(r"\b(she|her)\b", tell, re.I)
    page = m.tools_page(m.tool_rows(ROOT, {}))
    assert "Good to know: " + tell.rstrip(".") in page


def test_a_manifest_without_tell_prints_no_such_line():
    import crissa_manual as m
    rows = [r for r in m.tool_rows(ROOT, {}) if not r.get("tell")]
    assert rows and "Good to know" not in m.tools_page(rows)


def test_the_dial_offers_live_pace_and_keeps_manual_zero():
    sel = re.search(r'<select id="selDwell".*?</select>', PAGE, re.S).group(0)
    assert '<option value="live">Pace: Live</option>' in sel
    assert '<option value="0">Pace: Manual</option>' in sel
    assert 'value="1500" selected' in sel
    assert ".sheet-frame.live .drawn-pointer{transition:none}" in PAGE


def test_live_pace_jumps_ahead_skips_walk_timers_and_polls_faster():
    import shutil
    import subprocess
    assert "if (isLive()) idx = liveIdx();" in PAGE
    assert "if (isLive()) return;" in PAGE
    assert 'if (step.stage === "template_fill" && !isLive())' in PAGE
    assert "isLive() ? 250 : 1000" in PAGE
    assert '"{{"' not in PAGE and "'{{'" not in PAGE and "><td><code>{{" not in PAGE
    node = shutil.which("node")
    if not node:
        return
    js = r"""
const fs = require("fs");
const html = fs.readFileSync(process.argv[1], "utf8");
const src = html.split("<script>")[1].split("</script>")[0];
const els = {};
const classes = new Set();
const listeners = {};
const el = (id) => ({ id, innerHTML: "", textContent: "", value: "live", style: {}, dataset: {},
  classList: {
    add(c) { classes.add(c); },
    remove(c) { classes.delete(c); },
    toggle(c, v) { if (v) classes.add(c); else classes.delete(c); },
    contains(c) { return classes.has(c); }
  },
  addEventListener(ev, fn) { listeners[id + ":" + ev] = fn; },
  querySelector() { return null; }, querySelectorAll() { return []; }, scrollTo() {}, scrollIntoView() {} });
const document = { getElementById: id => els[id] || (els[id] = el(id)) };
const timers = [];
const rafs = [];
let feed = { ok: true, job: "j1", count: 3, steps: [
  { seq: 1, round: 1, tool: "fill_template", stage: "template_inspect", title: "Inspect", payload: { template: "t.docx", fields: ["deal_name", "noi"] } },
  { seq: 2, round: 1, tool: "fill_template", stage: "template_fill", title: "Fill", payload: { output: "out.docx", filled: 2, found: 2, fields: [{ name: "deal_name", value: "Oak" }, { name: "noi", value: "500" }] } },
  { seq: 3, round: 1, tool: "calculate", stage: "calc", title: "Calc", payload: { action: "expr", inputs: {}, formula: "1+1", headline: "2", result: "2" } }
]};
const run = new Function("document", "window", "fetch", "setInterval", "setTimeout", "clearTimeout", "requestAnimationFrame", "localStorage", "sessionStorage",
  src + "\n;return { async check() {" +
  " await poll(); rafs_run();" +
  " const inFlight = { idx, stage: visible()[idx].stage, visLen: visible().length, liveClass: $('sheetFrame').classList.contains('live'), sub: $('brandSub').textContent };" +
  " renderStep(steps[0]); const insp = $('stageContent').innerHTML;" +
  " renderStep(steps[1]); const fill = $('stageContent').innerHTML; rafs_run();" +
  " const walkLen = walkTimers.length;" +
  " feed = { ok: true, job: 'j1', count: 4, steps: [{ seq: 4, round: 1, tool: 'display', stage: 'display', title: 'Done', payload: { text: 'all set' } }] };" +
  " await poll(); rafs_run();" +
  " const finished = { idx, stage: visible()[idx].stage, visLen: visible().length, sub: $('brandSub').textContent };" +
  " $('selDwell').value = '1500'; listeners['selDwell:change']();" +
  " const afterSwitchOut = { liveClass: $('sheetFrame').classList.contains('live'), sub: $('brandSub').textContent };" +
  " return { inFlight, finished, afterSwitchOut, timers, walkLen, insp, fill };" +
  "} };");
function rafs_run() { while (rafs.length) rafs.shift()(); }
const api = run(document, { addEventListener() {} }, async () => ({ json: async () => feed }), () => { throw new Error("setInterval used"); },
  (fn, ms) => { timers.push(ms); return timers.length; }, () => {}, (fn) => { rafs.push(fn); },
  { getItem: () => "live", setItem() {} }, { getItem: () => null, setItem() {} });
api.check().then(r => { console.log(JSON.stringify(r)); });
"""
    r = subprocess.run([node, "-e", js, str(ROOT / "display" / "crissa-work.html")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-600:]
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got["inFlight"]["idx"] == 2 and got["inFlight"]["stage"] == "calc" and got["inFlight"]["visLen"] == 4
    assert got["inFlight"]["liveClass"] is True and got["inFlight"]["sub"].startswith("Live: step ")
    assert got["finished"]["idx"] == got["finished"]["visLen"] - 1 == 4 and got["finished"]["stage"] == "finished"
    assert got["afterSwitchOut"]["liveClass"] is False
    assert got["afterSwitchOut"]["sub"].startswith("The work is done. This is the replay:")
    assert got["walkLen"] == 0
    assert 250 in got["timers"] and 1000 in got["timers"]
    assert "{{" not in got["insp"] and "deal_name" in got["insp"]
    assert "{{" not in got["fill"] and "deal_name" in got["fill"]
