"""THE CARD IS DRAWING A PICTURE: HER LINES ARE TILES, WHOLE (95's ruling 12-05, after his live kit 12:56: a Qwen image job
on the card while she spoke a 20 s line; the drawn head fell behind (1.78-1.80 s a 1.12 s chunk), held 2.8 s, and the player
LET THE LINE GO, so the rest of that line was tiles: a MIXED line, which "NEVER A FLASH" in lib/flashhead_live.py forbids).

CRISSA_RENDER_FACE_HOLD=1 (default off):
  1. a picture job never STARTS while a line is on the air or in hand: it waits for the line's end, at most
     CRISSA_RENDER_FACE_HOLD_WAIT_S (20), then starts anyway with rule 2 in force;
  2. from the job's start until its engine has exited every NEW line is tiles from its first frame (the slot opens it
     'left', the existing whole-line-to-tiles state; the service is never sent its sound); the line in hand when the hold
     is set keeps its road (latched at the line's open); the hold is cleared on every way out and a stale one expires.
The replay below is the 12:56 run's own service events (tests/fixtures/flashhead-render-overlap-20261205.jsonl). No card."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

import flashhead_live as FL
import crissa_render_comfy
import crissa_render_page as RP

FIX = Path(__file__).resolve().parent / "fixtures" / "flashhead-render-overlap-20261205.jsonl"
JOB_ASKED_AT = 1796493356.0          # 95's measurement: the Render page job was asked at this second (his kit, 12:55:56)
LINE_S = 20.0                        # the line she spoke (95: a 20 s line)
FPS = 25.0
FRAME = np.full((180, 320, 3), 200, np.uint8)
MOUTH = (80, 60, 20, 10)


def _events():
    return [json.loads(x) for x in FIX.read_text(encoding="utf-8").splitlines() if x.strip()]


def _timeline():
    """(t0 = her first sound, {k: time the picture k was in the service's hand}) from the saved events. The chunks the run
    logged are used as they were; past the last one the line's own median draw time carries on (the run was let go there)."""
    ev = _events()
    t0 = next(e["first_sound_heard_at"] for e in ev if e["event"] == "scheduled")
    avail = {}
    last_t, last_k = None, -1
    for e in ev:
        if e["event"] == "chunk_done":
            for k in range(e["k_first"], e["k_last"] + 1):
                avail[k] = e["t"]
            last_t, last_k = e["t"], e["k_last"]
    med = next(e["draw_s_median"] for e in ev if e["event"] == "line_done")
    per = next(e["chunk_video_s"] for e in ev if e["event"] == "line_done")
    n = int(round(per * FPS))
    t = last_t
    k = last_k + 1
    while k < int(LINE_S * FPS) + n:
        t += med
        for kk in range(k, k + n):
            avail[kk] = t
        k += n
    return t0, avail


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class ReplaySvc:
    """The drawing service as the 12:56 run had it: picture k is there once the clock passes its chunk's done time."""

    def __init__(self, clock, avail):
        self.clock, self.avail = clock, avail
        self.feeds = 0
        self.asks = 0
        self.posts = []

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        self.asks += 1
        line = path.split("line=")[1].split("&")[0]
        after = int(path.split("after=")[1])
        pics = []
        for k, at in sorted(self.avail.items()):
            if k > after and at <= self.clock():
                ok, buf = cv2.imencode(".jpg", np.full((32, 32, 3), 90, np.uint8))
                pics.append({"k": k, "jpg": base64.b64encode(buf.tobytes()).decode("ascii")})
        return {"line": line, "fps": FPS, "pictures": pics}

    def post(self, path, body):
        self.posts.append(path)
        if path == "/line/feed":
            self.feeds += 1
        return {"ok": True}


def _replay(tmp_path, held_fn=None):
    t0, avail = _timeline()
    clock = Clock(t0 - 0.2)
    svc = ReplaySvc(clock, avail)
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=clock)
    if held_fn is not None:
        live.card_held_fn = held_fn
    live.feed([[t0, base64.b64encode(np.zeros(int(LINE_S * 24000), "<i2").tobytes()).decode("ascii")]], 24000)
    roads = []
    for i in range(int(LINE_S * FPS)):
        now = t0 + i / FPS + 0.01
        clock.t = now
        live.pump()
        _, why = live.paint(FRAME, MOUTH, now)
        roads.append("drawn" if why == "" else "tiles")
    return live, svc, roads


def _mixed(roads):
    """A line that was drawn and then tiles (or tiles then drawn), measured on its frames after the first drawn or tile
    frame that counts: the slot's misses before its first picture are today's paint too, so they count as tiles."""
    if "drawn" not in roads:
        return False
    first = roads.index("drawn")
    return "tiles" in roads[first:]


def test_replay_the_1256_run_today_is_a_mixed_line(tmp_path):
    """The fault as it was: the switch off, the same events give a line drawn, then let go to the tiles."""
    live, svc, roads = _replay(tmp_path)
    assert _mixed(roads)
    assert live.let_go == 1 and live.state()["line_state"] == "let_go"


def test_replay_with_the_hold_the_line_is_tiles_from_its_first_frame(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_FACE_HOLD", "1")
    t0, _ = _timeline()
    assert JOB_ASKED_AT < t0                         # the job was drawing before her line opened
    h = tmp_path / "home"
    RP.set_face_hold(h, "qwen-image-2512", now=JOB_ASKED_AT)
    live, svc, roads = _replay(tmp_path, held_fn=lambda: RP.face_hold_reason(h, now=t0))
    assert roads == ["tiles"] * len(roads)
    assert not _mixed(roads)
    assert live.lines_left == 1 and live.let_go == 0 and live.lines_drawn == 0
    assert live.state()["line_state"] == "left"
    assert svc.feeds == 0 and svc.asks == 0          # the card is never asked to draw a line nobody paints


# ---- the latch: a hold set inside a line does not change that line ---------------------------------------------------------
def test_a_hold_set_mid_line_keeps_the_line_in_hand_and_holds_the_next(tmp_path):
    held = {"on": ""}
    t0, avail = _timeline()
    fast = {k: t0 - 1.0 for k in range(0, 600)}      # every picture in hand: a drawn line, all the way
    clock = Clock(t0)
    svc = ReplaySvc(clock, fast)
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=clock)
    live.card_held_fn = lambda: held["on"]
    blob = base64.b64encode(np.zeros(int(4.0 * 24000), "<i2").tobytes()).decode("ascii")
    live.feed([[t0, blob]], 24000)
    roads = []
    for i in range(100):
        now = t0 + i / FPS + 0.01
        clock.t = now
        if i == 30:
            held["on"] = "a picture is drawing"        # the job starts mid-line
        live.pump()
        roads.append("drawn" if live.paint(FRAME, MOUTH, now)[1] == "" else "tiles")
    assert roads == ["drawn"] * 100                  # latched at its open: drawn to its end
    t1 = t0 + 10.0                                    # the next line, while the job draws
    clock.t = t1
    live.feed([[t1, blob]], 24000)
    live.pump()
    assert live.state()["line_state"] == "left"
    assert live.paint(FRAME, MOUTH, t1 + 0.05)[1] == "this line is left to the tiles"
    held["on"] = ""                                   # the engine exited: the next line is the drawn head's again
    t2 = t1 + 10.0
    clock.t = t2
    live.feed([[t2, blob]], 24000)
    live.pump()
    assert live.state()["line_state"] == "waiting"
    assert live.paint(FRAME, MOUTH, t2 + 0.05)[1] == ""


def test_no_hold_fn_is_today(tmp_path):
    live = FL.Live(library=tmp_path, transport=ReplaySvc(Clock(0), {}), start=False)
    assert live.card_held_fn is None


# ---- the hold file: set, read, cleared, stale --------------------------------------------------------------------------
def test_hold_reads_only_with_the_switch(tmp_path, monkeypatch):
    RP.set_face_hold(tmp_path, "qwen-image-2512", now=100.0)
    monkeypatch.delenv("CRISSA_RENDER_FACE_HOLD", raising=False)
    assert RP.face_hold_reason(tmp_path, now=101.0) == ""
    monkeypatch.setenv("CRISSA_RENDER_FACE_HOLD", "1")
    assert "qwen-image-2512" in RP.face_hold_reason(tmp_path, now=101.0)
    RP.clear_face_hold(tmp_path)
    assert RP.face_hold_reason(tmp_path, now=101.0) == ""


def test_a_stale_hold_expires_by_its_deadline_its_pid_or_its_player_run(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_FACE_HOLD", "1")
    hd = RP.set_face_hold(tmp_path, "e", now=100.0)
    assert RP.face_hold(tmp_path, now=hd["deadline"] - 1) is not None
    assert RP.face_hold(tmp_path, now=hd["deadline"] + 1) is None                  # past its deadline
    RP.set_face_hold(tmp_path, "e", now=100.0, pid=2 ** 22 + 12345)                  # no such process
    assert RP.face_hold(tmp_path, now=101.0) is None
    RP.set_face_hold(tmp_path, "e", now=100.0)
    monkeypatch.setattr(RP, "SESSION", "another-player-run")                        # the player restarted mid-job
    assert RP.face_hold(tmp_path, now=101.0) is None


def test_the_deadline_covers_the_engines_own_limits(tmp_path):
    env = {"CRISSA_RENDER_COMFY_UP_S": "300", "CRISSA_RENDER_COMFY_JOB_S": "900"}
    hd = RP.set_face_hold(tmp_path, "e", env=env, now=0.0)
    assert hd["deadline"] >= 300 + 900


# ---- wait for the line's end, with a cap ---------------------------------------------------------------------------------
class FakeTime:
    def __init__(self, t=0.0):
        self.t = t

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_wait_returns_at_once_when_nothing_is_on_the_air():
    ft = FakeTime()
    waited, capped = RP.wait_for_line_end(lambda: "", 20.0, clock=ft.now, sleep=ft.sleep)
    assert waited == 0.0 and not capped


def test_wait_ends_when_the_line_ends():
    ft = FakeTime()
    waited, capped = RP.wait_for_line_end(lambda: "on air" if ft.t < 7.0 else "", 20.0, clock=ft.now, sleep=ft.sleep)
    assert 7.0 <= waited < 7.5 and not capped


def test_wait_stops_at_the_cap():
    ft = FakeTime()
    waited, capped = RP.wait_for_line_end(lambda: "on air", 20.0, clock=ft.now, sleep=ft.sleep)
    assert capped and 20.0 <= waited < 20.5


def test_wait_cap_is_settable(monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_FACE_HOLD_WAIT_S", "5")
    assert RP.face_hold_wait_s() == 5.0
    monkeypatch.delenv("CRISSA_RENDER_FACE_HOLD_WAIT_S")
    assert RP.face_hold_wait_s() == 20.0


# ---- the job: waits, holds, clears on every way out ----------------------------------------------------------------------
ROW = {"id": "qwen-image-2512", "label": "Qwen image", "kind": "comfy", "beside_her": True, "vram_gib": 30}


def _draw(tmp_path, monkeypatch, run_job, on_air=lambda: "", env_on=True):
    env = {"CRISSA_RENDER_FACE_HOLD": "1"} if env_on else {}
    ft = FakeTime(1000.0)
    monkeypatch.setattr(RP, "_now", ft.now)
    monkeypatch.setattr(RP, "_sleep", ft.sleep)
    monkeypatch.setattr(RP, "ON_AIR", on_air)
    monkeypatch.setattr(crissa_render_comfy, "run_job", run_job)
    RP.save(RP._blank(), tmp_path)
    RP._comfy_draw(ROW, "a desk, a photograph", 1, "user", None, 1, tmp_path, env)
    return ft


def test_a_line_on_the_air_makes_the_job_wait_for_its_end(tmp_path, monkeypatch):
    """The 12:56 run with the switch on: the job asked while a line was on the air starts after that line's end."""
    seen = {}
    t0, _ = _timeline()
    end = t0 + LINE_S - JOB_ASKED_AT                 # the line's end, as seconds after the job was asked (fake clock 1000)

    def run_job(row, values, work, env=None, log=None):
        seen["at"] = RP._now()
        seen["held"] = RP.face_hold(tmp_path, now=RP._now(), env=env)
        return [b"png"]
    _draw(tmp_path, monkeypatch, run_job, on_air=lambda: "on air" if RP._now() < 1000.0 + min(end, 15.0) else "")
    assert seen["at"] >= 1000.0 + min(end, 15.0)
    assert seen["held"] is not None and seen["held"]["engine"] == "qwen-image-2512"
    assert RP.face_hold(tmp_path, now=RP._now(), env={"CRISSA_RENDER_FACE_HOLD": "1"}) is None


@pytest.mark.parametrize("how", ["drew", "failed", "timed_out", "killed"])
def test_the_hold_is_cleared_on_every_way_out(tmp_path, monkeypatch, how):
    def run_job(row, values, work, env=None, log=None):
        assert RP.face_hold(tmp_path, now=RP._now(), env=env) is not None
        if how == "failed":
            raise crissa_render_comfy.JobError("the engine said no")
        if how == "timed_out":
            raise crissa_render_comfy.JobError("The picture took too long; the engine was stopped.")
        if how == "killed":
            raise KeyboardInterrupt
        return [b"png"]
    if how == "killed":
        with pytest.raises(KeyboardInterrupt):
            _draw(tmp_path, monkeypatch, run_job)
    else:
        _draw(tmp_path, monkeypatch, run_job)
    assert not (RP.folder(tmp_path) / RP.HOLD_FILE).exists()


def test_switch_off_the_job_neither_waits_nor_holds(tmp_path, monkeypatch):
    asked = []

    def on_air():
        asked.append(1)
        return "on air"

    def run_job(row, values, work, env=None, log=None):
        assert not (RP.folder(tmp_path) / RP.HOLD_FILE).exists()
        return [b"png"]
    ft = _draw(tmp_path, monkeypatch, run_job, on_air=on_air, env_on=False)
    assert ft.t == 1000.0 and asked == []


# ---- the engine card says so -------------------------------------------------------------------------------------------
def _qwen(env):
    env = dict(env, CRISSA_RENDER_COMFY="1", CRISSA_RENDER_COMFY_RUNNER="/bin/true")
    return next(r for r in RP.engines(60.0, env)["engines"] if r["id"] == "qwen-image-2512")


def test_switch_off_the_card_is_as_today():
    row = _qwen({})
    assert row["beside_her"] is True and RP.TILES_WORDS not in row["hover"]
    assert RP.tiles_words({}) == RP.TILES_WORDS


def test_switch_on_qwen_is_not_beside_her_for_speech_and_the_hover_names_the_agent(monkeypatch):
    monkeypatch.setattr(RP, "_agent_name", lambda: "Crissa")
    row = _qwen({"CRISSA_RENDER_FACE_HOLD": "1"})
    assert row["beside_her"] is False
    assert row["fit"] == "fits"                                  # the fit check is kept: 30 + 4 GB on 60 free
    assert "While it draws, Crissa talks on tiles; the drawn face comes back after." in row["hover"]
    assert " her " not in (" " + RP.tiles_words({"CRISSA_RENDER_FACE_HOLD": "1"}) + " ")


def test_the_hover_says_the_agent_when_no_name_is_known(monkeypatch):
    monkeypatch.setattr(RP, "_agent_name", lambda: "")
    assert RP.tiles_words({"CRISSA_RENDER_FACE_HOLD": "1"}).startswith("While it draws, the agent talks on tiles")


# ---- (a) the medium first -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("brief, want", [
    ("A clean wooden desk by a window, a photograph.", "Photograph of a clean wooden desk by a window."),
    ("a red barn at dusk, photograph", "Photograph of a red barn at dusk"),
    ("A cat on a sofa, a photo", "Photograph of a cat on a sofa"),
    ("Photograph of a clean desk.", "Photograph of a clean desk."),
    ("A watercolor of a harbour", "A watercolor of a harbour"),
])
def test_the_medium_goes_first(brief, want):
    assert RP.medium_first(brief) == want


def test_the_engine_gets_the_medium_first(tmp_path, monkeypatch):
    got = {}

    def run_job(row, values, work, env=None, log=None):
        got["prompt"] = values["prompt"]
        return [b"png"]
    _draw(tmp_path, monkeypatch, run_job, env_on=False)
    assert got["prompt"] == "Photograph of a desk"
    assert RP.load(tmp_path)["versions"][-1]["brief"] == "a desk, a photograph"     # the version keeps his words


# ---- the player's side (lifted from scripts/house-conductor.py, as tests/test_flashhead_sound_lead_20261124.py does) -------
import ast  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402

COND = (Path(__file__).resolve().parent.parent / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _lift(names: set, ns: dict) -> dict:
    nodes = [n for n in ast.parse(COND).body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == names
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


class _Slot:
    is_flashhead = True
    provider, ok, err, fps = "flashhead (CUDA)", True, "", 24.0
    sess = types.SimpleNamespace(load_s=0.0)
    card_held_fn = None
    _ann_pending = None

    def __init__(self, in_line=False):
        self._in = in_line

    def lead_ready(self):
        return True

    def in_line(self, now):
        return self._in


def _ns(monkeypatch, slot, held=""):
    fh = types.ModuleType("flashhead_live")
    fh.Live = lambda **kw: slot
    monkeypatch.setitem(sys.modules, "flashhead_live", fh)
    rp = types.SimpleNamespace(face_hold_on=lambda: RP.face_hold_on(), face_hold_reason=lambda: held)
    ns = {"W2L_MODE": "flashhead", "_W2L_LIVE": None, "_W2L_TRIED": 0.0, "W2L_RETRY_S": 60.0, "W2L_FPS": 24.0, "POSE_SET": False,
          "POSE_DIR": Path("/nowhere"), "time": time, "_occupancy_mode": lambda: "", "os": os, "STATE": {},
          "crissa_render_page": rp, "say_pending": lambda: 0}
    return _lift({"_flashhead_field", "_w2l_device", "_w2l_live", "_flashhead_loop_clock", "_render_card_held",
                  "_render_on_air"}, ns)


def test_player_switch_off_the_field_and_the_slot_are_today(monkeypatch):
    monkeypatch.delenv("CRISSA_RENDER_FACE_HOLD", raising=False)
    slot = _Slot()
    ns = _ns(monkeypatch, slot, held="a picture is drawing on q")
    assert ns["_flashhead_field"]() == {"flashhead": {"on": True, "answering": True}}
    assert slot.card_held_fn is None


def test_player_switch_on_house_speak_reads_not_answering_and_the_slot_reads_the_hold(monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_FACE_HOLD", "1")
    slot = _Slot()
    ns = _ns(monkeypatch, slot, held="a picture is drawing on q")
    assert ns["_flashhead_field"]() == {"flashhead": {"on": True, "answering": False,
                                                      "card_held": "a picture is drawing on q"}}
    assert slot.card_held_fn is not None and slot.card_held_fn() == "a picture is drawing on q"


def test_player_on_air_reads_the_mouth_the_speakers_and_the_slot(monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_FACE_HOLD", "1")
    ns = _ns(monkeypatch, _Slot())
    assert ns["_render_on_air"]() == ""
    ns["STATE"]["mouth"] = types.SimpleNamespace(painting=lambda: True)
    assert ns["_render_on_air"]() == "a line is on the air"
    ns["STATE"]["mouth"] = types.SimpleNamespace(painting=lambda: False)
    ns["say_pending"] = lambda: 1
    assert ns["_render_on_air"]() == "a line is being made"
    ns["say_pending"] = lambda: 0
    ns["_W2L_LIVE"] = _Slot(in_line=True)
    assert ns["_render_on_air"]() == "a line is in the drawn head's hand"


def test_player_hands_its_on_air_answer_to_the_page():
    assert "crissa_render_page.ON_AIR = _render_on_air" in COND


def test_her_render_tool_asks_for_the_medium_first():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules" / "ear"))
    from crissa_bridge import render_call
    d = render_call.TOOL["function"]["parameters"]["properties"]["prompt"]["description"]
    assert "medium FIRST" in d and "Photograph of" in d
