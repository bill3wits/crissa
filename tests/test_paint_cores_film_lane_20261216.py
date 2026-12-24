"""b30 HOUSE_PAINT_CORES_FILM_LANE (default OFF since 12-16: no gain on the bench, slower on his Wall; 1 = on): the Wall's film process gets its OWN planned core (the next one below the
Wall's and the player's: 13,29 on a 16-core chip), and every unit's CPUAffinity= and the cool half leave it out. His 12-16
rows after layer 6: the film shared 15,31 with the glass's screen thread and took ~34 ms while she spoke (7-17 ms before).
0 = the film shares the Wall's core (layer 6). Fake topology; no real pin."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import paint_cores as pc  # noqa: E402

CORES = [(i, i + 16) for i in range(16)]
PLAYER, WALL, FILM = {14, 30}, {15, 31}, {13, 29}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    pc._PLANS.clear()
    for f in list(pc._CLAIMS.values()):
        f.close()
    pc._CLAIMS.clear()
    pc._DONE.clear()
    monkeypatch.setattr(pc, "physical_cores", lambda root=None: CORES)
    monkeypatch.setattr(pc.sys, "platform", "linux")
    yield
    for f in list(pc._CLAIMS.values()):
        f.close()
    pc._CLAIMS.clear()
    pc._PLANS.clear()


def _env(tmp_path, **kw):
    return dict({"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path / "claims"),
                 "HOUSE_PAINT_CORES_FILM_LANE": "1"}, **kw)


def test_on_the_unit_text_leaves_out_all_three(tmp_path, monkeypatch):
    import crissa_service
    env = _env(tmp_path)
    assert pc.film_lane_on({"HOUSE_PAINT_CORES_FILM_LANE": "1"}) is True and pc.film_lane_on({"HOUSE_PAINT_CORES_FILM_LANE": "0"}) is False
    text = crissa_service.desk_unit_text("camera", ["/bin/true"], env, home=tmp_path)
    unit = {int(x) for x in next(ln for ln in text.splitlines() if ln.startswith("CPUAffinity=")).split("=", 1)[1].split()}
    assert unit == set(range(32)) - PLAYER - WALL - FILM
    pinned = []
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: pinned.append(set(cpus)))
    assert pc.pin_thread("film", log=None, env=env).startswith("cpus 13 29 (reserved 3 of 16")
    assert pc.pin_thread("wall", log=None, env=env).startswith("cpus 15 31")
    assert pinned == [FILM, WALL]
    assert sorted(p.name for p in (tmp_path / "claims").iterdir()) == ["core-13.lock", "core-15.lock"]


def test_asking_still_claims_nothing(tmp_path):
    env = _env(tmp_path)
    assert pc.rest_cpus(env) == set(range(32)) - PLAYER - WALL - FILM
    assert pc.state(env)["film"] == [13, 29] and pc.state(env)["reserved"] == 3
    assert not (tmp_path / "claims").exists() or not list((tmp_path / "claims").iterdir())


def test_switch_off_the_film_shares_the_walls_core_as_layer_6(tmp_path, monkeypatch):
    env = _env(tmp_path, HOUSE_PAINT_CORES_FILM_LANE="0")
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
    assert pc.rest_cpus(env) == set(range(32)) - PLAYER - WALL
    assert pc.pin_thread("film", log=None, env=env).startswith("cpus 15 31")


def test_under_twelve_cores_there_is_no_film_lane(tmp_path, monkeypatch):
    small = [(i, i + 8) for i in range(8)]
    monkeypatch.setattr(pc, "physical_cores", lambda root=None: small)
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
    env = _env(tmp_path)
    p = pc.plan(env)
    assert "film" not in p and p["reserved"] == 2
    assert pc.pin_thread("film", log=None, env=env).startswith("cpus 7 15")     # the Wall's core, as before


def test_the_cool_half_leaves_the_film_core_out(tmp_path, monkeypatch):
    groups = [tuple(range(0, 8)) + tuple(range(16, 24)), tuple(range(8, 16)) + tuple(range(24, 32))]
    monkeypatch.setattr(pc, "l3_cache_groups", lambda root=None: groups)
    monkeypatch.setattr(pc, "_l3_group_rank", lambda g, root: ("rank", 100.0 if 0 in g else 50.0))
    assert pc.cool_half_cpus(env=_env(tmp_path)) == set(range(8, 13)) | set(range(24, 29))


def test_a_bench_has_no_film_lane(tmp_path):
    p = pc.plan(_env(tmp_path, HOUSE_CONDUCTOR_ROLE="bench"))
    assert "film" not in p and p["wall"] is None


def test_the_film_child_asks_for_the_film_lane():
    src = (ROOT / "lib" / "wall_film_proc.py").read_text()
    assert 'paint_cores.pin_thread("film"' in src


def test_default_off_the_film_shares_the_walls_core_and_units_keep_two(tmp_path, monkeypatch):
    # 12-16: off by default, so a fresh kit boots as his Wall does (units 0-13,16-29 on a 16-core chip)
    import crissa_service
    env = {"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path / "claims")}
    assert pc.film_lane_on({}) is False and pc.film_lane_on(env) is False
    assert "film" not in pc.plan(env) and pc.plan(env)["reserved"] == 2
    text = crissa_service.desk_unit_text("camera", ["/bin/true"], env, home=tmp_path)
    unit = {int(x) for x in next(ln for ln in text.splitlines() if ln.startswith("CPUAffinity=")).split("=", 1)[1].split()}
    assert unit == set(range(32)) - PLAYER - WALL
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
    assert pc.pin_thread("film", log=None, env=env).startswith("cpus 15 31")
