"""(b31 12-28, CRISSA_WORKSPACE_PAGES; b32 +medical) Copy the example office (examples/example-office: an invented investment office, an invented
law office, and an invented outpatient clinic, with demo folders and invented demo papers) to a folder of the person's own, to amend or to use as a
pattern. Standard library only; no network. NEVER overwrites: a file that is already there is skipped and named. Used by
scripts/example-office-install.py and by the `project` tool's verb=example. Every project folder it makes also gets its
sources / drafts / notes folders (they are empty in the example, and a git tree cannot hold an empty folder)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

OFFICES = {"finance": "Marrowfield-Capital", "legal": "Sampleford-Law", "medical": "Cedar-Ridge-Clinic"}
TOP = "Example-Office"
SUBDIRS = ("sources", "drafts", "notes")


def source_root(pack_root) -> Path:
    return Path(pack_root) / "examples" / "example-office"


def install(src: Path, to: Path, office: str = "both") -> dict:
    """Copy src (the example-office folder) into to/Example-Office. Returns {"made": [...], "skipped": [...], "error": ""};
    paths are relative to to/Example-Office. office = finance | legal | medical | both (finance + legal) | all."""
    out = {"made": [], "skipped": [], "error": ""}
    src, to = Path(src), Path(to)
    office = str(office or "both").strip().lower()
    if office not in ("finance", "legal", "medical", "both", "all"):
        out["error"] = "office must be finance, legal, medical, both or all"
        return out
    if not src.is_dir() or src.is_symlink():
        out["error"] = "the example office is not in this kit"
        return out
    dest = to / TOP
    try:
        if to.is_symlink() or dest.is_symlink():
            out["error"] = "refused: a linked folder is not written into"
            return out
        if office == "all":
            parts = list(OFFICES.values())
        elif office == "both":
            parts = [OFFICES["finance"], OFFICES["legal"]]
        else:
            parts = [OFFICES[office]]
        include_docs = office in ("both", "all")
        items = [(src / "README.md", dest / "README.md")] if include_docs else []
        for top in parts:
            for dirpath, dirnames, files in os.walk(src / top):
                dirnames.sort()
                rel = Path(dirpath).relative_to(src)
                for f in sorted(files):
                    items.append((Path(dirpath) / f, dest / rel / f))
                if "PLAN.md" in files:
                    for s in SUBDIRS:
                        (dest / rel / s).mkdir(parents=True, exist_ok=True)
        if include_docs:
            sg = src / "SETUP-GUIDE.md"
            if sg.is_file():
                items.append((sg, dest / "SETUP-GUIDE.md"))
        for a, b in items:
            if not a.is_file() or a.is_symlink():
                continue
            if b.exists() or b.is_symlink():
                out["skipped"].append(str(b.relative_to(dest)))
                continue
            b.parent.mkdir(parents=True, exist_ok=True)
            if any(p.is_symlink() for p in [b.parent, *b.parent.parents] if dest in p.parents or p == dest):
                out["skipped"].append(str(b.relative_to(dest)))
                continue
            try:
                with open(a, "rb") as fi, open(b, "xb") as fo:       # "x": never overwrites, even in a race
                    shutil.copyfileobj(fi, fo)
            except FileExistsError:
                out["skipped"].append(str(b.relative_to(dest)))
                continue
            out["made"].append(str(b.relative_to(dest)))
    except OSError as exc:
        out["error"] = "stopped: %s" % type(exc).__name__
    return out
