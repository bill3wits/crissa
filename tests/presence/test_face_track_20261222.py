"""The face track and the "still him" lease (b30, 12-22). Made-up boxes and vectors only; no camera, no model."""
import types

import numpy as np
import pytest

from crissa_presence import face_track as ft

BOX = [100.0, 100.0, 200.0, 220.0]
OWNER = "owner"


def _v(seed):
    v = np.random.default_rng(seed).normal(size=16).astype(np.float32)
    return v / np.linalg.norm(v)


def _tr(mode="1", **kw):
    rows = []
    return ft.FaceTrack(mode_=mode, recheck_s=kw.get("recheck_s", 5.0), lease_s=kw.get("lease_s", 20.0),
                        owner=lambda: OWNER, log=rows.append), rows


def _full(tr, box, now, who=OWNER, sim=0.8, fresh=False, seed=1):
    dec = tr.lookup(box, now, fresh=fresh)
    tr.record(dec, box, _v(seed), who, sim, now)
    return dec


def _frame(tr, n, now):
    tr.begin_frame(n, now)


def test_continue_rule_overlap_and_movement():
    assert ft.continues(BOX, BOX)
    assert ft.continues(BOX, [105.0, 100.0, 205.0, 220.0])            # 5 px of 100: small move
    assert not ft.continues(BOX, [120.0, 100.0, 220.0, 220.0])        # 20 % of the width
    assert not ft.continues(BOX, [300.0, 100.0, 400.0, 220.0])        # no overlap


def test_first_sight_is_a_full_embed_then_reuse():
    tr, _ = _tr()
    _frame(tr, 1, 0.0)
    d = tr.lookup(BOX, 0.0)
    assert not d.reuse and d.reason == "new"
    tr.record(d, BOX, _v(1), OWNER, 0.8, 0.0)
    _frame(tr, 1, 0.5)
    d2 = tr.lookup(BOX, 0.5)
    assert d2.reuse and d2.reason == "reuse"


def test_recheck_after_five_seconds():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    for k in range(1, 10):
        _frame(tr, 1, k * 0.5)
        d = tr.lookup(BOX, k * 0.5)
        if k * 0.5 < 5.0:
            assert d.reuse
            tr.reuse(d, BOX, k * 0.5)
        else:
            assert not d.reuse and d.reason == "recheck"
            tr.record(d, BOX, _v(1), OWNER, 0.8, k * 0.5)
            break


def test_second_person_in_same_box_after_first_leaves_is_a_full_embed():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 0, 0.5)                       # he leaves: no faces
    _frame(tr, 1, 3.0)                       # someone else, same box
    assert not tr.lookup(BOX, 3.0).reuse
    assert not tr.still_him(3.0)


def test_gap_over_one_second_is_lost_even_with_the_same_count():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 1, 2.0)
    d = tr.lookup(BOX, 2.0)
    assert not d.reuse and d.reason == "lost"


def test_settled_tick_of_one_second_still_continues():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 1, 1.05)
    assert tr.lookup(BOX, 1.05).reuse


def test_two_faces_no_lease():
    tr, _ = _tr()
    other = [400.0, 100.0, 500.0, 220.0]
    _frame(tr, 2, 0.0)
    _full(tr, BOX, 0.0); _full(tr, other, 0.0, who="x", sim=0.7, seed=2)
    assert not tr.still_him(0.1)


def _sit(tr, t0, t1, step=0.5):
    """He sits still from t0 to t1: a reuse each tick, a full embed when it is due."""
    t = t0
    while t <= t1 + 1e-9:
        _frame(tr, 1, t)
        d = tr.lookup(BOX, t)
        if d.reuse:
            tr.reuse(d, BOX, t)
        else:
            tr.record(d, BOX, _v(1), OWNER, 0.8, t)
        t += step


def test_lease_is_renewed_by_each_matching_full_embed_while_he_sits():
    tr, _ = _tr()
    _sit(tr, 0.0, 60.0)
    assert tr.still_him(60.0)                  # a minute on: renewed every 5 s, never ran out


def test_lease_expires_at_twenty_seconds_when_full_embeds_stop_matching():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    assert tr.still_him(10.0)
    assert not tr.still_him(20.5)


def test_lease_is_not_renewed_by_a_full_embed_that_does_not_match():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 1, 5.0)
    d = tr.lookup(BOX, 5.0)
    tr.record(d, BOX, _v(9), "someone", 0.9, 5.0)
    assert not tr.still_him(5.1)


def test_lease_below_the_bar_is_never_given():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0, sim=0.3)
    assert not tr.still_him(0.1)


def test_lease_ends_at_once_on_a_box_jump():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 1, 0.5)
    jumped = [300.0, 100.0, 400.0, 220.0]
    d = tr.lookup(jumped, 0.5)
    assert not d.reuse and d.reason in ("new", "jump")
    tr.record(d, jumped, _v(3), "someone", 0.2, 0.5)
    assert not tr.still_him(0.6)
    _frame(tr, 1, 1.0)
    assert not tr.still_him(1.0)


def test_lease_zero_means_no_lease():
    tr, _ = _tr(lease_s=0)
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    assert not tr.still_him(0.1)


def test_fresh_ignores_track_and_lease():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 1, 0.5)
    d = tr.lookup(BOX, 0.5, fresh=True)
    assert not d.reuse and d.reason == "fresh"


def test_mode_zero_consults_nothing():
    tr, _ = _tr(mode="0")
    _frame(tr, 1, 0.0)
    d = tr.lookup(BOX, 0.0)
    assert not d.reuse and d.reason == "off" and tr.tracks == []


