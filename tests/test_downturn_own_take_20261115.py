"""A bowed-and-turned HARVEST take is the downturn row by definition (house-rails-20 / helper 2, 2026-11-15). DARK: HOUSE_MOUTH_DOWNTURN_OWN_TAKE (+ HOUSE_MOUTH_DOWNTURN=1)."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

DT = {"pose_class": "downturn", "role": "oneshot"}


def _mp(monkeypatch, own=None, row=None):
    for k in ("HOUSE_MOUTH_DOWNTURN", "HOUSE_MOUTH_DOWNTURN_OWN_TAKE"):
        monkeypatch.delenv(k, raising=False)
    if row is not None:
        monkeypatch.setenv("HOUSE_MOUTH_DOWNTURN", row)
    if own is not None:
        monkeypatch.setenv("HOUSE_MOUTH_DOWNTURN_OWN_TAKE", own)
    import mouth_playlist as M
    return importlib.reload(M)


def test_off_by_default_and_off_without_the_row_switch(monkeypatch):
    M = _mp(monkeypatch)
    assert M.MOUTH_DOWNTURN_OWN_TAKE is False and M.downturn_own_take(DT) is False
    M = _mp(monkeypatch, own="1")                                  # the own-take switch alone does nothing: the two-axis row stays off
    assert M.downturn_own_take(DT) is False


def test_on_only_for_a_downturn_pose_class(monkeypatch):
    M = _mp(monkeypatch, own="1", row="1")
    assert M.downturn_own_take(DT) is True
    for row in ({"pose_class": "turn"}, {"pose_class": "down"}, {"pose_class": "up"}, {}, None):
        assert M.downturn_own_take(row) is False                   # a loop whose head moves through angles keeps the per-frame rule
    assert M.downturn_row(True, -4.3) is False                     # the pitch rule itself is unchanged (the head track's -4 never passes the fold)


def test_the_conductor_only_adds_an_or_clause_inside_the_existing_guard():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'if MOUTH_DOWNTURN and band and _frs:' in src
    assert '_dt = downturn_row(True, _pd, bool(getattr(self, "_pl_dt", False))) or downturn_own_take(self.lib.rows.get(self.key))' in src


def test_a_class_the_bank_lacks_falls_back_inside_the_station(monkeypatch):
    M = _mp(monkeypatch, own="1", row="1")
    pl = {"index": {"downturn/0/TDN": "t.png", "downturn/0/rest-open": "r.png", "downturn/0/EH": "e.png"}}
    assert M.own_bank_fallback(pl, "S/Z") == "t.png"               # the nearest shape neighbour the bank holds
    assert M.own_bank_fallback(pl, "FV") == "t.png"                # FV -> TH (absent) -> TDN
    assert M.own_bank_fallback(pl, "EE") == "e.png"
    assert M.own_bank_fallback(pl, "KG") == "r.png"                # a class with no chain: rest-open of the same bank
    assert M.own_bank_fallback({"index": {"profile/0/TDN": "p.png"}}, "S/Z") is None     # only THIS station's bank counts: never a profile tile
    assert M.own_bank_fallback(None, "S/Z") is None


def test_the_conductor_falls_back_only_for_an_own_take_downturn_row():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert "if not _hit and _k and downturn_own_take(self.rows.get(face_key)):" in src
    assert "downturn_own_take(self.lib.rows.get(face_key))" not in src      # Library has .rows, not .lib (the AttributeError da found on pair C); the Playhead call site keeps self.lib.rows.get(self.key)


def test_a_down_harvest_take_keeps_its_desk_bank(monkeypatch):
    monkeypatch.delenv("HOUSE_MOUTH_DOWN_OWN_TAKE", raising=False)
    import mouth_playlist as M0
    M = importlib.reload(M0)
    take = {"pose_class": "down", "role": "oneshot"}
    assert M.MOUTH_DOWN_OWN_TAKE is False and M.down_own_take(take) is False             # dark
    monkeypatch.setenv("HOUSE_MOUTH_DOWN_OWN_TAKE", "1")
    M = importlib.reload(M)
    assert M.down_own_take(take) is True
    for row in ({"pose_class": "down", "role": "loop"}, {"pose_class": "down", "role": "flourish"}, {"pose_class": "turn", "role": "oneshot"}, {"pose_class": "downturn", "role": "oneshot"}, {}, None):
        assert M.down_own_take(row) is False                       # a moving loop keeps the lift; the other stations have their own switch
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert "elif not self._pitch_folded and _down_clip and not down_own_take(self.lib.rows.get(self.key)):" in src
    assert 'if down_own_take(self.lib.rows.get(self.key)) and "%s/0" % PITCH_FOLD_TO in (pl.get("bins") or []):' in src and "self._pl_hit = station_lookup(pl, PITCH_FOLD_TO, vis, **_ctx)" in src      # the tile lookup read each frame row's pitch_bin: a down harvest take asks its own desk bin first


def test_the_down_take_falls_back_inside_its_desk_bank(monkeypatch):
    M = _mp(monkeypatch, own="1", row="1")
    pl = {"index": {"desk/0/TDN": "t.png", "desk/0/rest-open": "r.png", "forward/0/S/Z": "f.png"}}
    assert M.own_bank_fallback(pl, "S/Z", station="desk") == "t.png"        # the desk bank's neighbour, never the forward bank's own S/Z
    assert M.own_bank_fallback({"index": {"forward/0/TDN": "f.png"}}, "S/Z", station="desk") is None
