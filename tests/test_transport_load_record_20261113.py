"""WHO MOVED THE PLAYHEAD (house-rails-75 2026-11-13, for house-rails-38: a loaded drive saw the bench leave adopt-ok for crissa-phone-talk-up3-w2 and nothing
could name the mover). Every clip change play() seats is recorded: seq, key, prev, since, by (the transport verb + who, the POST route, or the
thread), the calling functions; /v1/state transport.loaded + transport.loads. Kill HOUSE_TRANSPORT_LOAD_RECORD=0."""
import ast
import collections
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()


def _ns():
    tree = ast.parse(SRC)
    fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "load_note"]
    g = {"LOAD_RECORD": True, "LOAD_BY": threading.local(), "LOADS": collections.deque(maxlen=16), "_LOAD_SEQ": [0],
         "time": time, "threading": threading}
    exec(compile(ast.Module(body=fn, type_ignores=[]), "house-conductor.py", "exec"), g)       # noqa: S102 - our own source
    return g


class _PH:
    pass


def test_a_load_names_who_and_from_what():
    g = _ns()
    ph = _PH()
    g["LOAD_BY"].who = "transport load (composer)"
    g["load_note"](ph, "crissa-phone-talk-adopt-ok", "crissa-phone-talk-up3-w2")
    g["LOAD_BY"].who = None

    def internal():
        g["load_note"](ph, "crissa-phone-talk-up3-w2", "crissa-phone-talk-adopt-ok")
    t = threading.Thread(target=internal, name="say-follow")
    t.start(); t.join()
    a, b = list(g["LOADS"])
    assert a["seq"] == 1 and a["by"] == "transport load (composer)" and a["prev"] == "crissa-phone-talk-up3-w2"
    assert b["seq"] == 2 and b["by"] == "internal: say-follow" and b["stack"] and ph._loaded is b      # the stack drops load_note and play() itself: it names play()'s callers


def test_the_record_is_wired():
    assert "load_note(self, key, prev)" in SRC and '"loads": list(LOADS) if LOAD_RECORD else None,' in SRC
    assert 'LOAD_BY.who = "transport %s (%s)" % (body.get("verb"), who)' in SRC


def test_one_seat_at_a_time_and_a_stale_load_is_refused():
    """the cause the record named (11-13): two loads interleaved camp and play on two request threads"""
    assert "SEAT_LOCK = threading.RLock()" in SRC
    tv = SRC[SRC.index("def transport_verb("):SRC.index("def transport_verb(") + 3500]
    assert "with seat_lock():" in tv and 'float(issued) < LAST_LOAD_ISSUED[0]' in tv and '"stale": True' in tv
    play_route = SRC[SRC.index("            with seat_lock():                        # camp + play as one step"):][:900]
    assert "ph.seq.camp = key" in play_route and "ok = ph.play(key" in play_route
    adv = SRC[SRC.index("    def _advance(self) -> None:"):][:6000]
    assert "SEAT_LOCK.acquire(blocking=False)" in adv
    page = (ROOT / "display" / "clip-doctor.html").read_text()
    assert 'verb === "load" ? {issued: Date.now()} : {}' in page and "!r.stale && r.error" in page
