"""Build 31 (2026-12-24): a local brain's MEASURED need in the one card memory table, a start rule "need" that gives a brain
that need in place of a share of what is free, and the Crew brain's need read from the same table.

The fault: a brain's start took 0.85 of whatever was free on the card (Qwen4 held 77 GB where it needs about 38), so a second
brain never fitted and a Render engine could never draw beside the agent; the table said "not measured" for every brain; the
pack button read the Crew brain's need from the size of its files (22 GB where the card run measured 41).

Written BEFORE the table, the reader and the lane scripts were changed, and seen red against them. `echo` stands in for
docker in every lane run; the card and the drawn head are given by the lanes' test hooks; no port, no card, no network, no
container."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_card_memory as cm  # noqa: E402
import crissa_pack_brain as pb  # noqa: E402

CFG = ROOT / "config"
TABLE = json.loads((CFG / "crissa-card-memory.json").read_text(encoding="utf-8"))
ROWS = {r["id"]: r for r in TABLE["rows"]}
BRAINS = {"brain-qwen4": (39027, 38.1, 40.1, 0.33), "brain-inkling-mini": (41252, 40.3, 42.3, 0.35),
          "brain-qwen38-27b": (42329, 41.3, 43.3, 0.44)}
REF_FREE = 97887 - 62                      # the card before each measured start (MiB): total less used
HEAD_LOADED = "97887,12218"                # the reference card with the drawn head loaded (MiB total, used)
EMPTY = "97887,62"


# ---- (1) the measured figures are in the table, each with where it was measured ------------------------------------

def test_each_measured_brain_row_holds_its_hold_its_need_and_its_source():
    margin = TABLE["brain_start"]["margin_gb"]
    assert margin == 2.0
    for rid, (mib, held, need, share) in BRAINS.items():
        r = ROWS[rid]
        s = r["start"]
        assert s["held_mib"] == mib and r["held_gb"] == held == round(mib / 1024.0, 1), rid
        assert r["free_gb_needed"] == need == round(held + margin, 1), rid
        assert s["share"] == share and s["card_free_mib"] == REF_FREE, rid
        assert r["status"] == "measured" and "2026-12-23" in r["measured"] and "not measured" in r["measured"], rid   # beside the drawn head: not measured
        for key in ("free_gb_needed", "held_gb"):
            assert "RESULT-20261223-brain-hold-bench.md" in r["source"][key], (rid, key)
        assert "card_need_text" not in r, rid
    assert ROWS["brain-inkling-mini"]["start"]["pool_cap_tokens"] == 262144
    assert {ROWS[r]["preset"] for r in BRAINS} == {"qwen4", "qwen38-27b", "inkling"}


def test_rows_never_measured_stay_not_measured():
    for rid in ("brain-smallest-document-job", "office-mode-document-brain", "face-drawn-other-card", "render-video"):
        r = ROWS[rid]
        assert r["free_gb_needed"] is None and r["held_gb"] is None and r["measured"].startswith("not measured"), rid
        assert cm.brain_need(rid) is None and cm.last_error()


def test_the_render_rows_carry_the_card_runs_and_the_gate_is_unchanged():
    eng = {e["id"]: e for e in json.loads((CFG / "crissa-render-engines.json").read_text())["engines"]}
    for rid, eid, measured, where in (("render-sdxl", "sdxl", 7.5, "2026-12-10"), ("render-qwen-image", "qwen-image-2512", 29.2, "2026-12-05"),
                                      ("render-wan22-still", "wan22-t2i", 21.3, "2026-12-10")):
        r = ROWS[rid]
        assert r["measured_gb"] == measured and where in r["measured"] and r["source"]["measured_gb"], rid
        assert not r["measured"].startswith("not measured"), rid
        assert r["held_gb"] == eng[eid]["vram_gib"] and r["free_gb_needed"] == eng[eid]["vram_gib"] + TABLE["render_headroom_gb"], rid
    assert "28.5" in ROWS["render-qwen-image"]["measured"]


def test_can_run_answers_for_a_measured_brain():
    v = {x["id"]: x["verdict"] for x in cm.can_run(48)}
    assert v["brain-qwen4"] == "fits" and v["brain-qwen38-27b"] == "fits" and v["brain-smallest-document-job"] == "not measured"
    v = {x["id"]: x["verdict"] for x in cm.can_run(40)}
    assert v["brain-qwen4"] == "does not fit" and v["brain-inkling-mini"] == "does not fit"


# ---- (2) the start rule's arithmetic and its fallbacks ---------------------------------------------------------------

def test_the_rule_ships_as_todays_and_only_the_word_need_changes_it(tmp_path):
    off = {"CRISSA_TUNING_LOCAL": "0"}
    assert cm.start_rule(dict(off)) == "free"                                  # the shipped value, from the kit's defaults file
    shipped = json.loads((CFG / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert shipped["env"]["CRISSA_BRAIN_START_RULE"] == "free" and shipped["why"]["CRISSA_BRAIN_START_RULE"]
    assert cm.start_rule(dict(off, CRISSA_BRAIN_START_RULE="need")) == "need"
    assert cm.start_rule(dict(off, CRISSA_BRAIN_START_RULE=" Need ")) == "need"
    for junk in ("1", "on", "yes", "0.33", "needs"):
        assert cm.start_rule(dict(off, CRISSA_BRAIN_START_RULE=junk)) == "free", junk
    mine = tmp_path / "tuning.local.json"                                     # a person's own tuning file, read when the environment is silent
    mine.write_text('{"env": {"CRISSA_BRAIN_START_RULE": "need"}}')
    assert cm.start_rule({"CRISSA_TUNING_PATH": str(mine)}) == "need"
    assert cm.start_rule({"CRISSA_TUNING_PATH": str(mine), "CRISSA_BRAIN_START_RULE": "free"}) == "free"   # the environment wins


def test_on_the_card_it_was_measured_on_the_need_share_is_the_measured_share():
    for rid, (_mib, _held, _need, share) in BRAINS.items():
        got = cm.start_share(rid, REF_FREE)
        assert got["ok"] and got["share"] == share, (rid, got)


def test_beside_a_loaded_drawn_head_the_share_grows_so_the_brain_gets_the_same_memory():
    first = TABLE["brain_start"]["engine_own_hold_gb"] * 1024.0
    free = 97887 - 12218
    for rid, (_mib, _held, _need, share) in BRAINS.items():
        got = cm.start_share(rid, free)
        assert got["ok"], got
        given_then, given_now = share * (REF_FREE - first), got["share"] * (free - first)
        assert 0 <= given_now - given_then < 0.001 * free + 1, (rid, given_then, given_now)      # never less than measured; at most one step of rounding over
        assert got["share"] < 0.85 and got["share"] > share
    assert cm.start_share("brain-qwen4", free)["share"] == 0.378
    assert cm.start_share("brain-inkling-mini", free)["pool_cap_tokens"] == 262144 and cm.start_share("brain-qwen4", free)["pool_cap_tokens"] == 0


def test_the_fallbacks_each_say_why():
    gb = 1024.0
    no = cm.start_share("brain-smallest-document-job", REF_FREE)
    assert not no["ok"] and no["share"] is None and "not been measured" in no["why"]
    assert not cm.start_share("brain-nobody", REF_FREE)["ok"]
    assert not cm.start_share("face-drawn-full", REF_FREE)["ok"]                # a row that is not a brain
    tight = cm.start_share("brain-qwen4", 40.0 * gb)                            # 40.0 free, the need is 40.1
    assert not tight["ok"] and "40.1" in tight["why"] and "not room" in tight["why"]
    assert cm.start_share("brain-qwen4", 40.2 * gb)["ok"]
    head = cm.start_share("brain-qwen4", 50.0 * gb, kept_gb=12.0)               # the drawn head is not loaded yet: its room is kept
    assert not head["ok"] and "drawn head" in head["why"]
    assert cm.start_share("brain-qwen4", 52.2 * gb, kept_gb=12.0)["ok"]
    for bad in (None, "junk", 0, -5):
        got = cm.start_share("brain-qwen4", bad)
        assert not got["ok"] and "could not be read" in got["why"], bad
    # the 27B's measured pool is nearly all of its need: in a tight room the share would pass today's top, so today's rule stays
    top = cm.start_share("brain-qwen38-27b", 45.0 * gb)
    assert not top["ok"] and "0.85" in top["why"]
    assert cm.start_share("brain-qwen38-27b", 51.0 * gb)["ok"]


def test_a_damaged_or_missing_table_never_raises(tmp_path):
    bad = tmp_path / "t.json"
    bad.write_text("{not json")
    assert cm.brain_need("brain-qwen4", bad) is None and cm.last_error()
    assert cm.start_share("brain-qwen4", REF_FREE, path=bad)["ok"] is False
    assert cm.start_share("brain-qwen4", REF_FREE, path=tmp_path / "missing.json")["ok"] is False
    t = json.loads(json.dumps(TABLE))
    for r in t["rows"]:
        if r["id"] == "brain-qwen4":
            del r["start"]                                                      # measured, but no start recipe: the button may still read it
    bad.write_text(json.dumps(t))
    assert cm.brain_need("brain-qwen4", bad)["held_gb"] == 38.1
    got = cm.start_share("brain-qwen4", REF_FREE, path=bad)
    assert not got["ok"] and "start" in got["why"]


def _cli(*args, **env):
    base = {"PATH": "/usr/bin:/bin", "CRISSA_TUNING_LOCAL": "0"}
    base.update(env)
    return subprocess.run([sys.executable, str(ROOT / "lib" / "crissa_card_memory.py"), *args], capture_output=True, text=True,
                          timeout=20, env=base)


def test_the_command_the_lanes_call():
    quiet = _cli("brain-share", "--row", "brain-qwen4", "--card", HEAD_LOADED, "--head-up", "1")
    assert quiet.returncode == 4 and quiet.stdout == "" and quiet.stderr == ""          # the shipped rule: nothing said, nothing read
    need = _cli("brain-share", "--row", "brain-qwen4", "--card", HEAD_LOADED, "--head-up", "1", CRISSA_BRAIN_START_RULE="need")
    assert need.returncode == 0 and need.stdout.split() == ["0.378", "0"] and "40.1" in need.stderr
    ink = _cli("brain-share", "--row", "brain-inkling-mini", "--card", EMPTY, "--head-up", "1", CRISSA_BRAIN_START_RULE="need")
    assert ink.returncode == 0 and ink.stdout.split() == ["0.350", "262144"]
    none = _cli("brain-share", "--row", "brain-smallest-document-job", "--card", EMPTY, "--head-up", "1", CRISSA_BRAIN_START_RULE="need")
    assert none.returncode == 3 and none.stdout == "" and "not been measured" in none.stderr
    unread = _cli("brain-share", "--row", "brain-qwen4", "--card", "unreadable", "--head-up", "1", CRISSA_BRAIN_START_RULE="need")
    assert unread.returncode == 3 and "could not be read" in unread.stderr


def test_the_command_keeps_room_for_a_drawn_head_that_is_not_loaded_yet(tmp_path):
    cfg = tmp_path / "service.json"
    cfg.write_text('{"vram_cap_gb": 11.0, "tiny_vram_cap_gb": 14.0, "headroom_gb": 1.0}\n')
    # a 48 GB card: 47.4 free, the head (15) is not loaded: 47.4 - 15 = 32.4 < 40.1
    r = _cli("brain-share", "--row", "brain-qwen4", "--card", "49140,600", "--head-up", "0", "--head-config", str(cfg),
             CRISSA_BRAIN_START_RULE="need")
    assert r.returncode == 3 and "drawn head" in r.stderr
    # the same card with the head loaded (its memory is in `used`): 33 free < 40.1
    r = _cli("brain-share", "--row", "brain-qwen4", "--card", "49140,15400", "--head-up", "1", "--head-config", str(cfg),
             CRISSA_BRAIN_START_RULE="need")
    assert r.returncode == 3 and "not room" in r.stderr
    # the reference card, the head not loaded: 95.5 - 15 = 80.5 >= 40.1
    r = _cli("brain-share", "--row", "brain-qwen4", "--card", EMPTY, "--head-up", "0", "--head-config", str(cfg),
             CRISSA_BRAIN_START_RULE="need")
    assert r.returncode == 0 and r.stdout.split()[0] == "0.330"
    # no drawn head on this computer: nothing is kept
    r = _cli("brain-share", "--row", "brain-qwen4", "--card", "49140,600", "--head-up", "0", "--head-config", str(tmp_path / "none.json"),
             CRISSA_BRAIN_START_RULE="need")
    assert r.returncode == 0


# ---- the three lane scripts read the need from the table --------------------------------------------------------------

def _frac(r):
    assert r.returncode == 0, r.stderr
    return r.stdout.split("--mem-fraction-static ")[1].split()[0]


def _qwen4(tmp_path, **env):
    w = tmp_path / "Qwen4-35B-A3B-NVFP4"
    w.mkdir(exist_ok=True)
    (w / "config.json").write_text("{}\n")
    base = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "QWEN4_WEIGHTS": str(w), "QWEN4_CACHE": str(tmp_path / "cache"),
            "QWEN4_PROBE": "0", "QWEN4_DOCKER": "echo", "QWEN4_CARD_MIB": HEAD_LOADED, "QWEN4_HEAD_UP": "1",
            "CRISSA_TUNING_LOCAL": "0"}
    base.update(env)
    return subprocess.run(["bash", str(ROOT / "scripts" / "qwen4-lane.sh")], capture_output=True, text=True, timeout=30, env=base)


def _inkling(tmp_path, **env):
    w = tmp_path / "iw"
    w.mkdir(exist_ok=True)
    (w / "config.json").write_text("{}\n")
    base = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "INKLING_WEIGHTS": str(w), "INKLING_PORT": "8000", "INKLING_NAME": "ops",
            "INKLING_CONTEXT": "131072", "INKLING_DOCKER": "echo", "INKLING_CARD_MIB": HEAD_LOADED, "INKLING_HEAD_UP": "1",
            "CRISSA_TUNING_LOCAL": "0"}
    base.update(env)
    return subprocess.run(["bash", str(ROOT / "scripts" / "inkling-lane.sh")], capture_output=True, text=True, timeout=30, env=base)


def _sglang(tmp_path, **env):
    w = tmp_path / "w"
    w.mkdir(exist_ok=True)
    (w / "config.json").write_text("{}\n")
    base = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "SGLANG_LANE": "ops", "SGLANG_IDENTITY": "/x/Qwen3.8-27B-NVFP4-nvidia",
            "SGLANG_WEIGHTS": str(w), "SGLANG_PORT": "8000", "SGLANG_NAME": "ops", "SGLANG_CONTEXT": "131072", "SGLANG_SEQS": "8",
            "SGLANG_MEM_FRACTION": "0.44", "SGLANG_DOCKER": "echo", "SGLANG_CACHE_DIR": str(tmp_path / "cache"),
            "SGLANG_CARD_MIB": HEAD_LOADED, "SGLANG_HEAD_UP": "1", "CRISSA_TUNING_LOCAL": "0"}
    base.update(env)
    return subprocess.run(["bash", str(ROOT / "scripts" / "sglang-lane.sh")], capture_output=True, text=True, timeout=30, env=base)


def test_shipped_every_lane_starts_as_it_did(tmp_path):
    assert _frac(_qwen4(tmp_path)) == "0.85"
    assert _frac(_inkling(tmp_path)) == "0.65"
    assert _frac(_sglang(tmp_path)) == "0.44"
    for run in (_qwen4, _inkling, _sglang):
        assert "start rule" not in run(tmp_path).stderr


def test_with_the_rule_need_each_lane_gives_the_brain_its_measured_memory(tmp_path):
    on = {"CRISSA_BRAIN_START_RULE": "need"}
    free = 97887 - 12218
    first = TABLE["brain_start"]["engine_own_hold_gb"] * 1024.0
    for run, rid in ((_qwen4, "brain-qwen4"), (_inkling, "brain-inkling-mini"), (_sglang, "brain-qwen38-27b")):
        r = run(tmp_path, **on)
        got = float(_frac(r))
        then = BRAINS[rid][3] * (REF_FREE - first)
        assert 0 <= got * (free - first) - then < 0.001 * free + 1, (rid, got)
        assert "start rule need" in r.stderr and str(BRAINS[rid][2]) in r.stderr, r.stderr
    assert _frac(_qwen4(tmp_path, **on)) == "0.378"
    # on the card each was measured on, the measured share itself
    assert float(_frac(_qwen4(tmp_path, QWEN4_CARD_MIB=EMPTY, **on))) == 0.33
    assert float(_frac(_inkling(tmp_path, INKLING_CARD_MIB=EMPTY, **on))) == 0.35
    assert float(_frac(_sglang(tmp_path, SGLANG_CARD_MIB=EMPTY, **on))) == 0.44


def test_with_no_room_for_the_need_a_lane_falls_back_to_todays_rule_and_says_so(tmp_path):
    on = {"CRISSA_BRAIN_START_RULE": "need"}
    small = "49140,15400"                                                       # a 48 GB card with the drawn head loaded: 33 GB free
    r = _qwen4(tmp_path, QWEN4_CARD_MIB=small, **on)
    assert _frac(r) == "0.85" and "not room" in r.stderr and "today's rule" in r.stderr
    r = _inkling(tmp_path, INKLING_CARD_MIB=small, **on)
    assert _frac(r) == "0.65" and "today's rule" in r.stderr
    r = _sglang(tmp_path, SGLANG_CARD_MIB=small, SGLANG_MEM_FRACTION="0.72", **on)
    assert _frac(r) == "0.72" and "today's rule" in r.stderr
    r = _qwen4(tmp_path, QWEN4_CARD_MIB="unreadable", **on)                     # the card cannot be read: today's rule (its own fixed share)
    assert _frac(r) == "0.85" and "could not be read" in r.stderr


def test_a_persons_own_figure_still_wins_on_the_qwen4_lane(tmp_path):
    r = _qwen4(tmp_path, QWEN4_MEM_FRACTION="0.80", CRISSA_BRAIN_START_RULE="need")
    assert _frac(r) == "0.80" and "start rule" not in r.stderr


def test_the_inkling_lane_takes_the_measured_pool_cap_only_when_none_is_named(tmp_path):
    on = {"CRISSA_BRAIN_START_RULE": "need"}
    r = _inkling(tmp_path, **on)
    assert r.returncode == 0 and "--max-total-tokens 262144" in r.stdout
    r = _inkling(tmp_path, INKLING_MAX_TOTAL_TOKENS="500000", **on)
    assert "--max-total-tokens 500000" in r.stdout
    assert "--max-total-tokens" not in _inkling(tmp_path).stdout                # shipped: no cap unless the caller names one


def test_no_lane_types_a_measured_need_into_the_script():
    for name in ("qwen4-lane.sh", "inkling-lane.sh", "sglang-lane.sh"):
        text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "crissa_card_memory.py" in text and "brain-share" in text, name
        for figure in ("40.1", "42.3", "43.3", "38.1", "40.3", "41.3", "39027", "41252", "42329"):   # a need or a hold, in GB or MiB
            assert figure not in text, (name, figure)


# ---- (3) the pack button reads the Crew brain's need from the table ---------------------------------------------------

class _Box:
    """The panel's model box as the reader meets it: the kit's presets, a drop-in folder, a weight reader."""
    KREW_MODEL_ENV = "CREW_MODEL"
    DROPIN_NAME = "50-model.conf"

    def __init__(self, folder, weights=None):
        self.folder, self.weights = folder, weights or {}

    def kit_presets(self):
        return [{"id": "qwen38-27b", "label": "27B", "folder": "Qwen3.8-27B-NVFP4-nvidia", "repo": ""},
                {"id": "qwen4", "label": "Qwen4", "folder": "Qwen4-35B-A3B-NVFP4", "repo": ""},
                {"id": "inkling", "label": "Inkling", "folder": "inkling-2-mini-20261129", "repo": ""}]

    def unit_dropin_dir(self, unit_dir=None):
        return Path(self.folder)

    def weight_bytes(self, p):
        return self.weights.get(Path(p).name)


def _need(monkeypatch, tmp_path, chosen=None, weights=None, **env):
    box = _Box(tmp_path, weights)
    if chosen:
        (tmp_path / box.DROPIN_NAME).write_text("[Service]\nEnvironment=%s=%s\n" % (box.KREW_MODEL_ENV, chosen))
    monkeypatch.setattr(pb, "panel_module", lambda name: box)
    monkeypatch.delenv("CRISSA_KREW_NEED_FROM_TABLE", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return pb.need_and_source(tmp_path)


def _gb(gib):
    return round(gib * 1024 ** 3 / 1e9, 1)


def test_the_crew_brains_need_is_the_measured_hold_not_the_size_of_its_files(monkeypatch, tmp_path):
    got = _need(monkeypatch, tmp_path)                                          # no choice made: the kit's leading preset, the 27B
    assert got == {"gb": _gb(41.3), "source": "measured"} and got["gb"] == 44.3
    assert pb.model_need_gb(tmp_path) == 44.3
    got = _need(monkeypatch, tmp_path, chosen="/models/Qwen4-35B-A3B-NVFP4", weights={"Qwen4-35B-A3B-NVFP4": 46_900_000_000})
    assert got == {"gb": _gb(38.1), "source": "measured"}
    got = _need(monkeypatch, tmp_path, chosen="/models/inkling-2-mini-20261129")
    assert got == {"gb": _gb(40.3), "source": "measured"}


def test_a_model_with_no_measured_row_keeps_todays_rule_and_the_sentence_says_so(monkeypatch, tmp_path):
    got = _need(monkeypatch, tmp_path, chosen="/models/Some-Other-30B", weights={"Some-Other-30B": 30_000_000_000})
    assert got == {"gb": 30.0, "source": "files"}
    world = {"card": True, "free_gb": 60.0, "need_gb": got["gb"], "need_source": got["source"], "kept_gb": 0.0, "margin_gb": pb.SAFETY_GB,
             "own_answers": False, "serving_answers": True}
    d = pb.decide(world)
    assert d["take"] == "own" and "size of its files" in d["why"] and "not been measured" in d["why"]
    d = pb.decide(dict(world, need_gb=44.3, need_source="measured"))
    assert d["take"] == "own" and "size of its files" not in d["why"] and "44.3 GB" in d["why"]
    assert _need(monkeypatch, tmp_path, chosen="/models/Unknown-Folder") == {"gb": None, "source": None}


def test_the_kill_switch_reads_the_size_of_the_files_as_before(monkeypatch, tmp_path):
    assert _need(monkeypatch, tmp_path, CRISSA_KREW_NEED_FROM_TABLE="0") == {"gb": 22.0, "source": "tested list"}
    got = _need(monkeypatch, tmp_path, chosen="/models/Qwen4-35B-A3B-NVFP4", weights={"Qwen4-35B-A3B-NVFP4": 46_900_000_000},
                CRISSA_KREW_NEED_FROM_TABLE="0")
    assert got == {"gb": 46.9, "source": "files"}
    shipped = json.loads((CFG / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert shipped["env"]["CRISSA_KREW_NEED_FROM_TABLE"] == "1" and shipped["why"]["CRISSA_KREW_NEED_FROM_TABLE"]


def test_a_second_brain_is_no_longer_started_into_too_little_room(monkeypatch, tmp_path):
    # 40 GB free: by the size of its files (22 + 2) the Crew brain "fitted" and was started; by its measured hold (44.3 + 2) it does not
    got = _need(monkeypatch, tmp_path)
    world = pb.read_world("krew", home=tmp_path, card=lambda: {"read": True, "free": 40 * 10**9}, nvidia=lambda: True,
                          probe=lambda u, timeout=0.6: u.endswith(":2/v1"), drawn_head=lambda: 0.0,
                          urls=("http://127.0.0.1:1/v1", "http://127.0.0.1:2/v1"), unit_dir=tmp_path)
    assert world["need_gb"] == got["gb"] == 44.3 and world["need_source"] == "measured"
    d = pb.decide(world)
    assert d["take"] == "shared" and d["start"] is False and "44.3 GB" in d["why"]
    assert pb.decide(dict(world, need_gb=22.0))["take"] == "own"                # what the old figure decided
    assert pb.decide(dict(world, free_gb=46.4))["take"] == "own" and pb.decide(dict(world, free_gb=46.2))["take"] == "shared"


def test_an_injected_need_is_still_just_a_figure(tmp_path):
    got = pb.read_world("krew", home=tmp_path, card=lambda: {"read": True, "free": 50 * 10**9}, nvidia=lambda: True,
                        probe=lambda u, timeout=0.6: False, drawn_head=lambda: 12.0, model_need=lambda: 22.0,
                        urls=("http://127.0.0.1:1/v1", "http://127.0.0.1:2/v1"))
    assert got["need_gb"] == 22.0 and got.get("need_source") is None


@pytest.mark.parametrize("name", ["qwen4-lane.sh", "inkling-lane.sh", "sglang-lane.sh"])
def test_the_lanes_parse(name):
    r = subprocess.run(["bash", "-n", str(ROOT / "scripts" / name)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
