"""Announced lines, house-speak's half (2026-11-28, build 23; share CONTRACT-20261128-announced-lines-and-queue.md).
HOUSE_SPEAK_ANNOUNCED=1: the bridge's name for the piece kept for life, the player told right after /line/schedule, the
release aimed at the drawing service's aim_t0 (wait only, capped, logged), the arm step's later air time told to the
service and the player, a refused third piece offered again under its own name. Off = today. No sound, no server: every
post is a fake."""
from __future__ import annotations

import importlib.util
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("house_speak_announced", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("HOUSE_SPEAK_ANNOUNCED", "HOUSE_SPEAK_ANNOUNCED_AIM_CAP_S"):
        monkeypatch.delenv(k, raising=False)
    hs._FH_NAME["name"] = ""
    hs._LINE.clear()
    yield
    hs._FH_NAME["name"] = ""


class _Svc:
    """A fake drawing service: records posts; refuses /line/feed while `refuse` says so; answers /line/state."""

    def __init__(self, refuse: str = "", state: dict | None = None):
        self.posts, self.refuse, self.state = [], refuse, dict(state or {})

    def post(self, path, body):
        self.posts.append((path, dict(body)))
        if path == "/line/feed" and self.refuse:
            raise _Refusal(self.refuse)
        return {"ok": True}

    def get(self, path):
        return dict(self.state)


class _Refusal(Exception):
    def __init__(self, why):
        super().__init__(why)
        self._why = why

    def read(self):
        import json
        return json.dumps({"why": self._why}).encode()


def _prep(svc):
    return hs._Prepared(24000, "http://127.0.0.1:1", post=svc.post, get=svc.get)


def _drain(p, n=50):
    done = threading.Event()
    p._q.put_nowait(done.set)
    done.wait(2.0)


# ---- the name ---------------------------------------------------------------------------------------------------------
def test_off_names_and_renames_as_today():
    hs._FH_NAME["name"] = "r123-4-p1"
    p = _prep(_Svc(refuse="busy: a line is being drawn for her now; this one is not prepared"))
    assert p.line.startswith("prep-")                          # the bridge's name is ignored with the switch off
    p.add(b"\0" * 9600)
    _drain(p)
    assert p.refused and p.retry() and p.line.endswith("-r")


def test_on_keeps_the_bridges_name_for_life(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    hs._FH_NAME["name"] = "r123-4-p1"
    svc = _Svc(refuse="busy: a line is being drawn for her now; this one is not prepared")
    p = _prep(svc)
    assert p.line == "r123-4-p1"
    p.add(b"\0" * 9600)
    _drain(p)
    svc.refuse = ""
    assert p.refused and p.retry() and p.line == "r123-4-p1"   # offered again under the SAME name
    _drain(p)
    assert all(b["line"] == "r123-4-p1" for path, b in svc.posts if path == "/line/feed")


def test_on_without_a_name_is_todays_name(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    assert _prep(_Svc()).line.startswith("prep-")


# ---- the player is told -------------------------------------------------------------------------------------------
def test_announce_off_posts_nothing():
    got = []
    assert hs._announce("r1-1-p1", "scheduled", 100.0, post=got.append) is False and got == []


def test_announce_on_posts_the_line_and_its_t0(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    got = []
    assert hs._announce("r1-1-p1", "scheduled", 100.12345, post=got.append)
    assert got == [{"line": "r1-1-p1", "state": "scheduled", "t0": 100.1235}]
    assert hs._announce("r1-1-p1", "cancelled", post=got.append) and got[-1] == {"line": "r1-1-p1", "state": "cancelled"}
    assert hs.announce_url().endswith("/v1/flashhead/announce")


# ---- the aimed release ---------------------------------------------------------------------------------------------
def _aim(monkeypatch, aim, t_pad=1000.0, lead_s=0.5, on=True):
    if on:
        monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    monkeypatch.setattr(hs, "sheet_lead_s", lambda: 0.33)
    monkeypatch.setattr(hs, "MOUTH_LATENCY_MS", 90.0)
    svc = _Svc(state={"aim_t0": aim} if aim is not None else {})
    calls = []
    orig = svc.get
    svc.get = lambda path: (calls.append(path), orig(path))[1]
    hs._LINE.clear()
    return hs.aimed_extra_s(_prep(svc), t_pad, lead_s), calls


def test_aim_off_asks_nothing(monkeypatch):
    extra, calls = _aim(monkeypatch, 1001.5, on=False)
    assert extra == 0.0 and calls == []


def test_aim_later_than_today_waits_for_it(monkeypatch):
    # today: air = 1000 + 0.5 + 0.09 = 1000.59; the aim wants air = 1000.6 + 0.33 = 1000.93 -> 0.34 s more silence
    extra, calls = _aim(monkeypatch, 1000.6)
    assert abs(extra - 0.34) < 1e-6 and calls and hs._LINE["aim_wait_s"] == 0.34


def test_aim_never_starts_her_early(monkeypatch):
    extra, _ = _aim(monkeypatch, 999.0)
    assert extra == 0.0 and hs._LINE["aim_wait_s"] == 0.0


def test_aim_is_capped_and_says_so(monkeypatch):
    extra, _ = _aim(monkeypatch, 1005.0)
    assert extra == 1.0 and hs._LINE["aim_capped_s"] > 1.0


def test_no_aim_is_today(monkeypatch):
    extra, _ = _aim(monkeypatch, None)
    assert extra == 0.0 and "aim_wait_s" not in hs._LINE


# ---- the arm step's later air time is told -------------------------------------------------------------------------
def test_retimer_schedules_and_announces_again(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    monkeypatch.setattr(hs, "sheet_lead_s", lambda: 0.33)
    sent = []
    monkeypatch.setattr(hs, "_announce", lambda line, state, t0=None, post=None: sent.append((line, state, t0)))
    svc = _Svc()
    p = _prep(svc)
    hs._retimer(p)(1000.0, 1000.08)
    assert svc.posts[-1] == ("/line/schedule", {"line": p.line, "t0": round(1000.08 - 0.33, 4)})
    assert sent == [(p.line, "scheduled", 1000.08 - 0.33)] and hs._LINE["retimed_s"] == 0.08


def test_mouthair_arm_step_calls_the_retimer_only_when_set(monkeypatch):
    monkeypatch.setattr(hs.MouthAir, "_post_lead_prefix", lambda self: None)
    got = []
    a = hs.MouthAir(time.time() - 5.0, 24000)               # predicted in the past: the arm step moves it to now
    a._on_retime = lambda was, now_at: got.append((was, now_at))
    a.feed(b"\0" * 960)
    for _ in range(100):
        if got:
            break
        time.sleep(0.01)
    assert got and got[0][1] > got[0][0]
    b = hs.MouthAir(time.time() - 5.0, 24000)               # today: no re-timer, nothing called
    b.feed(b"\0" * 960)
    assert b.air_at >= time.time() - 1.0


# ---- a refused third piece is offered again under its own name ------------------------------------------------------
def test_held_refusal_is_offered_again_when_free(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    hs._FH_NAME["name"] = "r9-2-p3"
    svc = _Svc(refuse="busy: one piece is already held")
    p = _prep(svc)
    p.add(b"\0" * 9600)
    _drain(p)
    assert p.refused.startswith("busy: one piece is already held")
    svc.refuse = ""                                           # the held one was promoted
    p._held_wait = True
    p._offer_when_free(every_s=0.0, max_s=2.0, sleep=lambda s: None)
    assert not p.refused and hs._LINE["prep_offered_again"] >= 1
    feeds = [b for path, b in svc.posts if path == "/line/feed"]
    assert len(feeds) >= 2 and all(b["line"] == "r9-2-p3" for b in feeds)


def test_held_refusal_off_never_polls(monkeypatch):
    svc = _Svc(refuse="busy: one piece is already held")
    p = _prep(svc)
    p.add(b"\0" * 9600)
    _drain(p)
    assert not getattr(p, "_held_wait", False)


# ---- one road: the prepare road carries the line, retried, batched, acknowledged ----------------------------------------
class _Flaky:
    """Fails `n` times with a lost link (no reason), then answers."""

    def __init__(self, n):
        self.n, self.calls = n, 0

    def __call__(self, path, body):
        self.calls += 1
        if self.calls <= self.n:
            raise OSError("timed out")
        return {"ok": True}


def test_post_off_tries_once():
    f = _Flaky(1)
    p = hs._Prepared(24000, "http://127.0.0.1:1", post=f, get=lambda path: {})
    with pytest.raises(OSError):
        p._post_retrying("/line/feed", {"line": "x"})
    assert f.calls == 1


def test_post_on_retries_a_lost_link_not_a_refusal(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    f = _Flaky(2)
    p = hs._Prepared(24000, "http://127.0.0.1:1", post=f, get=lambda path: {})
    p._post_retrying("/line/feed", {"line": "x"}, sleep=lambda s: None)
    assert f.calls == 3 and hs._LINE["prep_post_retries"] == 2
    svc = _Svc(refuse="busy: a line is being drawn for her now; this one is not prepared")
    q = _prep(svc)
    with pytest.raises(_Refusal) as e:
        q._post_retrying("/line/feed", {"line": "x"}, sleep=lambda s: None)
    assert len(svc.posts) == 1 and getattr(e.value, "_why_read", "").startswith("busy")


def test_on_batches_rows_and_counts_what_was_acknowledged(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    sizes, gate = [], threading.Event()

    def post(path, body):
        if path == "/line/feed":
            gate.wait(1.0)                       # the first post is slow: the rows behind it wait in the queue
            sizes.append(len(body["rows"]))
        return {"ok": True}
    p = hs._Prepared(24000, "http://127.0.0.1:1", post=post, get=lambda path: {})
    for _ in range(10):
        p.add(b"\0" * 4800)                      # 0.1 s reads, one row each
    time.sleep(0.05)
    gate.set()
    _drain(p)
    assert sum(sizes) == 10 and max(sizes) > 1 and hs._LINE["prep_rows_acked"] == 10


def test_off_posts_one_row_at_a_time():
    sizes = []
    p = hs._Prepared(24000, "http://127.0.0.1:1", post=lambda path, b: sizes.append(len(b.get("rows") or [])) or {},
                     get=lambda path: {})
    for _ in range(5):
        p.add(b"\0" * 4800)
    _drain(p)
    assert sizes == [1] * 5 and "prep_rows_acked" not in hs._LINE


def test_the_second_announce_carries_the_end(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    sent = []
    monkeypatch.setattr(hs, "_announce", lambda line, state, t0=None, post=None, end=None: sent.append((line, state, t0, end)))
    hs._FH_NAME["name"] = "r1-2-p1"
    p = _prep(_Svc())
    p.add(b"\0" * 48000)                          # 1.0 s of her sound
    assert p.schedule(500.0) and p.t0 == 500.0
    p.announced_ok = True
    p.end()
    _drain(p)
    assert sent == [("r1-2-p1", "scheduled", 500.0, 501.0)]


def test_no_second_announce_when_the_first_was_not_taken(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    sent = []
    monkeypatch.setattr(hs, "_announce", lambda *a, **k: sent.append(a))
    p = _prep(_Svc())
    p.schedule(500.0)
    p.end()
    _drain(p)
    assert sent == []


def test_a_muted_ahead_copy_posts_nothing():
    posted = []
    a = hs._AheadPcm(24000, post=posted.append)
    a.mute = True
    a.start(type("Air", (), {"air_at": time.time() + 1.0, "gap_s": 0.0})())
    a.add(b"\0" * 9600)
    time.sleep(0.05)
    assert posted == []


# ---- one sheet lead per reply ------------------------------------------------------------------------------------------
def test_sheet_lead_frozen_for_the_reply(monkeypatch, tmp_path):
    f = tmp_path / "lead.json"
    assert hs.frozen_turn_lead_ms(333.3, "live", name="r1-5-p1", path=f) == (333.3, "live")      # off: today
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    assert hs.frozen_turn_lead_ms(333.3, "live", name="r1-5-p1", path=f) == (333.3, "live")      # piece 1 keeps its own
    ms, src = hs.frozen_turn_lead_ms(541.7, "live", name="r1-5-p2", path=f)
    assert ms == 333.3 and "frozen" in src                                                        # piece 2 takes piece 1's
    assert hs.frozen_turn_lead_ms(541.7, "live", name="r1-5-p3-s2", path=f)[0] == 333.3
    assert hs.frozen_turn_lead_ms(541.7, "live", name="r1-6-p2", path=f) == (541.7, "live")      # another reply: its own
    assert hs.frozen_turn_lead_ms(541.7, "live", name="", path=f) == (541.7, "live")             # no name: today


# ---- the pace of a short line is never saved -------------------------------------------------------------------------
def test_short_line_pace_not_saved(monkeypatch):
    saved = []
    monkeypatch.setattr(hs, "_HOUSE", False)
    monkeypatch.setattr(hs, "save_pocket_pace", lambda pace, late=0.0: saved.append(pace))
    monkeypatch.setattr(hs, "mouth_align_on", lambda: True)
    monkeypatch.setenv("HOUSE_SPEAK_POCKET_PACE_MADE", "1")
    for made, want in ((2.0, []), (4.0, [4.0])):
        saved.clear()
        hs._LINE.clear()
        ec = object.__new__(hs._EarlyClock)
        ec.whole = bytearray(int(made * 24000) * 2)
        ec.attached, ec._last_end = False, 0

        class _MC:
            sr, _fell_back = 24000, False

            def attach(self, air):
                pass

            def finish(self, whole):
                return True
        ec.mc = _MC()
        ec.reader = type("R", (), {"done": threading.Event(), "error": None, "cut": 0})()
        ec.reader.done.set()
        ec.t_first = time.monotonic() - 5.0
        ec.t_last = ec.t_first + 1.0
        ec.attach(object())
        for _ in range(100):
            if "pocket_pace" in hs._LINE and (saved or "pocket_pace_not_saved" in hs._LINE):
                break
            time.sleep(0.01)
        assert saved == want, (made, saved, hs._LINE)
