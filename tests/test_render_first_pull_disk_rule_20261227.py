"""Build 31 (12-27, Render proof kit fault 1.7-5): a FIRST runner pull obeys the kit's 89 % disk rule like every later pull.
NO NETWORK, NO CARD: every git / uv step is a stand-in; the disk reading is a stand-in too."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import crissa_render_runner as rr  # noqa: E402
import test_render_runner_20261205 as base  # noqa: E402


GIB = 1 << 30
TOTAL = 1000 * GIB


def _disk(monkeypatch, used_pct_of_df, reserved=0.0):
    """A stand-in drive: df says `used_pct_of_df` % used; `reserved` is the share kept for root (not in free, not in used)."""
    import collections
    U = collections.namedtuple("U", "total used free")
    used = int(TOTAL * used_pct_of_df / 100)
    free = TOTAL - used - int(TOTAL * reserved)
    monkeypatch.setattr(rr.shutil, "disk_usage", lambda p: U(TOTAL, used, free))


def _pull(tmp_path, monkeypatch, pct, need=12, reserved=0.0):
    _disk(monkeypatch, pct, reserved)
    steps = base.Steps()
    got = rr.pull(base._home(tmp_path), runner=steps, p=base._pin(need_gb=need), env=base._env(tmp_path))
    return got, steps


def test_a_disk_df_shows_at_92_percent_is_refused_before_anything_is_fetched(tmp_path, monkeypatch):
    got, steps = _pull(tmp_path, monkeypatch, 92)
    assert not got["ok"] and "would be at about 93%" in got["why"] and "free room first" in got["why"], got
    assert steps.calls == [], "nothing may be fetched or built on a full disk"


def test_a_disk_just_under_the_gate_where_the_pulls_own_need_would_cross_it_is_refused(tmp_path, monkeypatch):
    # 88 % used + 12 GB of 1000 GB = 89.2 % after: the update rule refuses it, so does the first pull
    got, steps = _pull(tmp_path, monkeypatch, 88, need=12)
    assert not got["ok"] and "about 89%" in got["why"], got
    assert steps.calls == []


def test_a_disk_with_room_for_the_pull_goes(tmp_path, monkeypatch):
    got, steps = _pull(tmp_path, monkeypatch, 80, need=12)
    assert got["ok"], got
    assert any("clone" in c for c in steps.calls)


def test_blocks_kept_for_root_count_like_the_update_counts_them(tmp_path, monkeypatch):
    # df shows 92 % of the usable blocks, but 5 % of the drive is kept for root: used + free is 95 %, so (used + need) / (used + free) is ~97 %
    got, steps = _pull(tmp_path, monkeypatch, 90, need=12, reserved=0.05)
    assert not got["ok"] and steps.calls == []


def test_it_is_the_updates_own_formula():
    import crissa_update
    import collections
    U = collections.namedtuple("U", "total used free")
    used, free = 880 * GIB, 100 * GIB
    class S(crissa_update.Sys):
        def disk(self, path):
            return used, free
    after_update = int((used + 12 * GIB) * 100 / max(1, used + free))
    orig = crissa_update.Sys
    crissa_update.Sys = S
    try:
        assert rr.disk_after("/tmp", 12) == after_update == 91
    finally:
        crissa_update.Sys = orig


def test_the_kill_switch_puts_the_old_behaviour_back(tmp_path, monkeypatch):
    _disk(monkeypatch, 96)
    env = dict(base._env(tmp_path), CRISSA_RENDER_PULL_DISK_RULE="0")
    got = rr.pull(base._home(tmp_path), runner=base.Steps(), p=base._pin(), env=env)
    assert got["ok"], got


def test_the_limit_is_the_updates_own(tmp_path):
    import crissa_item_update as iu
    assert rr.DISK_LIMIT_PCT == iu.DISK_LIMIT_PCT == 89