def test_report_mode_logs_a_row_and_counts_would_reuse():
    tr, rows = _tr(mode="report")
    _frame(tr, 1, 0.0)
    d = tr.lookup(BOX, 0.0)
    tr.observe(d, BOX, _v(1), OWNER, 0.8, 0.0)
    _frame(tr, 1, 0.5)
    d = tr.lookup(BOX, 0.5)
    row = tr.observe(d, BOX, _v(1), OWNER, 0.8, 0.5)
    assert row["would_reuse"] and row["same_who"] and row["sim_reused_vs_fresh"] > 0.99
    assert tr.counts["would_reuse"] == 1 and tr.counts["would_reuse_other"] == 0
    assert len(rows) == 2


def test_report_mode_counts_would_reuse_but_someone_else():
    tr, _ = _tr(mode="report")
    _frame(tr, 1, 0.0)
    tr.observe(tr.lookup(BOX, 0.0), BOX, _v(1), OWNER, 0.8, 0.0)
    _frame(tr, 1, 0.5)
    row = tr.observe(tr.lookup(BOX, 0.5), BOX, _v(7), "other", 0.9, 0.5)
    assert not row["same_who"] and tr.counts["would_reuse_other"] == 1


def test_an_error_inside_the_track_means_no_reuse():
    tr, _ = _tr()
    _frame(tr, 1, 0.0); _full(tr, BOX, 0.0)
    _frame(tr, 1, 0.5)
    d = tr.lookup("not a box", 0.5)
    assert not d.reuse and d.reason == "error"
    tr.tracks = None                          # corrupted state
    _frame(tr, 1, 1.0)
    assert not tr.still_him(1.0)


def test_mode_reads_the_env(monkeypatch):
    monkeypatch.delenv("CRISSA_FACE_TRACK", raising=False)
    assert ft.mode() == "report"
    for v, w in (("0", "0"), ("1", "1"), ("report", "report"), ("off", "0")):
        monkeypatch.setenv("CRISSA_FACE_TRACK", v)
        assert ft.mode() == w


# ---- the call site, with a fake engine counting embeds -------------------------------------------------------------
class _Face:
    def __init__(self, box):
        self.bbox = np.asarray(box, dtype=np.float32)
        self._emb, self._tried, self._frame = None, False, None


def _stub(monkeypatch, mode_value):
    from crissa_presence import service as S
    monkeypatch.setenv("CRISSA_FACE_TRACK", mode_value)
    calls = {"n": 0}
    vec = _v(1)

    def embed(f):
        calls["n"] += 1
        return vec
    eng = types.SimpleNamespace(face=types.SimpleNamespace(embed=embed), enrolled={OWNER: [vec]})
    me = types.SimpleNamespace(engine=eng, _user_id=lambda: OWNER)
    me._face_track_obj = types.MethodType(S.PresenceService._face_track_obj, me)
    me._ft_begin = types.MethodType(S.PresenceService._ft_begin, me)
    me._door_embed = types.MethodType(S.PresenceService._door_embed, me)
    return me, calls


def _run(me, ticks, fresh=False):
    out = []
    for k in range(ticks):
        now = 100.0 + k * 0.5
        me._ft_begin(1, now)
        out.append(me._door_embed(_Face(BOX), now, fresh))
    return out


def test_call_site_mode_1_embeds_at_first_sight_and_each_five_seconds(monkeypatch):
    me, calls = _stub(monkeypatch, "1")
    _run(me, 20)                               # ticks at 0 .. 9.5 s
    assert calls["n"] == 2                     # first sight (0 s) and the recheck (5 s)


def test_call_site_report_embeds_every_tick(monkeypatch):
    me, calls = _stub(monkeypatch, "report")
    _run(me, 20)
    assert calls["n"] == 20
    assert me._face_track_obj().counts["would_reuse"] > 0


def test_call_site_mode_0_embeds_every_tick_and_makes_no_track(monkeypatch):
    me, calls = _stub(monkeypatch, "0")
    _run(me, 20)
    assert calls["n"] == 20 and me._face_track_obj() is None


def test_call_site_fresh_embeds_every_tick(monkeypatch):
    me, calls = _stub(monkeypatch, "1")
    _run(me, 20, fresh=True)
    assert calls["n"] == 20


def test_call_site_embed_error_in_the_track_falls_back_to_the_model(monkeypatch):
    me, calls = _stub(monkeypatch, "1")
    tr = me._face_track_obj()
    tr.lookup = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    _run(me, 3)
    assert calls["n"] == 3


# ---- the security rule, held by the code's shape --------------------------------------------------------------------
def test_run_door_once_takes_fresh_and_the_debug_route_passes_it():
    import inspect
    from crissa_presence import server as SV
    from crissa_presence import service as S
    assert "fresh" in inspect.signature(S.PresenceService.run_door_once).parameters
    assert "run_door_once(fresh=True)" in inspect.getsource(SV)


def test_only_the_door_scan_reaches_the_track():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "modules" / "presence" / "crissa_presence"
    users = sorted(p.name for p in root.glob("*.py") if "face_track" in p.read_text(encoding="utf-8") and p.name != "face_track.py")
    assert users == ["service.py"]            # no look, lamp or grant file imports the track
    src = (root / "service.py").read_text(encoding="utf-8")
    assert src.count("self._door_embed(") == 2 and "tr.lookup(" in src
