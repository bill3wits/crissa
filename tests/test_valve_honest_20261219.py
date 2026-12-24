"""(b30, 12-19) VALVE HONEST: the relief valve reads the drawing as it is under FULL FIRST (HOUSE_FLASHHEAD_VALVE_HONEST, default 1; 0 = exactly before).

THE FAULT (his live test 12-19 10:48-11:05, the service log + house-speak-lines.jsonl): the full decoder at 448 took 1.1-1.25 s for each 1.12 s chunk, yet 29 of the valve's
decisions said 'rho 0.86: the drawing keeps up, no pause'. Two stale premises in the valve's own numbers: (1) a chunk was read against the quiet time of the TOP size (512: full 1.22 s)
though it was drawn at 448 (full 0.91 s), so 1.14 s read as quiet; (2) valve_catchup forecast every piece on the LIGHT decoder's quiet rate (0.857) because the service 'goes light
when it loses'; FULL FIRST turned that route off. So 'loaded' was never true and the pause trigger (flag, breath, chain of up to three clips) was never asked.
Fixtures = the draw times of three of his pieces (decoder, size, seconds; no text). Pure: no port, no card, nothing aloud."""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import relief_valve as rv  # noqa: E402

_f = importlib.util.spec_from_file_location("fh_service_valve_honest", ROOT / "scripts" / "flashhead-service.py")
FS = importlib.util.module_from_spec(_f)
_f.loader.exec_module(FS)

CHUNK = 28 / 25.0
L, F = "light", "full"
# (decoder, draw seconds) per chunk, all at 448, from ~/.crissa/logs/flashhead.log chunk_done rows of 12-19 (lines r90834-8-p2, -12-p4, -23-p9)
PIECES = {
    "8-p2": [(L, .946), (L, .846), (F, 1.183), (F, 1.265), (F, 1.22), (F, 1.207), (F, 1.145), (F, 1.087), (F, 1.163), (F, 1.11), (F, 1.127), (F, 1.115)],
    "12-p4": [(L, .816), (L, .8), (F, 1.159), (F, 1.218), (F, 1.217), (F, 1.217), (F, 1.117), (F, 1.125), (F, 1.138), (F, 1.147), (F, 1.148), (F, 1.113)],
    "23-p9": [(L, .878), (L, .887), (F, 1.204), (F, 1.25), (F, 1.232), (F, 1.241), (F, 1.232), (F, 1.208)],
}
SERVICE = {"busy_reqs": 0, "busy_until_heard": True, "decoder_start": "full", "light_fallback": True,
           "light_head_ahead_s": 1.6, "light_head_chunks": 2, "size": 512, "tiny_lead_in_full": 3}
ENV = {"HOUSE_FLASHHEAD_LIGHT_LOSING": "1", "HOUSE_FLASHHEAD_REPLY_LIGHT": "1", "HOUSE_FLASHHEAD_SIZED_HOLD_QUIET": "1", "HOUSE_RELIEF_VALVE": "1",
       "HOUSE_FLASHHEAD_BUSY_URL": "http://127.0.0.1:9/v1/loads",
       "HOUSE_FLASHHEAD_FAST_VAE": "0"}                      # (12-22) these fixtures are the STOCK decoder's quiet times; the fast table: test_flashhead_quiet_dials_fast_20261222
