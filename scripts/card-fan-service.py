#!/usr/bin/env python3
"""CARD FAN CURVE + SPEECH POWER CAP (build 30, 2026-12-16).

An NVIDIA card's own fan curve is lazy (measured on one computer: 50 % at 84-86 C and 595 W). This small root service reads
the card's temperature every 2 s and asks the fans for more, by a curve in /etc/crissa-card-fan.json. Optionally it also caps
the card's power ONLY while the drawn head is drawing speech (a fraction of the card's own default limit, read from the driver).
It uses the driver's own library (NVML), so it needs no desktop session. It is offered at install as ONE step the person says
yes to (scripts/card-fan-install.sh); nothing here runs without that.

SAFE BY SHAPE:
  - it only ever asks for MORE than the card's own curve gives at that temperature;
  - below the hand-back temperature it gives the fans back to the card's own curve;
  - on any stop, crash, or read error it gives fans and power back to the card's defaults (also the unit's ExecStopPost);
  - a watchdog restarts it if its loop hangs; a manual speed does not survive a reboot (the driver's rule);
  - the cap is never below the card's own minimum and never above its default.

usage:  card-fan-service.py            run the loop (as root, from the unit)
        card-fan-service.py --restore  give fans and power back to the card's defaults and exit
        card-fan-service.py --status   print temperature, fan speeds, who controls them
"""
import ctypes
import json
import os
import signal
import socket
import sys
import time
import urllib.error
import urllib.request

CONF = os.environ.get("CRISSA_CARD_FAN_CONF") or "/etc/crissa-card-fan.json"
DEFAULT = {
    "points": [[50, 42], [60, 56], [68, 70], [74, 82], [79, 100]],   # [card C, fan %], straight lines between
    "hand_back_below_c": 48,     # under this the card's own curve runs the fans again
    "hold_s": 18,                # a higher speed is kept this long after the card cools (no hunting)
    "every_s": 2,
    "speech_fraction": 0.83,     # the cap while the drawn head draws speech, as a fraction of the card's own default limit; 0 = off
    "speech_watts": 0,           # optional fixed cap (W) instead of the fraction; 0 = use the fraction
    "speech_health_url": "",     # the drawn head's /health address; written at install from the kit's port table; empty = no cap
    "speech_hold_s": 6,          # keep speech cap this long after last active poll (bridges paragraph gaps)
}


def conf():
    c = dict(DEFAULT)
    try:
        with open(CONF) as f:
            got = json.load(f)
        pts = sorted([float(a), float(b)] for a, b in got.get("points") or [])
        if len(pts) >= 2 and all(0 <= b <= 100 for _, b in pts):
            c["points"] = pts
        for k in ("hand_back_below_c", "hold_s", "every_s", "speech_watts", "speech_fraction", "speech_hold_s"):
            if k in got and got[k] is not None:
                c[k] = float(got[k])
        if "speech_health_url" in got:
            c["speech_health_url"] = str(got["speech_health_url"] or "")
    except (OSError, ValueError, TypeError):
        pass
    c["every_s"] = min(5.0, max(1.0, float(c["every_s"])))
    c["speech_hold_s"] = max(0.0, float(c["speech_hold_s"]))
    return c


def speech_active(url):
    if not url:
        return False
    try:
        with urllib.request.urlopen(url, timeout=0.4) as r:
            d = json.loads(r.read(8192).decode("utf-8", "replace"))
        # 12-16: "line" is the LAST line drawn and stays set after speech stops; reading it latched the cap on all day.
        if d.get("in_hand"):
            return True
        idle_s = d.get("idle_s")
        if idle_s is not None and float(idle_s) < 2.5:
            return True
    except (OSError, ValueError, TypeError, urllib.error.URLError):
        pass
    return False


def speech_cap_w(c, pw_def, pw_min):
    """The watts to cap at while speech is drawn: a fixed speech_watts, else speech_fraction x the card's default limit;
    clamped to the card's own minimum; 0 = no cap (no health address, no readable default, or a cap that would not lower it)."""
    if not c.get("speech_health_url") or not pw_def:
        return 0
    w = float(c.get("speech_watts") or 0)
    if w <= 0:
        f = float(c.get("speech_fraction") or 0)
        if not 0.0 < f < 1.0:
            return 0
        w = pw_def * f
    w = int(max(pw_min or 0, round(w)))
    return 0 if w >= pw_def else w


