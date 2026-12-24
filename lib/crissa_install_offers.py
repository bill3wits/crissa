"""Two more optional steps offered at install (build 30, 2026-12-23), in the shape of lib/crissa_card_fan.py.

  heat_offer()   the heat governor: one root step (scripts/heat-governor-install.sh) that eases the processor's top speed as it
                 nears its limit. It starts REPORT-ONLY (it logs what it would do and changes nothing) until it is told to act.
  night_offer()  the nightly review: a user unit, no root (scripts/dream-install.sh). At night it reads the day's digest and writes
                 a short report; in report only it changes nothing, but it sends ONE request with the day's digest to the brain
                 named in agent.json, so the offer says that address.

The kit never runs either: each function returns the words and the commands, and the person runs them. None where it is not offered:
not Linux, the unit is already in, the install script is not in this kit, or the kill switch is set (CRISSA_HEAT_GOVERNOR_OFFER=0,
CRISSA_DREAM_OFFER=0).

    python3 lib/crissa_install_offers.py        print both offers (nothing is printed where one is not offered)
    python3 lib/crissa_install_offers.py heat | night
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HEAT_UNIT = "/etc/systemd/system/crissa-heat-governor.service"
NIGHT_UNIT = os.path.join(os.path.expanduser("~"), ".config", "systemd", "user", "crissa-dream.timer")
_OFF = ("0", "off", "no", "false")


def _killed(env, name: str) -> bool:
    return str(env.get(name, "1")).strip().lower() in _OFF


def _kit(kit_dir) -> Path:
    return Path(kit_dir) if kit_dir else Path(__file__).resolve().parents[1]


def heat_offer(kit_dir=None, env=None, unit_path=HEAT_UNIT, platform=None):
    """None where it is not offered; else {"text", "install", "undo", "status"}."""
    env = os.environ if env is None else env
    if (platform or sys.platform) != "linux" or _killed(env, "CRISSA_HEAT_GOVERNOR_OFFER"):
        return None
    sh = _kit(kit_dir) / "scripts" / "heat-governor-install.sh"
    if os.path.exists(unit_path) or not sh.is_file():
        return None
    text = (
        "Your processor can run cooler and quieter under a long load.\n"
        "One optional step (it needs your password, and nothing is changed until you run it):\n"
        "  - a small service watches the processor's temperature and eases its top speed as it nears its limit;\n"
        "  - it starts in REPORT-ONLY: it writes what it would do and changes nothing until you tell it to act;\n"
        "  - one command takes it all away and gives every core its own top speed back.\n"
        "To add it:   sudo bash %s install\n"
        "To remove it: sudo bash %s undo\n"
        "To look:     bash %s status\n"
        "Skipping it is fine; Crissa works the same without it." % (sh, sh, sh))
    return {"text": text, "install": "sudo bash %s install" % sh, "undo": "sudo bash %s undo" % sh,
            "status": "bash %s status" % sh}


def _brain_address(home) -> str:
    """The brain address agent.json names ('' when there is none)."""
    h = Path(home) if home else Path(os.environ.get("CRISSA_HOME") or os.environ.get("CRISSA_HOME") or Path.home() / ".crissa")
    try:
        d = json.loads((h / "agent.json").read_text(encoding="utf-8"))
        return str((d if isinstance(d, dict) else {}).get("url") or "").strip()
    except (OSError, ValueError):
        return ""


def night_offer(kit_dir=None, env=None, unit_path=NIGHT_UNIT, platform=None, home=None):
    """None where it is not offered; else {"text", "install", "undo", "status"}. A user unit: no sudo."""
    env = os.environ if env is None else env
    if (platform or sys.platform) != "linux" or _killed(env, "CRISSA_DREAM_OFFER"):
        return None
    sh = _kit(kit_dir) / "scripts" / "dream-install.sh"
    if os.path.exists(unit_path) or not sh.is_file():
        return None
    addr = _brain_address(home)
    where = ("the brain at %s" % addr) if addr else ("the brain named in agent.json (no brain is named there yet: no request is sent until one is)")
    text = (
        "Crissa can write a short review of the day each night.\n"
        "One optional step (a unit of your own account; no password):\n"
        "  - it runs at night and writes a short report of the day;\n"
        "  - it starts in report only: it changes nothing, but it sends ONE request with the day's digest to %s;\n"
        "  - one command takes it away (the reports already written are kept).\n"
        "To add it:   bash %s install\n"
        "To remove it: bash %s undo\n"
        "To look:     bash %s status\n"
        "Skipping it is fine; Crissa works the same without it." % (where, sh, sh, sh))
    return {"text": text, "install": "bash %s install" % sh, "undo": "bash %s undo" % sh, "status": "bash %s status" % sh}


def main(argv=None) -> int:
    which = (argv if argv is not None else sys.argv[1:]) or ["heat", "night"]
    for w in which:
        o = heat_offer() if w == "heat" else night_offer() if w == "night" else None
        if o:
            print(o["text"])
            print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
