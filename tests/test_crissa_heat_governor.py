"""The heat governor on a fake sysfs tree (build 30, 2026-12-16). Pure: nothing real is read or written."""
import importlib.util
import json
import os
import signal
import threading
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "scripts" / "crissa-heat-governor.py"
spec = importlib.util.spec_from_file_location("heatgov", SRC)
hg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hg)


def w(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(text))


def build(tmp, ncpu=8, l3=("0-3", "4-7"), maxk=5700000, cur=5700000):
    for c in range(ncpu):
        d = tmp / ("devices/system/cpu/cpu%d" % c)
        w(d / "cpufreq/scaling_max_freq", cur)
        w(d / "cpufreq/cpuinfo_max_freq", maxk)
        w(d / "cpufreq/cpuinfo_min_freq", 600000)
        w(d / "cache/index3/shared_cpu_list", l3[0] if c < 4 else l3[1])
        w(d / "topology/core_id", c % 4)
    return tmp


def amd(tmp, t1=60000, t2=60000):
    h = tmp / "class/hwmon/hwmon3"
    w(h / "name", "k10temp")
    w(h / "temp1_label", "Tctl"); w(h / "temp1_input", max(t1, t2))
    w(h / "temp3_label", "Tccd1"); w(h / "temp3_input", t1)
    w(h / "temp4_label", "Tccd2"); w(h / "temp4_input", t2)
    return h


class Clock:
    t = 1000.0
    def __call__(self):
        return self.t


def gov(tmp, report_only=False, clk=None, monkeypatch=None):
    os.environ["CRISSA_HEAT_GOVERNOR_LOG"] = str(tmp / "log")
    os.environ["CRISSA_HEAT_GOVERNOR_STATE"] = str(tmp / "state.json")
    os.environ["CRISSA_HEAT_GOVERNOR_ORIG"] = str(tmp / "orig.json")
    os.environ["CRISSA_HEAT_GOVERNOR_TJMAX_C"] = ""
    for k in ("_HIGH_C", "_LOW_C", "_STEP_MHZ", "_FLOOR_MHZ"):
        os.environ.pop("CRISSA_HEAT_GOVERNOR" + k, None)
    g = hg.Gov(root=str(tmp), clock=clk or Clock(), report_only=report_only)
    g._model = lambda: "AMD Ryzen 9 9950X 16-Core Processor"
    assert g.discover()
    return g


def maxf(tmp, c):
    return int((tmp / ("devices/system/cpu/cpu%d/cpufreq/scaling_max_freq" % c)).read_text())


def test_die_map_from_l3_lists(tmp_path):
    build(tmp_path); amd(tmp_path)
    g = gov(tmp_path)
    assert [(d["name"], d["cpus"]) for d in g.dies] == [("Tccd1", [0, 1, 2, 3]), ("Tccd2", [4, 5, 6, 7])]


def test_unknown_map_is_all_cpus(tmp_path):
    build(tmp_path)
    h = tmp_path / "class/hwmon/hwmon0"
    w(h / "name", "k10temp"); w(h / "temp1_label", "Tctl"); w(h / "temp1_input", 50000)
    g = gov(tmp_path)
    assert len(g.dies) == 1 and g.dies[0]["cpus"] == list(range(8))


def test_tjmax_and_thresholds(tmp_path):
    build(tmp_path); amd(tmp_path)
    g = gov(tmp_path)
    assert (g.tjmax, g.high, g.low) == (95.0, 88.0, 80.0) and g.tjmax_src.startswith("table")
    os.environ["CRISSA_HEAT_GOVERNOR_TJMAX_C"] = "100"
    g2 = hg.Gov(root=str(tmp_path), clock=Clock()); g2._model = lambda: ""; g2.discover()
    assert (g2.high, g2.low) == (93.0, 85.0) and "env" in g2.tjmax_src
    os.environ["CRISSA_HEAT_GOVERNOR_TJMAX_C"] = ""


def test_hot_die_steps_only_its_own_cpus_and_floor_holds(tmp_path):
    build(tmp_path); amd(tmp_path, t1=90000, t2=60000)
    clk = Clock(); g = gov(tmp_path, clk=clk)
    g.tick()
    assert [maxf(tmp_path, c) for c in range(8)] == [5500000] * 4 + [5700000] * 4
    for _ in range(40):
        clk.t += 2; g.tick()
    assert [maxf(tmp_path, c) for c in range(4)] == [3000000] * 4
    assert maxf(tmp_path, 5) == 5700000
    clk.t += 1; g.tick()                       # not every second: only every 2 s
    assert maxf(tmp_path, 0) == 3000000
    lines = [json.loads(x) for x in (tmp_path / "log").read_text().splitlines()]
    assert lines[0]["die"] == "Tccd1" and lines[0]["new_max_mhz"] == 5500 and lines[0]["tjmax_from"]
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["tjmax_c"] == 95.0 and st["tjmax_from"] and st["dies"][0]["max_mhz"] == 3000