def want(points, t):
    if t <= points[0][0]:
        return points[0][1]
    for (t0, s0), (t1, s1) in zip(points, points[1:]):
        if t <= t1:
            return s0 + (s1 - s0) * (t - t0) / max(1e-6, t1 - t0)
    return points[-1][1]


class Card:
    def __init__(self):
        self.n = ctypes.CDLL("libnvidia-ml.so.1")
        rc = self.n.nvmlInit_v2()
        if rc != 0:
            raise RuntimeError("the driver library did not start (code %d)" % rc)
        self.h = ctypes.c_void_p()
        rc = self.n.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.h))
        if rc != 0:
            raise RuntimeError("no card 0 (code %d)" % rc)
        nf = ctypes.c_uint()
        rc = self.n.nvmlDeviceGetNumFans(self.h, ctypes.byref(nf))
        if rc != 0 or nf.value < 1:
            raise RuntimeError("the card reports no fans (code %d)" % rc)
        self.fans = range(nf.value)
        mn, mx = ctypes.c_uint(30), ctypes.c_uint(100)
        try:
            self.n.nvmlDeviceGetMinMaxFanSpeed(self.h, ctypes.byref(mn), ctypes.byref(mx))
        except AttributeError:
            pass
        self.mn, self.mx = int(mn.value or 30), int(mx.value or 100)
        self.pw_def, self.pw_min, self.pw_max = None, None, None
        try:
            dft, pmn, pmx = ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint()
            if (self.n.nvmlDeviceGetPowerManagementDefaultLimit(self.h, ctypes.byref(dft)) == 0
                    and self.n.nvmlDeviceGetPowerManagementLimitConstraints(
                        self.h, ctypes.byref(pmn), ctypes.byref(pmx)) == 0):
                self.pw_def = int(round(dft.value / 1000.0))
                self.pw_min = int(round(pmn.value / 1000.0))
                self.pw_max = int(round(pmx.value / 1000.0))
        except AttributeError:
            pass

    def power_limit_w(self):
        cur = ctypes.c_uint()
        try:
            if self.n.nvmlDeviceGetPowerManagementLimit(self.h, ctypes.byref(cur)) == 0:
                return int(round(cur.value / 1000.0))
        except AttributeError:
            pass
        return None

    def set_power_limit_w(self, watts):
        if self.pw_def is None or self.pw_min is None:
            return None
        w = int(max(self.pw_min, min(self.pw_def, round(watts))))
        rc = self.n.nvmlDeviceSetPowerManagementLimit(self.h, ctypes.c_uint(w * 1000))
        if rc != 0:
            raise RuntimeError("the power limit was refused (code %d; root is needed)" % rc)
        return w

    def restore_power_limit(self):
        if self.pw_def is None:
            return True
        cur = self.power_limit_w()
        if cur == self.pw_def:
            return True
        return self.n.nvmlDeviceSetPowerManagementLimit(self.h, ctypes.c_uint(self.pw_def * 1000)) == 0

    def temp(self):
        t = ctypes.c_uint()
        rc = self.n.nvmlDeviceGetTemperature(self.h, 0, ctypes.byref(t))
        if rc != 0:
            raise RuntimeError("the temperature could not be read (code %d)" % rc)
        return int(t.value)

    def speeds(self):
        out = []
        for i in self.fans:
            sp, pol = ctypes.c_uint(), ctypes.c_uint()
            self.n.nvmlDeviceGetFanSpeed_v2(self.h, i, ctypes.byref(sp))
            self.n.nvmlDeviceGetFanControlPolicy_v2(self.h, i, ctypes.byref(pol))
            out.append((int(sp.value), int(pol.value)))
        return out

    def set(self, pct):
        pct = int(max(self.mn, min(self.mx, round(pct))))
        for i in self.fans:
            rc = self.n.nvmlDeviceSetFanSpeed_v2(self.h, i, pct)
            if rc != 0:
                raise RuntimeError("the fan speed was refused (code %d; root is needed)" % rc)
        return pct

    def give_fans_back(self):
        for i in self.fans:
            self.n.nvmlDeviceSetDefaultFanSpeed_v2(self.h, i)

    def restore(self):
        ok = True
        for i in self.fans:
            ok = (self.n.nvmlDeviceSetDefaultFanSpeed_v2(self.h, i) == 0) and ok
        ok = self.restore_power_limit() and ok
        return ok


