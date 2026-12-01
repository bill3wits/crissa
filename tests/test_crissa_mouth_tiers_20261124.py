"""Which mouth the machine runs (lib/crissa_mouth_tiers, 2026-11-24, slice 1): the drawn head when the card has room,
his tiles below it; a kill by env and a tier named by hand. Facts are given, never probed: no card is touched."""
from __future__ import annotations

import json

import crissa_mouth_tiers as MT


def _facts(free_gb=None, total_gb=96.0, os_name="linux"):
    gpu = {"kind": "none"} if free_gb is None else {"kind": "cuda", "name": "Test card", "total_gb": total_gb,
                                                    "free_gb": free_gb, "count": 1}
    return {"os": os_name, "arch": "x86_64", "cpu_cores": 16, "ram_gb": 64.0, "gpu": gpu,
            "language": {"code": "en"}}


def _tab(tmp_path):
    return MT.table(home=tmp_path)            # the shipped file, no state-home copy


def test_a_card_with_room_gets_the_drawn_head(tmp_path):
    r = MT.pick(_facts(free_gb=40.0), tab=_tab(tmp_path), env={})
    assert r["tier"] == "flashhead" and r["conductor"] == "flashhead" and r["named_by"] == "probe"
    assert r["settings"]["size"] == 448 and r["settings"]["steps"] == 4
    assert r["settings"]["cfg"] == 2.0 and r["settings"]["cfg_passes"] == 2
    assert r["settings"]["new_pictures_per_chunk"] == 28 and r["settings"]["fps"] == 25


def test_a_full_card_gets_his_tiles_and_says_why(tmp_path):
    r = MT.pick(_facts(free_gb=8.0), tab=_tab(tmp_path), env={})
    assert r["tier"] == "tiles" and r["conductor"] == "off"
    assert "15 GB of free GPU memory" in " ".join(r["passed_over"]["flashhead"])
    assert "flashhead" in r["why"]


def test_exactly_fifteen_free_is_enough(tmp_path):
    # 14 + 1 with the small decoder (measured peak 13.3 GB at size 448; 2026-11-24)
    assert MT.pick(_facts(free_gb=15.0), tab=_tab(tmp_path), env={})["tier"] == "flashhead"
    assert MT.pick(_facts(free_gb=14.9), tab=_tab(tmp_path), env={})["tier"] == "tiles"


def test_no_nvidia_card_or_a_mac_gets_his_tiles(tmp_path):
    assert MT.pick(_facts(), tab=_tab(tmp_path), env={})["tier"] == "tiles"
    mac = _facts(os_name="darwin")
    mac["gpu"] = {"kind": "mps", "name": "Apple", "unified_gb": 64}
    r = MT.pick(mac, tab=_tab(tmp_path), env={})
    assert r["tier"] == "tiles" and "NVIDIA" in " ".join(r["passed_over"]["flashhead"])


def test_the_kill(tmp_path):
    r = MT.pick(_facts(free_gb=40.0), tab=_tab(tmp_path), env={MT.ENV_KEY: "off"})
    assert r["tier"] == "tiles" and r["conductor"] == "off" and r["named_by"] == "off"
    assert "switched off" in r["why"]


def test_named_by_hand_is_used_and_keeps_the_reasons(tmp_path):
    r = MT.pick(_facts(free_gb=4.0), tab=_tab(tmp_path), env={MT.ENV_KEY: "flashhead"})
    assert r["tier"] == "flashhead" and r["named_by"] == "hand"
    assert "falls short" in r["why"] and "tiles paint" in r["why"]
    r = MT.pick(_facts(free_gb=40.0), tab=_tab(tmp_path), env={MT.ENV_KEY: "tiles"})
    assert r["tier"] == "tiles" and r["named_by"] == "hand"


def test_an_unknown_name_leaves_it_to_the_probe(tmp_path):
    r = MT.pick(_facts(free_gb=40.0), tab=_tab(tmp_path), env={MT.ENV_KEY: "flashheed"})
    assert r["tier"] == "flashhead" and r["named_by"] == "probe"
    assert "names no mouth tier" in r["why"]


def test_a_state_home_copy_wins_key_by_key_and_tiles_stay_the_floor(tmp_path):
    (tmp_path / "crissa-mouth-tiers.json").write_text(json.dumps(
        {"order": ["flashhead"], "tiers": {"flashhead": {"needs": {"gpu_free_gb": 30}}}}))
    tab = MT.table(home=tmp_path)
    assert tab["order"] == ["flashhead", "tiles"]
    assert tab["tiers"]["flashhead"]["needs"] == {"gpu": "cuda", "gpu_free_gb": 30, "os": ["linux"]}
    assert MT.pick(_facts(free_gb=20.0), tab=tab, env={})["tier"] == "tiles"


def test_the_shipped_file_matches_the_codes_copy():
    shipped = json.loads(MT.CONFIG.read_text(encoding="utf-8"))
    assert shipped["order"] == MT.DEFAULT_ORDER
    assert shipped["tiers"] == MT.DEFAULT_TIERS


def test_choose_probes_once(tmp_path):
    calls = []

    def probe():
        calls.append(1)
        return _facts(free_gb=40.0)

    assert MT.choose(env={}, probe=probe, tab=_tab(tmp_path))["tier"] == "flashhead"
    assert calls == [1]


# ---- G6: the FULL tier (the full decoder at 448 on the faster base), picked only by a timed test on this machine -----------

def test_full_is_passed_over_until_a_timed_test_says_this_machine_draws_in_time(tmp_path):
    f = _facts(free_gb=40.0)
    r = MT.pick(f, tab=_tab(tmp_path), env={})
    assert r["tier"] == "flashhead" and "timed test" in " ".join(r["passed_over"]["flashhead-full"])     # today's pick
    f["flashhead_full_chunk_s"] = 0.85                                     # this card, measured 2026-11-24
    r = MT.pick(f, tab=_tab(tmp_path), env={})
    assert r["tier"] == "flashhead-full" and r["conductor"] == "flashhead" and r["settings"]["decoder"] == "full"
    f["flashhead_full_chunk_s"] = 1.02                                     # a slower card: no margin
    r = MT.pick(f, tab=_tab(tmp_path), env={})
    assert r["tier"] == "flashhead" and "needs 0.95 s or less" in " ".join(r["passed_over"]["flashhead-full"])


def test_the_tier_budgets_are_settings_not_typed_in_code():
    full = MT.table()["tiers"]["flashhead-full"]
    assert full["needs"]["timed_chunk_s_max"] == 0.95 and full["needs"]["gpu_free_gb"] == 12
    assert full["settings"]["measured_20261124"]["card_gb"] == 10.9
