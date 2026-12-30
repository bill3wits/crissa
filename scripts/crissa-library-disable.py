#!/usr/bin/env python3
"""Switch off the usage reporter inside the installed mediapipe file (see lib/crissa_library_disable.py). Exit 0 done / already,
2 unknown build (left alone). `--check PATH`: 0 disabled, 1 original, 2 unknown."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import crissa_library_disable as L  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(L.main())
