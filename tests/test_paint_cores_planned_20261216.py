"""b30, the foreman's ruling on his 12-16 fault (the glass's pinned pair 8,24 was shared with every other unit): the paint lanes
pin to exactly the cores every unit's CPUAffinity= leaves out. Asking claims nothing; a pin claims only its lane's planned core;
the Wall's film process shares the Wall's core. HOUSE_PAINT_CORES_PLANNED, default on; 0 = as before."""
from __future__ import annotations

import fcntl
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import paint_cores as pc  # noqa: E402

CORES = [(i, i + 16) for i in range(16)]          # his 9950X: 16 physical cores, CPU c and c+16 on core c
PLAYER, WALL = {14, 30}, {15, 31}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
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
    # these cases are the two-lane layout (layer 6); the film lane's own cases: test_paint_cores_film_lane_20261216.py
    return dict({"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path / "claims"),
                 "HOUSE_PAINT_CORES_FILM_LANE": "0"}, **kw)


def _cpus(line):
    return {int(x) for x in line.split("=", 1)[1].split()}


def test_asking_claims_nothing(tmp_path):
    env = _env(tmp_path)
    assert pc.rest_cpus(env) == set(range(32)) - PLAYER - WALL
    pc.unit_line("asr", env)
    pc.state(env)
    assert not (tmp_path / "claims").exists() or not list((tmp_path / "claims").iterdir())
    assert not pc._CLAIMS


def test_the_unit_text_leaves_out_exactly_the_cores_the_lanes_pin_to(tmp_path, monkeypatch):
    import crissa_service
    env = _env(tmp_path)
    text = crissa_service.desk_unit_text("camera", ["/bin/true"], env, home=tmp_path)
    line = next(ln for ln in text.splitlines() if ln.startswith("CPUAffinity="))
    unit = _cpus(line)
    pinned = []
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: pinned.append(set(cpus)))
    assert pc.pin_thread("player", log=None, env=env).startswith("cpus 14 30")
    assert pc.pin_thread("wall", log=None, env=env).startswith("cpus 15 31")
    assert pinned == [PLAYER, WALL]
    assert unit.isdisjoint(PLAYER | WALL) and unit | PLAYER | WALL == set(range(32))


def test_a_pin_claims_only_its_own_lane(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
    pc.pin_thread("wall", log=None, env=_env(tmp_path))
    assert sorted(p.name for p in (tmp_path / "claims").iterdir()) == ["core-15.lock"]


def _held_elsewhere(path: Path, pid: int):
    """A lock another process holds: an fd opened apart from paint_cores' own (flock locks are per open file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    f.seek(0)
    f.truncate()
    f.write("%d 15 31\n" % pid)
    f.flush()
    return f


def test_the_walls_film_process_shares_its_parents_core(tmp_path, monkeypatch):
    holder = _held_elsewhere(tmp_path / "claims" / "core-15.lock", 4242)
    try:
        monkeypatch.setattr(os, "getppid", lambda: 4242)
        monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
        msg = pc.pin_thread("wall", log=None, env=_env(tmp_path))
        assert msg.startswith("cpus 15 31") and "held elsewhere" not in msg
    finally:
        holder.close()


def test_a_planned_core_held_by_a_stranger_falls_back_and_says_so(tmp_path, monkeypatch):
    holder = _held_elsewhere(tmp_path / "claims" / "core-15.lock", 999999)
    try:
        monkeypatch.setattr(os, "getppid", lambda: 1)
        monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
        msg = pc.pin_thread("wall", log=None, env=_env(tmp_path))
        assert msg.startswith("cpus 13 29") and "planned cpus 15 31 are held elsewhere" in msg
    finally:
        holder.close()


def test_the_cool_half_question_claims_nothing_and_leaves_the_paint_cores_out(tmp_path, monkeypatch):
    groups = [tuple(range(0, 8)) + tuple(range(16, 24)), tuple(range(8, 16)) + tuple(range(24, 32))]
    monkeypatch.setattr(pc, "l3_cache_groups", lambda root=None: groups)
    monkeypatch.setattr(pc, "_l3_group_rank", lambda g, root: ("rank", 100.0 if 0 in g else 50.0))
    got = pc.cool_half_cpus(env=_env(tmp_path))
    assert got == set(range(8, 14)) | set(range(24, 30))
    assert not pc._CLAIMS


def test_the_switch_off_is_as_before(tmp_path):
    env = _env(tmp_path, HOUSE_PAINT_CORES_PLANNED="0")
    pc.rest_cpus(env)                                  # before: asking claimed the player's and the Wall's cores
    assert sorted(p.name for p in (tmp_path / "claims").iterdir()) == ["core-14.lock", "core-15.lock"]


def test_a_bench_is_unchanged(tmp_path):
    p = pc.plan(_env(tmp_path, HOUSE_CONDUCTOR_ROLE="bench"))
    assert p["wall"] is None and p["player"].isdisjoint(PLAYER | WALL)