POOL = {"v2-pause-fist": 3.2, "v2-pause-sip-quick": 2.9, "v2-stall-sip": 3.6, "v2-stall-glance": 3.1, "v2-pause-tea": 4.0}      # five time-buying clips (lengths as the library's)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def hub_for(tmp_path, monkeypatch, piece, honest=True, size=448, **env):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    (tmp_path / "svc.json").write_text(json.dumps(SERVICE))
    e = dict(ENV, **env)
    e["HOUSE_FLASHHEAD_VALVE_HONEST"] = "1" if honest else "0"
    cfg = FS.load_config(str(tmp_path / "svc.json"), env=e)
    hub = FS.Hub(25.0, 28, int(cfg["size"]), None, cfg, clock=Clock(1000.0), anchors=[])
    hub.ready = True
    a = np.full(24000 * 45, 3000, "<i2")
    import base64
    hub.feed({"line": "r9-0-p3", "unscheduled": True, "sr": 24000, "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    hub.draw_s = [d for _, d in piece]
    hub._valve_decs = [x for x, _ in piece]
    hub._valve_sizes = [size] * len(piece)
    hub.draw_at = 999.0
    return hub


def valve(hub):
    return hub.line_state("r9-0-p3")["valve"]


@pytest.mark.parametrize("name", sorted(PIECES))
def test_before_the_valve_called_a_slow_card_quiet(name, tmp_path, monkeypatch):
    v = valve(hub_for(tmp_path, monkeypatch, PIECES[name], honest=False))
    assert v["dec"] == "light" and v["rho_quiet"] == pytest.approx(0.96 / 1.12, abs=1e-3)
    assert not rv.loaded_now(v["rho_quiet"], v["recent_rho"])                    # the fault: 1.1-1.25 s per 1.12 s is 'quiet'


@pytest.mark.parametrize("name", sorted(PIECES))
def test_after_the_valve_sees_the_load_and_asks_for_a_breath(name, tmp_path, monkeypatch):
    v = valve(hub_for(tmp_path, monkeypatch, PIECES[name]))
    assert v["dec"] == "full" and v["size"] == 448 and v["rho_quiet"] == pytest.approx(0.91 / 1.12, abs=1e-3)
    assert rv.loaded_now(v["rho_quiet"], v["recent_rho"])
    rho, _ = rv.forecast_rho(v["rho_quiet"], v["recent_rho"])
    assert rho > 1.0
    d = rv.decide_trigger({"on": True, "flag": True, "slow": True}, 0.5, rho, at="period", cap_bank_s=9.0, piece_s=8.0,
                          env={"HOUSE_RELIEF_VALVE_TRIGGER_OPEN": "1"})
    assert d["act"] in ("hold", "loop") and d["hold_s"] > 0.5                     # a breath at the sentence end, not 'none'


def test_a_quiet_card_is_still_quiet_after(tmp_path, monkeypatch):
    quiet = [(L, .70), (L, .71), (F, .91), (F, .90), (F, .92), (F, .91)]          # 448's own quiet times
    v = valve(hub_for(tmp_path, monkeypatch, quiet))
    assert not rv.loaded_now(v["rho_quiet"], v["recent_rho"])
    assert rv.decide_trigger({"on": True, "flag": False, "slow": False}, 0.5, 0.81, at="period", cap_bank_s=9.0, piece_s=8.0,
                             env={"HOUSE_RELIEF_VALVE_TRIGGER_OPEN": "1"})["act"] == "none"


def test_each_chunk_is_read_against_the_size_it_was_drawn_at(tmp_path, monkeypatch):
    hub = hub_for(tmp_path, monkeypatch, [(F, 1.0)] * 4, size=384)
    assert hub._valve_quiet_s("full", 384) == pytest.approx(0.64) and hub._valve_quiet_s("full", 448) == pytest.approx(0.91)
    assert valve(hub)["recent_rho"][-1] == pytest.approx(1.0 / 1.12, abs=1e-3)    # normalised on its own size, forecast at that size
    off = hub_for(tmp_path, monkeypatch, [(F, 1.0)] * 4, honest=False, size=384)
    assert off._valve_quiet_s("full", 384) == pytest.approx(1.22)                 # off = today: the top size's table


def test_switch_off_is_today(tmp_path, monkeypatch):
    off = valve(hub_for(tmp_path, monkeypatch, PIECES["8-p2"], honest=False))
    assert off["size"] == 512 and off["dec_now"] == "full" and off["dec"] == "light"
    assert FS.DEFAULTS["valve_honest"] is True and FS.ENV_KEYS["valve_honest"] == "HOUSE_FLASHHEAD_VALVE_HONEST"
    cfg = FS.load_config(str(tmp_path / "svc.json"), env={"HOUSE_FLASHHEAD_FULL_FIRST": "0"})
    h = FS.Hub(25.0, 28, 512, None, cfg, clock=Clock(1.0), anchors=[])
    assert h._honest() is False                                                   # no FULL FIRST: the valve is as it was


def _sim(piece_s_list, rho, decide):
    """A reply of sentences at one measured rate: the bank in seconds of pictures; a breath of h s adds h / rho; a piece of L s costs L (1 - 1/rho) of it.
    Returns (breaths, chain lengths, longest hold, worst bank, late seconds)."""
    bank, late, breaths, chains, worst, maxh = 0.5, 0.0, 0, [], 0.5, 0.0
    last = ""
    for ps in piece_s_list:
        d = decide(bank, ps)
        h = float(d.get("hold_s") or 0.0) if d["act"] in ("hold", "loop") else 0.0
        if h > 0:
            plan = rv.plan_breath_chain(h, POOL, last=last, rng=random.Random(int(ps * 10)), loop_max=1.5, lead_s=0.3, round_up_min_s=3.5, nearest=True)
            h = max(h, plan["chain_s"]) if plan["chain"] else h
            last = plan["chain"][-1] if plan["chain"] else last
            chains.append(len(plan["chain"]))
            breaths += 1
            maxh = max(maxh, h)
            bank = min(bank + h / rho, 9.0)
        bank -= ps * (1.0 - 1.0 / rho)
        worst = min(worst, bank)
        if bank < 0:
            late += -bank
            bank = 0.0
    return breaths, chains, maxh, worst, late


@pytest.mark.parametrize("name,rho", [("8-p2", 1.0), ("12-p4", 1.03), ("23-p9", 1.1)])
def test_replay_before_late_pictures_after_breaths_at_sentence_ends(name, rho, tmp_path, monkeypatch):
    sentences = [6.0, 7.5, 5.0, 9.0, 6.5, 8.0, 7.0, 5.5]                          # a reply's sentence lengths (s of speech)
    env = {"HOUSE_RELIEF_VALVE_TRIGGER_OPEN": "1"}

    def before(bank, ps):
        return {"act": "none"}                                                      # what 29 of 55 decisions said

    def after(bank, ps):
        hub = hub_for(tmp_path, monkeypatch, PIECES[name])
        v = valve(hub)
        r, _ = rv.forecast_rho(v["rho_quiet"], v["recent_rho"])
        return rv.decide_trigger({"on": True, "flag": True, "slow": True}, bank, r, at="period", cap_bank_s=9.0, piece_s=ps, env=env)

    rb = _sim(sentences, rho, before)
    ra = _sim(sentences, rho, after)
    assert rb[0] == 0 and rb[4] > 0.0 or rho <= 1.0                                 # before: no breath, pictures run late
    if rho > 1.0:
        assert ra[0] >= 1 and all(0 <= n <= 3 for n in ra[1])                      # after: breaths taken, each a chain of at most three clips
        assert ra[3] >= -rv.max_s() and ra[4] <= rb[4]                             # never later than before
    assert ra[2] <= rv.max_s() + 2.0                                               # MAX_S still binds (a whole last clip may round a breath up)
