#!/usr/bin/env python3
"""HEAT GOVERNOR (build 30, 2026-12-16): a limiter that acts at a threshold temperature, so any computer is looked after.

Every second it reads each processor die's temperature (AMD k10temp Tccd / Tctl, Intel coretemp Core / Package, else one sensor
for the whole chip). When a die reaches HIGH it lowers THAT die's CPUs' scaling_max_freq one step, again every 2 s while it stays
at or above HIGH, never below the floor. When the die has stayed under LOW for 10 s it raises the limit one step (every 10 s)
back toward the original / cpuinfo_max. On a stop it puts every CPU's original limit back (also `--restore`, from a file of the
originals kept while it runs, so a crash does not lose them).

HIGH and LOW follow the chip's own published limit (Tjmax): HIGH = Tjmax - 7, LOW = Tjmax - 15. Tjmax: CRISSA_HEAT_GOVERNOR_TJMAX_C
if set; Intel: the sensor's temp*_crit; AMD k10temp publishes none, so a small table (Ryzen 7000 / 9000 desktop 95 C, any other
AMD 95 C); anything else 95 C. The state file and every log line say which Tjmax was used and where it came from.

Switches (environment): CRISSA_HEAT_GOVERNOR (on|off, default on), CRISSA_HEAT_GOVERNOR_REPORT_ONLY (default 1: logs what it would
do and writes nothing to the CPUs; set 0 to act), _HIGH_C, _LOW_C, _STEP_MHZ (200), _FLOOR_MHZ (3000), _TJMAX_C,
_SYSFS_ROOT (default /sys; tests point it at a fake tree), _LOG, _STATE, _ORIG.
Writing scaling_max_freq needs root; the unit runs as root (scripts/heat-governor-install.sh offers it as one step).
usage: crissa-heat-governor.py [--restore | --status | --once]
"""
import glob
import json
import os
import re
import signal
import sys
import time

P = "CRISSA_HEAT_GOVERNOR"
DOWN_EVERY_S = 2.0
UP_HOLD_S = 10.0
DEFAULT_TJMAX = 95.0
# k10temp publishes no limit: the table of desktop families (all 95 C). Unknown AMD and unknown makers also get 95.
AMD_TJMAX = (("ryzen 9 9", 95.0), ("ryzen 7 9", 95.0), ("ryzen 5 9", 95.0), ("ryzen 9 7", 95.0), ("ryzen 7 7", 95.0),
             ("ryzen 5 7", 95.0), ("amd", 95.0))


def _env(name, default=None):
    v = os.environ.get(P + name)
    return default if v in (None, "") else v


def _on(name, default):
    v = str(_env(name, default)).strip().lower()
    return v not in ("0", "off", "no", "false")


def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, ValueError):
        return default


