"""No raw group signal outside lib/crissa_procgroup.py (b30, 12-18).

`os.killpg(pid, sig)` with a pid of 1 is `kill(-1, sig)`: every process of the account (it ended the desktop twice on 12-18).
Every group is signalled through lib/crissa_procgroup (own_group at the spawn, signal_group, end_group, stop_now). This test
fails when a new raw `os.killpg(` or `os.kill(-` appears in lib/, modules/ or scripts/ outside the helper and the short
allow-list below, each entry with its reason."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = re.compile(r"os\.killpg\(|os\.kill\(\s*-")

HELPER = ROOT / "lib" / "crissa_procgroup.py"

ALLOWED = {
    "lib/crissa_procgroup.py": "the one place: it checks pgid > 1 and not the caller's own group before every call",
    "scripts/crissa-align.py": "the server ends its OWN group, which it leads itself (getpgrp() == getpid()), and only when pid > 1",
}


def _tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "lib", "modules", "scripts"], cwd=ROOT, capture_output=True, text=True,
                         timeout=60).stdout
    return [p for p in out.splitlines() if p.endswith((".py", "house-mode", ".sh")) or "." not in Path(p).name]


def test_no_raw_group_signal_outside_the_helper():
    bad = []
    for rel in _tracked():
        if rel in ALLOWED:
            continue
        path = ROOT / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        # 12-24, the build of 30: a kit carries the helper again inside each module that needs it (the packages file's copies,
        # modules/<m>/<pkg>/<helper>.py). A byte-equal copy of the helper IS the helper; an edited one is flagged like any file.
        if Path(rel).name == HELPER.name and text == HELPER.read_text(encoding="utf-8"):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            code = line.split("#", 1)[0]
            if RAW.search(code):
                bad.append(f"{rel}:{n}: {line.strip()[:110]}")
    assert not bad, ("a raw group signal: use lib/crissa_procgroup (own_group at the spawn, signal_group, end_group, "
                     "stop_now)\n" + "\n".join(bad))


def test_every_allow_listed_file_still_has_a_reason_and_exists():
    for rel, why in ALLOWED.items():
        assert why.strip()
        assert (ROOT / rel).is_file(), rel


def test_the_helper_checks_before_every_raw_call():
    src = (ROOT / "lib" / "crissa_procgroup.py").read_text(encoding="utf-8")
    calls = [ln.strip() for ln in src.splitlines() if ln.strip().startswith("os.killpg(")]
    assert calls == ["os.killpg(g, sig)", "os.killpg(g, 0)"], calls          # the signal in signal_group and the probe (signal 0) in group_alive


def test_a_byte_equal_copy_of_the_helper_is_let_through_and_an_edited_one_is_not(tmp_path, monkeypatch):
    """The kit's module copies of the helper pass; a copy with one more raw call does not."""
    import sys
    me = sys.modules[__name__]
    (tmp_path / "lib").mkdir()
    (tmp_path / "modules" / "m").mkdir(parents=True)
    src = HELPER.read_text(encoding="utf-8")
    (tmp_path / "lib" / HELPER.name).write_text(src, encoding="utf-8")
    (tmp_path / "modules" / "m" / HELPER.name).write_text(src, encoding="utf-8")
    monkeypatch.setattr(me, "ROOT", tmp_path)
    monkeypatch.setattr(me, "HELPER", tmp_path / "lib" / HELPER.name)
    monkeypatch.setattr(me, "_tracked", lambda: ["lib/" + HELPER.name, "modules/m/" + HELPER.name])
    test_no_raw_group_signal_outside_the_helper()
    (tmp_path / "modules" / "m" / HELPER.name).write_text(src + "\nos.killpg(7, 9)\n", encoding="utf-8")
    try:
        test_no_raw_group_signal_outside_the_helper()
    except AssertionError as e:
        assert "modules/m/" in str(e)
    else:
        raise AssertionError("an edited copy of the helper was let through")
