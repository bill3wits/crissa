"""The offer of the card's fan curve + speech power cap (build 30, 2026-12-16).

At install a computer with an NVIDIA card is OFFERED one root step (scripts/card-fan-install.sh): the card's fans follow its
temperature by a steeper curve than the card's own, and the card's power is capped to a fraction of its own default limit only
while Crissa's drawn head draws speech. The kit never runs it: offer() returns the words and the one command the person runs
with sudo; the undo is one command too. Not shown when the computer has no NVIDIA card, when the service is already in, or
when the kill switch CRISSA_CARD_FAN_OFFER=0 is set.

    python3 lib/crissa_card_fan.py        print the offer (nothing is printed where it is not offered)
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crissa_ports  # noqa: E402

UNIT_PATH = "/etc/systemd/system/crissa-card-fan.service"


def health_url(env=None) -> str:
    """The drawn head's /health address from the kit's port table (moves with an offset)."""
    return crissa_ports.url("flashhead", env) + "/health"


def nvidia_present(which=shutil.which, libs=("/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1", "/usr/lib64/libnvidia-ml.so.1",
                                           "/usr/lib/libnvidia-ml.so.1")) -> bool:
    """An NVIDIA driver is here (the management tool on the PATH, or its library): the same sign the rest of the kit reads."""
    return bool(which("nvidia-smi")) or any(os.path.exists(p) for p in libs)


def offer(kit_dir=None, env=None, present=nvidia_present, unit_path=UNIT_PATH, platform=None):
    """None where it is not offered; else {"text", "install", "undo", "status"}."""
    env = os.environ if env is None else env
    if (platform or sys.platform) != "linux":
        return None
    if str(env.get("CRISSA_CARD_FAN_OFFER", "1")).strip().lower() in ("0", "off", "no", "false"):
        return None
    if not present() or os.path.exists(unit_path):
        return None
    kit = str(kit_dir or Path(__file__).resolve().parents[1])
    sh = os.path.join(kit, "scripts", "card-fan-install.sh")
    text = (
        "Your graphics card can run cooler and quieter while Crissa speaks.\n"
        "One optional step (it needs your password, and nothing is changed until you run it):\n"
        "  - the card's fans follow its temperature by a steeper curve than the card's own;\n"
        "  - while Crissa's drawn head draws speech, the card's power is held at about 83 %% of the card's own limit, and it\n"
        "    goes back to the card's own limit a few seconds after speech ends;\n"
        "  - on any stop or fault, the fans and the power limit go back to the card's own settings.\n"
        "To add it:   sudo bash %s install\n"
        "To remove it: sudo bash %s undo\n"
        "To look:     bash %s status\n"
        "Skipping it is fine; Crissa works the same without it." % (sh, sh, sh))
    return {"text": text, "install": "sudo bash %s install" % sh, "undo": "sudo bash %s undo" % sh,
            "status": "bash %s status" % sh}


def main() -> int:
    o = offer()
    if o:
        print(o["text"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
