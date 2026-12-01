"""Face banks from the installed libraries (S1 stage 1 of docs/plans/LIBRARY-OBJECTS-20261106.md, 2026-11-07).

A library installed by lib/crissa_hub_install sits at <state home>/libraries/<key>/ with a pack.json. When that pack
names a `face`, every clip key and tile rel of the pack starts with "<face>-", and the conductor's FACE_BANKS (the guest
banks: tiles, tile heads, playlists, dials) can point at the folder - at boot and again on POST /v1/library {"rescan": true},
so a visitor installed while the Wall runs needs no restart.

Switch CRISSA_LIBRARY_HOTSWAP (default OFF). Off, or on with no pack carrying a face, the bank table is the env list's
exactly as it was. The env list (HOUSE_FACE_BANKS / the house default) always wins a name; a pack never replaces it, never
adds the worn library itself, and a bad pack.json is skipped, never raised. Kill: CRISSA_LIBRARY_HOTSWAP=0 (or unset).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

SWITCH = "CRISSA_LIBRARY_HOTSWAP"
_FACE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def enabled(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "0")).strip().lower() in ("1", "on", "true", "yes")


def scan(libraries_dir: Path | str) -> dict[str, Path]:
    """{face: folder} for every libraries/<key>/ whose pack.json carries a valid `face`, in key order (first key wins a face)."""
    out: dict[str, Path] = {}
    ld = Path(libraries_dir)
    try:
        keys = sorted(p for p in ld.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return out
    for d in keys:
        try:
            pj = json.loads((d / "pack.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        face = str(pj.get("face") or "").strip().lower() if isinstance(pj, dict) else ""
        if face and _FACE.match(face) and face not in out:
            out[face] = d
    return out


def build(env_banks: dict[str, Path], pose_dir: Path, libraries_dir: Path | str, on: bool | None = None) -> dict[str, Path]:
    """The bank table: the env list, plus (switch on) each pack's face the env list does not already name."""
    banks = dict(env_banks)
    if not (enabled() if on is None else on):
        return banks
    try:
        home = Path(pose_dir).resolve()
    except OSError:
        home = Path(pose_dir)
    for face, d in scan(libraries_dir).items():
        if face in banks:
            continue
        try:
            if d.resolve() == home:
                continue
        except OSError:
            continue
        banks[face] = d
    return banks
