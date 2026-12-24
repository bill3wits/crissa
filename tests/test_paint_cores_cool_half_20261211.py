"""Tests for portable cool-half L3 group detection in lib/paint_cores.py (build 29, part B1 / B-a)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import paint_cores  # noqa: E402


def _make_fake_sysfs(
    base: Path,
    cores: list[tuple[int, ...]],
    l3_groups: list[str],
    *,
    prefcore: dict[int, int] | None = None,
    max_freq: dict[int, int] | None = None,
) -> Path:
    """Create a synthetic /sys/devices/system/cpu tree with topology, L3 shared_cpu_list, and cpufreq metrics."""
    cpu_to_l3: dict[int, str] = {}
    for g in l3_groups:
        for c in paint_cores._parse_list(g):
            cpu_to_l3[c] = g
    for core in cores:
        sib = ",".join(str(c) for c in core)
        for c in core:
            topo = base / f"cpu{c}" / "topology"
            topo.mkdir(parents=True, exist_ok=True)
            (topo / "thread_siblings_list").write_text(sib + "\n", encoding="utf-8")
            if c in cpu_to_l3:
                c3 = base / f"cpu{c}" / "cache" / "index3"
                c3.mkdir(parents=True, exist_ok=True)
                (c3 / "shared_cpu_list").write_text(cpu_to_l3[c] + "\n", encoding="utf-8")
            cf = base / f"cpu{c}" / "cpufreq"
            if prefcore and c in prefcore:
                cf.mkdir(parents=True, exist_ok=True)
                (cf / "amd_pstate_prefcore_ranking").write_text(f"{prefcore[c]}\n", encoding="utf-8")
            if max_freq and c in max_freq:
                cf.mkdir(parents=True, exist_ok=True)
                (cf / "cpuinfo_max_freq").write_text(f"{max_freq[c]}\n", encoding="utf-8")
    return base


def test_dual_ccd_ranks_by_prefcore_and_excludes_reserved_paint_cores(tmp_path):
    cores = [(i, i + 16) for i in range(16)]
    pref = {c: (220 if (c % 16) < 8 else 170) for c in range(32)}
    freq = {c: 5750000 for c in range(32)}  # tied max_freq; prefcore breaks it
    sysfs = _make_fake_sysfs(tmp_path, cores, ["0-7,16-23", "8-15,24-31"], prefcore=pref, max_freq=freq)
    got = paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0",
                                          "HOUSE_PAINT_CORES_FILM_LANE": "0"}, root=sysfs)
    assert got == {8, 9, 10, 11, 12, 13, 24, 25, 26, 27, 28, 29}
    # (b30, HOUSE_PAINT_CORES_FILM_LANE=1; off by default since 12-16) the film lane's core (13, 29) is left out too
    assert paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0"}, root=sysfs) == {
        8, 9, 10, 11, 12, 13, 24, 25, 26, 27, 28, 29}
    got = paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0",
                                          "HOUSE_PAINT_CORES_FILM_LANE": "1"}, root=sysfs)
    assert got == {8, 9, 10, 11, 12, 24, 25, 26, 27, 28}


def test_picks_group_zero_when_group_zero_has_lower_prefcore(tmp_path):
    """Proves B-a does NOT hardcode the last L3 group: it picks whichever group ranks lower."""
    cores = [(i, i + 16) for i in range(16)]
    pref = {c: (160 if (c % 16) < 8 else 230) for c in range(32)}
    sysfs = _make_fake_sysfs(tmp_path, cores, ["0-7,16-23", "8-15,24-31"], prefcore=pref)
    got = paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"}, root=sysfs)
    assert got == {0, 1, 2, 3, 4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23}


def test_falls_back_to_cpuinfo_max_freq_when_prefcore_absent(tmp_path):
    cores = [(i, i + 16) for i in range(16)]
    freq = {c: (5700000 if (c % 16) < 8 else 5100000) for c in range(32)}
    sysfs = _make_fake_sysfs(tmp_path, cores, ["0-7,16-23", "8-15,24-31"], max_freq=freq)
    got = paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"}, root=sysfs)
    assert got == {8, 9, 10, 11, 12, 13, 24, 25, 26, 27, 28, 29}


def test_tied_groups_or_missing_cpufreq_pins_nothing(tmp_path):
    cores = [(i, i + 16) for i in range(16)]
    # Tied max_freq, no prefcore -> None
    tied = _make_fake_sysfs(tmp_path / "tied", cores, ["0-7,16-23", "8-15,24-31"],
                            max_freq={c: 5500000 for c in range(32)})
    assert paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"}, root=tied) is None

    # No cpufreq metrics at all -> None
    none_cf = _make_fake_sysfs(tmp_path / "nocf", cores, ["0-7,16-23", "8-15,24-31"])
    assert paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"}, root=none_cf) is None


def test_single_ccd_and_no_l3_sysfs_pin_nothing(tmp_path):
    cores8 = [(i, i + 8) for i in range(8)]
    s1 = _make_fake_sysfs(tmp_path / "s1", cores8, ["0-15"], prefcore={c: 200 for c in range(16)})
    assert paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto"}, root=s1) is None

    cores4 = [(i, i + 4) for i in range(4)]
    s2 = _make_fake_sysfs(tmp_path / "s2", cores4, [])
    assert paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto"}, root=s2) is None


def test_tiny_dual_group_below_min_cores_pins_nothing(tmp_path):
    cores = [(0, 4), (1, 5), (2, 6), (3, 7)]
    pref = {0: 220, 4: 220, 1: 220, 5: 220, 2: 160, 6: 160, 3: 160, 7: 160}
    sysfs = _make_fake_sysfs(tmp_path, cores, ["0-1,4-5", "2-3,6-7"], prefcore=pref)
    assert paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "2", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"}, root=sysfs) is None


def test_live_host_l3_groups_and_cool_half_consistent():
    groups = paint_cores.l3_cache_groups()
    got = paint_cores.cool_half_cpus(env={"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"})
    if got is not None:
        assert len(groups) >= 2 and len(got) >= 2
        assert any(got.issubset(set(g)) for g in groups)
