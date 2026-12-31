#!/usr/bin/env python3
"""Copy the example office (an invented investment office, an invented law office, and an invented outpatient clinic, with demo folders and invented demo papers)
to a folder of your own, as a pattern to amend. Never overwrites a file: one that is already there is skipped and named.
No network; standard library only.

    python3 scripts/example-office-install.py --to ~/Documents [--office finance|legal|medical|both|all]

It makes <folder>/Example-Office. (b31 12-28, CRISSA_WORKSPACE_PAGES; b32 +medical.)"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "modules" / "ear" / "crissa_bridge")]       # the source tree, or a kit's vendored copy
import crissa_example_office as E  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--to", required=True, help="the folder to make Example-Office in")
    ap.add_argument("--office", choices=("finance", "legal", "medical", "both", "all"), default="both")
    a = ap.parse_args(argv)
    res = E.install(E.source_root(ROOT), Path(a.to).expanduser(), a.office)
    if res["error"]:
        print("Nothing more was done: %s" % res["error"])
        return 1
    for f in res["made"]:
        print("made    %s" % f)
    for f in res["skipped"]:
        print("skipped %s (already there; not overwritten)" % f)
    print("%d files made, %d skipped, in %s" % (len(res["made"]), len(res["skipped"]), Path(a.to).expanduser() / E.TOP))
    return 0


if __name__ == "__main__":
    sys.exit(main())
