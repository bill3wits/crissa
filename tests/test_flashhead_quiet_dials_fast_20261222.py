"""(b30, 12-22) the valve's quiet-time dials follow the fast decoder.

THE FAULT (his Wall 12-22 10:56:06, 'dang went to tiles', flashhead.log `declined ... r52894-3-p6`): the fast full decoder draws 512 at 1.088 s per 1.12 s piece, but the valve and the
sized hold still read the STOCK decoder's quiet time (1.22 s): rho 1.09 'cannot keep up', a pause clip sized, refused by the worth rule by a hair -> the tiles painted a piece the drawing
held in real time. The dials now come from ONE reader, quiet_dial(). Pure: no port, no card, nothing aloud.
The Hub only supplies the valve's fields (_valve_fields, read through line_state); the decision itself is relief_valve.decide() called by scripts/house-speak.py:4908 on those fields. That
function is not importable here, so the fault test replays its call (same forecast_rho + decide arguments) on the Hub's own fields."""
from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import relief_valve as rv  # noqa: E402

_f = importlib.util.spec_from_file_location("fh_service_quiet_dials_fast", ROOT / "scripts" / "flashhead-service.py")
FS = importlib.util.module_from_spec(_f)
_f.loader.exec_module(FS)

FAST = {("full", 512): 1.09, ("light", 512): 0.95, ("full", 448): 0.78, ("light", 448): 0.60}
STOCK = {("full", 512): 1.22, ("light", 512): 0.96, ("full", 448): 0.91, ("light", 448): 0.70}
SERVICE = {"busy_reqs": 0, "busy_until_heard": True, "decoder_start": "full", "light_fallback": True,
           "light_head_ahead_s": 1.6, "light_head_chunks": 2, "size": 512, "tiny_lead_in_full": 3}
ENV = {"HOUSE_FLASHHEAD_LIGHT_LOSING": "1", "HOUSE_FLASHHEAD_REPLY_LIGHT": "1", "HOUSE_FLASHHEAD_SIZED_HOLD_QUIET": "1", "HOUSE_RELIEF_VALVE": "1",
       "HOUSE_FLASHHEAD_BUSY_URL": "http://127.0.0.1:9/v1/loads"}


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def make_hub(tmp_path, monkeypatch, fast=True, rows=None, **extra):
    said = rows if rows is not None else []
    monkeypatch.setattr(FS, "say", lambda ev, **k: said.append((ev, k)))
    (tmp_path / "svc.json").write_text(json.dumps(dict(SERVICE, **extra)))
    e = dict(ENV, HOUSE_FLASHHEAD_FAST_VAE="1" if fast else "0")
    cfg = FS.load_config(str(tmp_path / "svc.json"), env=e)
    hub = FS.Hub(25.0, 28, int(cfg["size"]), None, cfg, clock=Clock(1000.0), anchors=[])
    hub.ready = True
    return hub


def test_quiet_dial_reader():
    cfg = dict(FS.DEFAULTS)
    for (dec, size), v in FAST.items():
        assert FS.quiet_dial(cfg, dec, size, True) == pytest.approx(v)
    for (dec, size), v in STOCK.items():
        assert FS.quiet_dial(cfg, dec, size, False) == pytest.approx(v)
    assert FS.quiet_dial(cfg, "full", 384, True) == pytest.approx(0.64) == pytest.approx(FS.quiet_dial(cfg, "full", 384, False))
    assert FS.quiet_dial(cfg, "light", 384, True) == pytest.approx(0.49)
    assert FS.quiet_dial(cfg, "full", 640, True) is None
    for fast in (True, False):                                           # a hand-set stock key wins either way
        assert FS.quiet_dial(dict(cfg, sized_hold_quiet_s_full_512=1.5), "full", 512, fast) == 1.5
        assert FS.quiet_dial(dict(cfg, sized_hold_quiet_s_full_512=0), "full", 512, fast) is None      # 0 = no dial (test_flashhead_held_start pins it)


def test_hub_reads_the_table_of_the_decoder_in_use(tmp_path, monkeypatch):
    hub = make_hub(tmp_path, monkeypatch, fast=True)
    assert hub.fast_dials and hub.sized_hold_quiet_by == {"full": 1.09, "light": 0.95}
    hub = make_hub(tmp_path, monkeypatch, fast=False)
    assert not hub.fast_dials and hub.sized_hold_quiet_by == {"full": 1.22, "light": 0.96}


