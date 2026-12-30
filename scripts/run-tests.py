#!/usr/bin/env python3
"""Run every test file in its own pytest process, a few at a time, and sum them up (what CI runs).

Several modules are loaded under two names (a module's own package and the Wall's copy, a script by path and by
import), so one process for the whole suite lets one file's import shadow another's. One process per file is how
the suite is proven. usage: python scripts/run-tests.py [-j N] [pytest args...]   exit 0 = every file green

A file that times real processes against the wall clock (an end-to-end test of the voice's release path) says so with a
line `CI_SERIAL = True` at the start of a line in its source: it runs ALONE, after the parallel files, so the load of
the others never moves its clock (2026-11-28: 1.0.23's CI went red on such a file under -j 4, 3 of 3 green alone).

Each file has a time limit (default 1800 seconds; the environment variable CRISSA_TEST_FILE_TIMEOUT sets another). A file
that passes it is stopped, named in a plain message and counted red, so one stuck file never hangs the whole run.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_SUMMARY = re.compile(r"^[= ]*(?:\d+ \w+(?:, )?)+(?: \([^)]*\))? in [\d.]+s\b")


def summary_line(out: str) -> str:
    """pytest's summary line ('3 passed, 1 skipped in 0.5s'), wherever it sits in the output: a green file that
    prints after its summary must still count (1.0.24: 6284 counted against 6302 passed)."""
    found = ""
    for line in out.splitlines():
        if _SUMMARY.match(line.strip()):
            found = line
    return found


def count(out: str, kind: str) -> int:
    m = re.search(r"(\d+) %s" % ("error" if kind == "errors" else kind), summary_line(out))
    return int(m.group(1)) if m else 0


def file_timeout() -> int:
    try:
        return max(1, int(os.environ.get("CRISSA_TEST_FILE_TIMEOUT", "1800")))
    except ValueError:
        return 1800


def main(argv: list[str]) -> int:
    jobs = os.cpu_count() or 2
    if argv[:1] == ["-j"]:
        jobs, argv = int(argv[1]), argv[2:]
    files = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "tests").rglob("test_*.py"))
    serial = [f for f in files if re.search(r"(?m)^CI_SERIAL = True\b", (ROOT / f).read_text(encoding="utf-8", errors="replace"))]
    files = [f for f in files if f not in serial]

    def one(f: str) -> tuple[str, int, str]:
        limit = file_timeout()
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", f, "-o", "addopts=", "-q", "-p", "no:cacheprovider", *argv],
                               cwd=ROOT, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            return f, 124, "%s: stopped, it passed its time limit of %d seconds (CRISSA_TEST_FILE_TIMEOUT sets another)\n" % (f, limit)
        return f, r.returncode, (r.stdout + r.stderr)

    totals = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    bad = []

    def results():
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            yield from ex.map(one, files)
        for f in serial:                                  # alone, after the pool: nothing else is running
            yield one(f)

    for f, rc, out in results():
        for k in totals:
            totals[k] += count(out, k)
        if rc not in (0, 5):
            bad.append(f)
            print(out, end="")
    print("%d files (%d alone): %d passed, %d failed, %d errors, %d skipped" % (
        len(files) + len(serial), len(serial), totals["passed"], totals["failed"], totals["errors"], totals["skipped"]))
    if bad:
        print("red: " + ", ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