def test_step_not_faster_than_every_2s(tmp_path):
    build(tmp_path); amd(tmp_path, t1=90000)
    clk = Clock(); g = gov(tmp_path, clk=clk)
    g.tick(); clk.t += 1; g.tick()
    assert maxf(tmp_path, 0) == 5500000


def test_recovery_after_low_for_10s(tmp_path):
    build(tmp_path); amd(tmp_path, t1=90000)
    clk = Clock(); g = gov(tmp_path, clk=clk)
    g.tick(); clk.t += 2; g.tick()
    assert maxf(tmp_path, 0) == 5300000
    amd(tmp_path, t1=70000)
    g.tick()
    for _ in range(9):
        clk.t += 1; g.tick()
    assert maxf(tmp_path, 0) == 5300000        # 9 s: not yet
    clk.t += 1; g.tick()
    assert maxf(tmp_path, 0) == 5500000
    amd(tmp_path, t1=84000)                    # between LOW and HIGH: holds, resets the count
    clk.t += 10; g.tick()
    assert maxf(tmp_path, 0) == 5500000
    amd(tmp_path, t1=70000)
    for _ in range(40):
        clk.t += 1; g.tick()
    assert maxf(tmp_path, 0) == 5700000        # never above the original / cpuinfo_max


def test_report_only_writes_nothing(tmp_path):
    build(tmp_path); amd(tmp_path, t1=93000)
    clk = Clock(); g = gov(tmp_path, report_only=True, clk=clk)
    for _ in range(5):
        clk.t += 2; g.tick()
    assert [maxf(tmp_path, c) for c in range(8)] == [5700000] * 8
    assert not (tmp_path / "orig.json").exists()
    line = json.loads((tmp_path / "log").read_text().splitlines()[0])
    assert line["report_only"] is True and line["action"] == "would set"


def test_restore_puts_originals_back_even_after_a_crash(tmp_path):
    build(tmp_path); amd(tmp_path, t1=93000)
    clk = Clock(); g = gov(tmp_path, clk=clk)
    for _ in range(5):
        clk.t += 2; g.tick()
    assert maxf(tmp_path, 0) < 5700000
    g2 = gov(tmp_path)                          # a restarted process reads the saved originals
    assert g2.orig[0] == 5700000
    g2.restore()
    assert [maxf(tmp_path, c) for c in range(8)] == [5700000] * 8
    assert not (tmp_path / "orig.json").exists()


def test_sigterm_restores(tmp_path, monkeypatch):
    build(tmp_path); amd(tmp_path, t1=93000)
    g = gov(tmp_path)
    g.tick()
    assert maxf(tmp_path, 0) < 5700000
    monkeypatch.setattr(hg.time, "sleep", lambda s: os.kill(os.getpid(), signal.SIGTERM))
    monkeypatch.setattr(hg.Gov, "discover", lambda self: True)
    th_ok = []
    g.run()
    assert [maxf(tmp_path, c) for c in range(8)] == [5700000] * 8


def test_intel_coretemp_uses_crit_and_core_map(tmp_path):
    build(tmp_path, l3=("0-7", "0-7"))
    h = tmp_path / "class/hwmon/hwmon1"
    w(h / "name", "coretemp")
    w(h / "temp1_label", "Package id 0"); w(h / "temp1_input", 50000); w(h / "temp1_crit", 100000)
    w(h / "temp2_label", "Core 0"); w(h / "temp2_input", 99000); w(h / "temp2_crit", 100000)
    w(h / "temp3_label", "Core 1"); w(h / "temp3_input", 50000); w(h / "temp3_crit", 100000)
    g = gov(tmp_path)
    assert g.tjmax == 100.0 and "crit" in g.tjmax_src and (g.high, g.low) == (93.0, 85.0)
    assert [d["name"] for d in g.dies] == ["Core 0", "Core 1"]
    g.tick()
    assert maxf(tmp_path, 0) == 5500000 and maxf(tmp_path, 4) == 5500000   # core_id 0 = cpus 0 and 4
    assert maxf(tmp_path, 1) == 5700000


def test_intel_package_only_falls_back_to_all_cpus(tmp_path):
    build(tmp_path)
    h = tmp_path / "class/hwmon/hwmon1"
    w(h / "name", "coretemp"); w(h / "temp1_label", "Package id 0"); w(h / "temp1_input", 40000)
    g = gov(tmp_path)
    assert len(g.dies) == 1 and g.dies[0]["cpus"] == list(range(8))


def test_no_sensor_does_nothing_and_says_so(tmp_path, monkeypatch):
    build(tmp_path)
    os.environ["CRISSA_HEAT_GOVERNOR_LOG"] = str(tmp_path / "log")
    os.environ["CRISSA_HEAT_GOVERNOR_STATE"] = str(tmp_path / "state.json")
    g = hg.Gov(root=str(tmp_path), clock=Clock(), report_only=False)
    monkeypatch.setattr(hg.time, "sleep", lambda s: setattr(g, "mono_stop", True))
    g.run()
    st = json.loads((tmp_path / "state.json").read_text())
    assert "no temperature sensor" in st["note"] and st["dies"] == []
    assert maxf(tmp_path, 0) == 5700000