def _num(path):
    v = _read(path)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_list(s):
    out = []
    for part in (s or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return sorted(set(out))


class Gov:
    def __init__(self, root=None, clock=time.time, report_only=None):
        self.root = root or _env("_SYSFS_ROOT", "/sys")
        self.clock = clock
        self.report_only = _on("_REPORT_ONLY", "1") if report_only is None else report_only
        self.step = int(float(_env("_STEP_MHZ", 200)) * 1000)       # kHz
        self.floor_cfg = int(float(_env("_FLOOR_MHZ", 3000)) * 1000)
        self.log_path = _env("_LOG", "/var/log/crissa-heat-governor.log")
        self.state_path = _env("_STATE", "/run/crissa-heat-governor.json")
        self.orig_path = _env("_ORIG", "/var/lib/crissa-heat-governor-orig.json")
        self.dies = []          # {name, sensor, cpus, temp, cur, ceil, last_down, below_since, last_up}
        self.orig = {}          # cpu -> original scaling_max_freq (kHz)
        self.tjmax, self.tjmax_src = DEFAULT_TJMAX, "default"
        self.high = self.low = None
        self.last_step = None
        self.note = ""
        self.mono_stop = False

    # ---- paths
    def cpu(self, n, leaf):
        return "%s/devices/system/cpu/cpu%d/%s" % (self.root, n, leaf)

    def all_cpus(self):
        out = []
        for p in glob.glob(self.root + "/devices/system/cpu/cpu[0-9]*"):
            m = re.search(r"cpu(\d+)$", p)
            if m:
                out.append(int(m.group(1)))
        return sorted(out)

    # ---- discovery
    def discover(self):
        cpus = self.all_cpus()
        self.dies = []
        amd, intel, other = [], [], []
        for hw in sorted(glob.glob(self.root + "/class/hwmon/hwmon*")):
            name = _read(hw + "/name", "")
            sens = []
            for lf in sorted(glob.glob(hw + "/temp*_input")):
                base = lf[:-6]
                sens.append((_read(base + "_label", os.path.basename(base)), lf, _num(base + "_crit")))
            (amd if name == "k10temp" else intel if name == "coretemp" else other).append((name, sens))
        if amd:
            self._amd(amd, cpus)
        elif intel:
            self._intel(intel, cpus)
        else:
            for name, sens in other:
                for label, lf, crit in sens:
                    if name in ("acpitz", "cpu_thermal", "x86_pkg_temp"):
                        self._add("%s:%s" % (name, label), lf, cpus)
                        break
        self.tjmax, self.tjmax_src = self._tjmax(intel)
        self.high = float(_env("_HIGH_C", self.tjmax - 7))
        self.low = float(_env("_LOW_C", self.tjmax - 15))
        self._load_orig(cpus)
        for d in self.dies:
            d["ceil"] = min([self.orig.get(c, 0) or self._cpuinfo(c, "cpuinfo_max_freq") for c in d["cpus"]] or [0])
            d["cur"] = d["ceil"]
        return bool(self.dies)

    def _add(self, name, path, cpus):
        self.dies.append(dict(name=name, sensor=path, cpus=cpus, temp=None, cur=0, ceil=0, last_down=-1e9,
                              below_since=None, last_up=-1e9))

    def _amd(self, amd, cpus):
        l3 = []
        for c in cpus:
            s = parse_list(_read(self.cpu(c, "cache/index3/shared_cpu_list"), ""))
            if s and s not in l3:
                l3.append(s)
        l3.sort(key=lambda s: s[0])
        for name, sens in amd:
            ccd = {}
            tctl = None
            for label, lf, crit in sens:
                m = re.match(r"Tccd(\d+)$", label)
                if m:
                    ccd[int(m.group(1))] = lf
                elif label == "Tctl":
                    tctl = lf
            if ccd and l3 and len(l3) >= len(ccd) >= 1:
                for n in sorted(ccd):
                    idx = n - 1
                    self._add("Tccd%d" % n, ccd[n], l3[idx] if idx < len(l3) else cpus)
            elif tctl or ccd:
                self._add("Tctl", tctl or sorted(ccd.values())[0], cpus)   # unknown map = all CPUs

    def _intel(self, intel, cpus):
        for name, sens in intel:
            cores = [(l, f, c) for l, f, c in sens if l.startswith("Core ")]
            pkgs = [(l, f, c) for l, f, c in sens if l.startswith("Package")]
            if cores:
                for l, f, c in cores:
                    cid = int(l.split()[1])
                    mine = [x for x in cpus if _num(self.cpu(x, "topology/core_id")) == cid] or cpus
                    self._add(l, f, mine)
            elif pkgs:
                self._add(pkgs[0][0], pkgs[0][1], cpus)
            elif sens:
                self._add(sens[0][0], sens[0][1], cpus)

    def _tjmax(self, intel):
        v = _env("_TJMAX_C")
        if v:
            return float(v), "env CRISSA_HEAT_GOVERNOR_TJMAX_C"
        for name, sens in intel:
            crits = [c for _, _, c in sens if c]
            if crits:
                return min(crits) / 1000.0, "coretemp temp*_crit"
        model = (_read(self.root + "/devices/system/cpu/model_name") or self._model()).lower()
        for key, t in AMD_TJMAX:
            if key in model:
                return t, "table (%s)" % key
        return DEFAULT_TJMAX, "default 95 C (unknown chip)"

    def _model(self):
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
        return ""

    def _cpuinfo(self, c, leaf):
        v = _num(self.cpu(c, "cpufreq/" + leaf))
        return int(v) if v else 0

    def floor(self, d):
        mn = max([self._cpuinfo(c, "cpuinfo_min_freq") for c in d["cpus"]] or [0])
        return max(self.floor_cfg, mn)

    # ---- originals
    def _load_orig(self, cpus):
        saved = {}
        try:
            with open(self.orig_path) as f:
                saved = {int(k): int(v) for k, v in json.load(f).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        for c in cpus:
            if c in saved:
                self.orig[c] = saved[c]
            else:
                v = _num(self.cpu(c, "cpufreq/scaling_max_freq"))
                if v:
                    self.orig[c] = int(v)
        if not self.report_only and self.orig and not saved:
            self._atomic(self.orig_path, json.dumps(self.orig))

    def restore(self):
        n = 0
        for c, v in self.orig.items():
            if not self.report_only and self._write_max(c, v):
                n += 1
        if not self.report_only:
            try:
                os.remove(self.orig_path)
            except OSError:
                pass
        self.log(event="restore", cpus=n)
        return n

    # ---- io
    def _atomic(self, path, text):
        try:
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, path)
            return True
        except OSError:
            return False

    def _write_max(self, c, khz):
        try:
            with open(self.cpu(c, "cpufreq/scaling_max_freq"), "w") as f:
                f.write(str(int(khz)))
            return True
        except OSError:
            return False

    def log(self, **kw):
        kw = dict(time=round(self.clock(), 1), report_only=self.report_only, tjmax_c=self.tjmax,
                  tjmax_from=self.tjmax_src, **kw)
        try:
            with open(self.log_path, "a") as f:
                f.write(json.dumps(kw) + "\n")
        except OSError:
            pass

    def write_state(self):
        st = dict(time=round(self.clock(), 1), enabled=True, report_only=self.report_only, tjmax_c=self.tjmax,
                  tjmax_from=self.tjmax_src, high_c=self.high, low_c=self.low, note=self.note, last_step=self.last_step,
                  dies=[dict(die=d["name"], temp_c=d["temp"], max_mhz=d["cur"] // 1000, ceiling_mhz=d["ceil"] // 1000,
                             cpus=len(d["cpus"])) for d in self.dies])
        self._atomic(self.state_path, json.dumps(st))

    # ---- the loop
    def _apply(self, d, new, why):
        d["cur"] = new
        if not self.report_only:
            for c in d["cpus"]:
                self._write_max(c, new)
        self.last_step = dict(die=d["name"], temp_c=d["temp"], max_mhz=new // 1000, why=why)
        self.log(event="step", die=d["name"], temp_c=d["temp"], new_max_mhz=new // 1000, why=why,
                 action="would set" if self.report_only else "set")

    def tick(self):
        now = self.clock()
        for d in self.dies:
            t = _num(d["sensor"])
            if t is None:
                continue
            t /= 1000.0
            d["temp"] = t
            if t >= self.high:
                d["below_since"] = None
                if now - d["last_down"] >= DOWN_EVERY_S and d["cur"] > self.floor(d):
                    d["last_down"] = now
                    self._apply(d, max(self.floor(d), d["cur"] - self.step), "hot")
            elif t < self.low:
                if d["below_since"] is None:
                    d["below_since"] = now
                if now - d["below_since"] >= UP_HOLD_S and d["cur"] < d["ceil"] and now - d["last_up"] >= UP_HOLD_S:
                    d["last_up"] = now
                    self._apply(d, min(d["ceil"], d["cur"] + self.step), "cool")
            else:
                d["below_since"] = None
        self.write_state()

    def run(self):
        if not _on("", "on"):
            self.note = "off"
            self.log(event="off")
            self._atomic(self.state_path, json.dumps(dict(enabled=False, note="off")))
            while not self.mono_stop:
                time.sleep(5)
            return
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        found = self.discover()
        if not found:
            self.note = "no temperature sensor found: doing nothing"
            self.log(event="no-sensor", note=self.note)
            self.write_state()
        else:
            self.log(event="start", dies=[d["name"] for d in self.dies], high_c=self.high, low_c=self.low,
                     floor_mhz=self.floor_cfg // 1000, step_mhz=self.step // 1000)
        try:
            while not self.mono_stop:
                if found:
                    self.tick()
                time.sleep(1.0 if found else 30.0)
        finally:
            if found:
                self.restore()

    def _stop(self, *_):
        self.mono_stop = True


def main(argv):
    g = Gov(report_only=False) if "--restore" in argv else Gov()
    if "--restore" in argv:
        g.discover()
        g.restore()
        return 0
    if "--status" in argv:
        print(_read(g.state_path, "not running"))
        return 0
    if "--once" in argv:
        g.discover()
        g.tick()
        print(_read(g.state_path, ""))
        return 0
    g.run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
