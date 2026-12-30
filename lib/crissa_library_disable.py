"""NOTHING PHONES OUT BY ITSELF (b31 S45, 26 Dec): a library's own usage reporter, switched off by the kit and said so.

mediapipe 1.x (the face finder in the presence and oracle programs) carries a usage reporter inside its one shared file,
libmediapipe.so: after a task starts it opens https://play.googleapis.com/log now and then and sends speed and call counts
(which task, its mode, start-up time, frames dropped, platform; Google says never the pictures). The library has no setting
for it ("build from source or block the host", Google, 6 Jul 2026). The kit therefore changes ONE thing in the installed
file: the 31 characters of that address become a same-length address on this computer that nothing listens on, so a report can only
go to a closed port of this computer. Nothing else in the file changes: the size, every other byte and the file's modes stay.

THE RULES (a refusal each, in the tests):
  - the file's SHA-256 is read first; only a build in TABLE is touched; an unknown build is refused and left alone (exit 2);
  - the change is made on a temporary copy, checked there (the one span differs, the rest is byte for byte), and put in place with
    os.replace after the original's modes are copied on; the original is kept as <file>.original-<sha8> beside it;
  - run again, it finds the disabled build and does nothing (idempotent);
  - `state()` is the cheap look the launcher takes before a start (size, the 31 bytes at the known offset); `verify()` is the full hash;
  - the result is read back BEFORE it is put in place: the temporary file's hash must be the table's `disabled` hash (S47);
  - it runs at every install of an environment that receives the library (`install_step`) and before every start of a program that
    loads it (`start_refusal`: an unknown build, or one that will not take, means the program is NOT started);
  - the User's own CRISSA_LIBRARY_TELEMETRY=1 lets the library report: nothing is disabled, and `restore` puts the kept original back
    (checked by hash; the kept `.original-<sha8>` copy stays, nothing is fetched again).

    python3 scripts/crissa-library-disable.py PATH            # apply; prints one line; exit 0 done / already, 2 unknown build
    python3 scripts/crissa-library-disable.py --check PATH    # exit 0 disabled, 1 original (reports), 2 unknown
    python3 scripts/crissa-library-disable.py --restore PATH  # the kept original back; exit 0 restored / already, 2 nothing to restore
Kept as a notice of change (Apache-2.0 section 4(b)): config/crissa-licences/THIRD-PARTY-NOTICES.md names this change.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
from pathlib import Path

HOST_OLD = b"https://play.googleapis.com/log"
HOST_NEW = b"https://127.0.0.1:9/log/no-send"          # this computer's port 9 (discard): nothing listens; same 31 bytes
assert len(HOST_OLD) == len(HOST_NEW) == 31

# build -> (sha256 of the original file, offset of HOST_OLD in it, size, sha256 of the same file with the address changed)
TABLE = {
    "mediapipe-1.1.0-linux-x86_64": {
        "file": "mediapipe/tasks/c/libmediapipe.so",
        "original": "ca660f1202863b069c04a7d064e02f944b149bbe303df5e7c3d5ea9a340923ee",
        "offset": 9837216,
        "size": 122008416,
        "disabled": "934363d59a6de8474b66c85e252741ebf9bc13d6ac372c91ad17beccd9cc522e",       # the file with only the address changed (measured 26 Dec on a copy)
    },
    # The player's own environment (.venv) holds mediapipe 1.2.3 on the owner's machine (S47, 26 Dec: found while preparing the install; the
    # oracle runs there when the presence module's environment is not installed). Row measured from that installed file on a copy, never
    # fetched; the same address, at its own offset.
    "mediapipe-1.2.3-linux-x86_64": {
        "file": "mediapipe/tasks/c/libmediapipe.so",
        "original": "7ce8b23159d3fd4e8b727e35afbfb35f3d45d6bde1ec11cc01c316b3bf469f63",
        "offset": 10095632,
        "size": 127908512,
        "disabled": "f5abae126f7816384f63d0370aa729cb89dbfc042a19e822c493b1afe0347f94",
    },
}


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _row_for(digest: str, table=None):
    for name, row in (TABLE if table is None else table).items():
        if digest == row["original"] or (row.get("disabled") and digest == row["disabled"]):
            return name, row
    return None, None


def state(path, table=None) -> str:
    """The cheap look (no full hash): 'disabled' | 'original' | 'unknown'. Reads 31 bytes at each known offset of the right size."""
    p = Path(path)
    try:
        size = p.stat().st_size
        for row in (TABLE if table is None else table).values():
            if size != row["size"]:
                continue
            with open(p, "rb") as f:
                f.seek(row["offset"])
                got = f.read(31)
            if got == HOST_NEW:
                return "disabled"
            if got == HOST_OLD:
                return "original"
    except OSError:
        pass
    return "unknown"


def verify(path, table=None) -> str:
    """The full look: the hash must be a build in the table (original or changed). 'disabled' | 'original' | 'unknown'."""
    try:
        d = sha256(path)
    except OSError:
        return "unknown"
    name, row = _row_for(d, table)
    if row is None:
        return "unknown"
    return "original" if d == row["original"] else "disabled"


def apply(path, table=None) -> str:
    """Change the address in the file at `path`. 'done' | 'already' | 'unknown' (an unknown build is never touched).
    The result is read back BEFORE it is put in place (S47): the temporary file is hashed and must be the table's `disabled`
    hash; anything else removes the temporary file and answers 'unknown' with the original untouched."""
    tab = TABLE if table is None else table
    p = Path(path)
    d = sha256(p)
    name, row = _row_for(d, tab)
    if row is None:
        return "unknown"
    if d != row["original"]:
        return "already"
    off = row["offset"]
    data = p.read_bytes()
    if data[off:off + 31] != HOST_OLD:
        return "unknown"
    new = data[:off] + HOST_NEW + data[off + 31:]
    assert len(new) == len(data)
    tmp = p.with_name(p.name + ".kit-tmp")
    try:
        tmp.write_bytes(new)
        if row.get("disabled") and sha256(tmp) != row["disabled"]:
            tmp.unlink(missing_ok=True)
            return "unknown"
        keep = _keep_path(p, d)
        if not keep.exists():
            shutil.copy2(p, keep)
        shutil.copymode(p, tmp)
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return "done"


def _keep_path(p: Path, digest: str) -> Path:
    return p.with_name(p.name + ".original-" + digest[:8])


def restore(path, table=None) -> str:
    """Put the kept original back (the User's own CRISSA_LIBRARY_TELEMETRY=1, or `--restore`). 'restored' | 'already' | 'unknown'.
    The kept copy is checked by its hash against the table's original first and is KEPT afterwards (nothing is fetched again);
    a file already original is 'already'; no kept copy, or one that does not match, leaves the file alone ('unknown')."""
    tab = TABLE if table is None else table
    p = Path(path)
    try:
        d = sha256(p)
    except OSError:
        return "unknown"
    name, row = _row_for(d, tab)
    if row is None:
        return "unknown"
    if d == row["original"]:
        return "already"
    keep = _keep_path(p, row["original"])
    try:
        if not keep.is_file() or sha256(keep) != row["original"]:
            return "unknown"
        tmp = p.with_name(p.name + ".kit-tmp")
        try:
            shutil.copyfile(keep, tmp)
            if sha256(tmp) != row["original"]:
                return "unknown"
            shutil.copymode(p, tmp)
            os.replace(tmp, p)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    except OSError:
        return "unknown"
    return "restored"


# ---- the install step and the start gate (S47) ---------------------------------------------------------------------------
# The libraries' own reporting is closed at every install and every start, and said so. The User's own switch lets it report.

SWITCH = "CRISSA_LIBRARY_TELEMETRY"
_SO = ("mediapipe", "tasks", "c", "libmediapipe.so")


def telemetry_on(env=None) -> bool:
    """True only when the User set CRISSA_LIBRARY_TELEMETRY to exactly 1: then the kit does not disable the reporter."""
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "0")).strip() == "1"


def mediapipe_files(prefixes) -> list:
    """The libmediapipe.so files that live under these environment folders (sorted, each once)."""
    out = []
    for pre in prefixes:
        base = Path(pre)
        for sp in sorted(base.glob("lib/python3*/site-packages")) + sorted(base.glob("Lib/site-packages")):
            f = sp.joinpath(*_SO)
            if f.is_file() and f not in out:
                out.append(f)
    return out


def _unknown_words(path) -> str:
    return ("This face library's usage reporting could not be disabled on this build (%s): the face programs do not start until it "
            "is, unless you turn CRISSA_LIBRARY_TELEMETRY on." % path)


def install_step(prefixes, log=print, env=None, table=None) -> list:
    """After the pip step of an environment: close the reporter in each libmediapipe.so there and record one line each in the
    install log. [(path, 'done' | 'already' | 'unknown' | 'left')]; an unknown build says so in plain words (the start then refuses
    the face programs); with the User's switch on the file is left as it came ('left')."""
    got = []
    for f in mediapipe_files(prefixes):
        if telemetry_on(env):
            log("library: %s left as it came: CRISSA_LIBRARY_TELEMETRY is on, so the face library may report its usage" % f)
            got.append((f, "left"))
            continue
        r = apply(f, table)
        if r == "unknown":
            log("library: " + _unknown_words(f))
        else:
            log("library: %s: usage reporting %s" % (f, "disabled by the kit (done)" if r == "done" else "already disabled (already)"))
        got.append((f, r))
    return got


def start_refusal(prefixes, env=None, table=None, apply_fn=None) -> str:
    """The cheap look before a face program starts: '' = start it; else ONE plain line saying why it is not started.
    disabled -> start; original -> apply once, look again; still not disabled (or an unknown build) -> refuse. With the User's
    switch on nothing is blocked and a disabled file gets its kept original back (best effort, never a refusal)."""
    ap = apply if apply_fn is None else apply_fn
    on = telemetry_on(env)
    for f in mediapipe_files(prefixes):
        st = state(f, table)
        if on:
            if st == "disabled":
                restore(f, table)
            continue
        if st == "disabled":
            continue
        if st == "original":
            try:
                ap(f, table)
            except OSError:
                pass
            st = state(f, table)
            if st == "disabled":
                continue
        return _unknown_words(f)
    return ""


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in a
    undo = "--restore" in a
    a = [x for x in a if x not in ("--check", "--restore")]
    if len(a) != 1:
        print("usage: crissa-library-disable.py [--check | --restore] PATH-TO-libmediapipe.so")
        return 64
    if undo:
        r = restore(a[0])
        print("%s: %s" % (a[0], {"restored": "the original is back (the library may report its usage again)",
                                  "already": "already the original",
                                  "unknown": "left alone: no kept original that matches, or an unknown build"}[r]))
        return 2 if r == "unknown" else 0
    if check:
        s = verify(a[0])
        print("%s: %s" % (a[0], s))
        return {"disabled": 0, "original": 1}.get(s, 2)
    r = apply(a[0])
    print("%s: %s" % (a[0], {"done": "usage reporter disabled by the kit", "already": "already disabled",
                              "unknown": "unknown build: left alone"}[r]))
    return 2 if r == "unknown" else 0


if __name__ == "__main__":
    raise SystemExit(main())