class Governor:
    """One tick of the loop, with the card and the speech test passed in (so a test can use fakes)."""

    def __init__(self, card, c, speech_w):
        self.card, self.c, self.speech_w = card, c, speech_w
        self.manual, self.last_set, self.last_said, self.recent = False, None, None, []
        self.pw_capped, self.last_speech_at = False, 0.0

    def step(self, now, active_fn):
        card, c = self.card, self.c
        t = card.temp()
        first_c = c["points"][0][0]
        floor_c = c["hand_back_below_c"] if self.manual else first_c      # once on, stay on until it is clearly cool
        w = want(c["points"], t) if t >= floor_c else 0.0
        self.recent = [(a, v) for a, v in self.recent if now - a <= c["hold_s"]] + [(now, w)]
        use = max(v for _, v in self.recent)
        if use <= 0.0:
            if self.manual:
                card.give_fans_back()
                self.manual, self.last_set, self.last_said = False, None, None
                say("card %d C: fans given back to the card's own curve" % t)
        else:
            pol_lost = self.manual and any(p != 1 for _, p in card.speeds())
            if self.last_set is None or abs(use - self.last_set) >= 2 or pol_lost:
                self.last_set = card.set(use)
                self.manual = True
                if self.last_said is None or abs(self.last_set - self.last_said) >= 10:
                    say("card %d C: fans asked for %d %%" % (t, self.last_set))
                    self.last_said = self.last_set
        if self.speech_w:
            if active_fn(c["speech_health_url"]):
                self.last_speech_at = now
            want_cap = self.last_speech_at > 0.0 and (now - self.last_speech_at) <= c["speech_hold_s"]
            if want_cap and not self.pw_capped:
                got_w = card.set_power_limit_w(self.speech_w)
                self.pw_capped = True
                say("speech active: power cap set to %d W (default %d W)" % (got_w, card.pw_def))
            elif not want_cap and self.pw_capped:
                card.restore_power_limit()
                self.pw_capped = False
                say("speech ended: power cap restored to %d W" % card.pw_def)


def notify(msg):
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr[0] == "@":
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(msg.encode())
    except OSError:
        pass


def say(msg):
    print(msg, flush=True)


def status(card):
    sp = card.speeds()
    pw = card.power_limit_w()
    pw_s = ""
    if pw is not None:
        tag = "default" if card.pw_def is None or pw == card.pw_def else "capped (default %d W)" % card.pw_def
        pw_s = " | power cap: %d W (%s)" % (pw, tag)
    say("card %d C | " % card.temp() + " | ".join(
        "fan %d: %d %% (%s)" % (i, s, "this service" if p == 1 else "the card's own curve") for i, (s, p) in enumerate(sp)) + pw_s)


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    card = Card()
    if arg == "--status":
        status(card)
        return 0
    if arg == "--restore":
        ok = card.restore()
        say("fans and power cap given back to the card's defaults" if ok else "the give-back was refused (root is needed)")
        return 0 if ok else 1

    c = conf()
    speech_w = speech_cap_w(c, card.pw_def, card.pw_min)
    say("card fan curve: points %s, hand back under %.0f C, fans %d, range %d-%d %%, speech power cap %s" % (
        c["points"], c["hand_back_below_c"], len(card.fans), card.mn, card.mx,
        ("%d W (default %d W)" % (speech_w, card.pw_def)) if speech_w else "off"))

    def bye(*_):
        card.restore()
        say("stopping: fans and power cap given back to the card's defaults")
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    if speech_w:
        card.restore_power_limit()
    notify("READY=1")
    gov = Governor(card, c, speech_w)
    try:
        while True:
            gov.step(time.monotonic(), speech_active)
            notify("WATCHDOG=1")
            time.sleep(c["every_s"])
    except Exception as e:  # noqa: BLE001
        try:
            card.restore()
        finally:
            say("ERROR: %s; fans and power cap given back to the card's defaults" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
