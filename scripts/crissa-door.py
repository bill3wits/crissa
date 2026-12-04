#!/usr/bin/env python3
"""The door to her brain for background work (lib/crissa_door.py). Dark: exits at once unless CRISSA_DOOR=1."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import crissa_door  # noqa: E402

if __name__ == "__main__":
    sys.exit(crissa_door.serve(log=lambda s: print(s, flush=True)))