def test_valve_quiet_s_for_another_size_follows_the_table(tmp_path, monkeypatch):
    fast = make_hub(tmp_path, monkeypatch, fast=True)
    assert fast._honest() and fast._valve_quiet_s("full", 448) == pytest.approx(0.78)
    assert fast._valve_quiet_s("light", 448) == pytest.approx(0.60)
    assert fast._valve_quiet_s("full", 384) == pytest.approx(0.64)       # 384 not measured: the stock dial
    assert fast._valve_quiet_s("full") == pytest.approx(1.09)
    stock = make_hub(tmp_path, monkeypatch, fast=False)
    assert stock._valve_quiet_s("full", 448) == pytest.approx(0.91) and stock._valve_quiet_s("full") == pytest.approx(1.22)


def test_hand_set_dial_wins_in_the_hub(tmp_path, monkeypatch):
    hub = make_hub(tmp_path, monkeypatch, fast=True, sized_hold_quiet_s_full_512=1.4, sized_hold_quiet_s_full_448=0.99)
    assert hub.sized_hold_quiet_by["full"] == 1.4 and hub._valve_quiet_s("full", 448) == pytest.approx(0.99)


def test_set_fast_dials_false_gives_stock_and_one_row(tmp_path, monkeypatch):
    rows = []
    hub = make_hub(tmp_path, monkeypatch, fast=True, rows=rows)
    hub.set_fast_dials(False)
    hub.set_fast_dials(False)
    assert hub.sized_hold_quiet_by == {"full": 1.22, "light": 0.96} and hub._valve_quiet_s("full", 448) == pytest.approx(0.91)
    qd = [k for ev, k in rows if ev == "quiet_dials"]
    assert len(qd) == 1 and qd[0]["table"] == "stock" and qd[0]["full_512"] == 1.22 and qd[0]["light_448"] == 0.70


def test_ready_row_dials(tmp_path, monkeypatch):
    row = make_hub(tmp_path, monkeypatch, fast=True).quiet_dials_row()
    assert row == {"full_512": 1.09, "light_512": 0.95, "full_448": 0.78, "light_448": 0.60, "table": "fast"}
    assert make_hub(tmp_path, monkeypatch, fast=False).quiet_dials_row()["table"] == "stock"


class _Drawer:
    def __init__(self, fast_vae, guard):
        self.fast_vae, self._fast_vae_guard = fast_vae, guard


def test_a_drawer_that_fell_back_tells_the_hub(tmp_path, monkeypatch):
    hub = make_hub(tmp_path, monkeypatch, fast=True)
    FS._tell_hub_dials(hub, _Drawer(True, object()))
    assert hub.fast_dials
    FS._tell_hub_dials(hub, _Drawer(False, None))
    assert not hub.fast_dials and hub.sized_hold_quiet_by["full"] == 1.22


def _decision(hub, piece_s=27.8, bank=0.0):
    """The valve as house-speak calls it (scripts/house-speak.py:4908): the Hub's fields at the piece's open, then forecast_rho and decide."""
    a = np.full(24000 * 30, 3000, "<i2")
    hub.feed({"line": "r52894-3-p6", "unscheduled": True, "sr": 24000, "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    vs = hub.line_state("r52894-3-p6")["valve"]
    rho, _ = rv.forecast_rho(float(vs["rho_quiet"]), vs.get("recent_rho"))
    cap = max(0.0, float(vs.get("cap_bank_s") or 10.0) - (28 / 25.0) * 0.5)
    pts = [{"t": 0.0, "kind": "period"}, {"t": piece_s, "kind": "period"}]
    d = rv.decide(pts, bank, rho, known=False, cap_bank_s=cap, piece_s=piece_s, loaded=rv.loaded_now(float(vs["rho_quiet"]), vs.get("recent_rho")))
    return vs, rho, d


def test_the_fault_a_27s_piece_at_512_on_a_free_card(tmp_path, monkeypatch):
    vs, rho, d = _decision(make_hub(tmp_path, monkeypatch, fast=False))
    assert vs["size"] == 512 and vs["quiet_s"] == pytest.approx(1.22) and rho > 1.0
    assert d["act"] == "tiles" and d["rule"] == "buys"                   # the 12-22 row: a pause sized, the worth rule refuses it, the tiles paint the piece
    vs, rho, d = _decision(make_hub(tmp_path, monkeypatch, fast=True))
    assert vs["quiet_s"] == pytest.approx(1.09) and rho < 1.0
    assert d["act"] == "none"                                            # no pause, no tiles: the drawing keeps up
