"""THE PINNED DOWNLOADS (build 31, job K9; share AUDIT-20261223-outbound-roads.md items 3b and 6).

Three roads fetched something that was not tied to a tested version: the app's own Python packages (scripts/crissa.py),
the aligner's micromamba and model files (lib/crissa_aligner.py), and the Krew box's pull of a model (the huggingface_hub
library it installs, and the repository typed). Each now reads its address, its version and its sha256 from ONE place,
config/tested-pulls.json, key "tool_pulls" (a separate key: the engine and brain readers never see these rows).

A ROW: {"id", "kind": "pip" | "archive" | "hf-files" | "pip-lib", "address", "version", "sha256", ...}
  - "sha256": null means the version is pinned and the fingerprint was not computable offline. The row is LISTED in
    RESULT-20261224-b31-pulls-pinned.md so the foreman fills it from a real pull. A null fingerprint is never a pass: the road
    says so in its "From:" line ("version pinned, no fingerprint yet"). A given fingerprint that does not match refuses the
    file (it is deleted, nothing is used).

PER PYTHON (build 31, L8): a pip row may carry "by_python": [{"python": "3.12" | "3.11-3.13" | ">=3.12", "version", "sha256": null | [wheel
  hashes of THAT Python only], "why"}]. The row is chosen by the Python the app's environment really runs (its pyvenv.cfg; python_matches,
  for_python, venv_python_version), so one row can never strand an older Python (numpy 2.5 needs 3.12; 3.11 gets its own). A Python no
  entry covers, or an entry whose version is null (a row that could not be proven from files on this disk, with its "why"), gets the
  earlier install (the plain name) and one plain line (no_row_line): never a stop, whatever the switch says.

EVERY ROAD: obeys CRISSA_OFFLINE (refuses before any call), says "From: <address>" before it fetches, and has a kill switch
that gives back the earlier road:
  CRISSA_PINNED_APP_PACKAGES, CRISSA_PINNED_ALIGNER, CRISSA_PINNED_KREW_PULL: 0 = the earlier road, silent;
  "report" = SHIPPED VALUE: the earlier road runs unchanged and a line says what the pinned road would have done; 1 = act.
  CRISSA_KREW_PULL_UNLISTED=refuse   (default: report)  a model repository that is not on the tested list: reported in the
                                     status line as unverified; "refuse" stops it. Ships REPORT-ONLY.
Test override: CRISSA_PINNED_PULLS_LIST (another list file). Pure stdlib."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST_FILE = ROOT / "config" / "tested-pulls.json"
_OFF = ("0", "off", "false", "no")
_ON = ("1", "on", "true", "yes")
SWITCHES = {"app_packages": "CRISSA_PINNED_APP_PACKAGES", "aligner": "CRISSA_PINNED_ALIGNER",
            "krew_pull": "CRISSA_PINNED_KREW_PULL"}


def _env(env=None):
    return os.environ if env is None else env


def mode(road: str, env=None) -> str:
    """The road's switch: "0" = the earlier road, silent; "report" = THE SHIPPED VALUE: the earlier road runs exactly as before
    and one plain line says what the pinned road WOULD have done; "1" = act (pinned version, fingerprint refusal)."""
    e = _env(env)
    raw = {"app_packages": e.get("CRISSA_PINNED_APP_PACKAGES", "report"),          # one literal read each: the switch list sees them
           "aligner": e.get("CRISSA_PINNED_ALIGNER", "report"),
           "krew_pull": e.get("CRISSA_PINNED_KREW_PULL", "report")}[road]
    v = str(raw).strip().lower()
    if v in _OFF:
        return "0"
    return "1" if v in _ON else "report"


def acts(road: str, env=None) -> bool:
    return mode(road, env) == "1"


def reporting(road: str, env=None) -> bool:
    return mode(road, env) == "report"


def would(line: str, env=None) -> None:
    """One plain line, printed and appended to the pinned-pulls log (<home>/logs/pinned-pulls.log; test override
    CRISSA_PINNED_PULLS_LOG). Never raises."""
    print(line, flush=True)
    try:
        e = _env(env)
        if e.get("CRISSA_PINNED_PULLS_LOG"):
            lp = Path(e["CRISSA_PINNED_PULLS_LOG"])
        else:
            import crissa_home
            lp = Path(crissa_home.HOME) / "logs" / "pinned-pulls.log"
        lp.parent.mkdir(parents=True, exist_ok=True)
        import time
        with open(lp, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except Exception:  # noqa: BLE001
        pass


def compare_line(what: str, pinned_version, got_version, sha, got_sha) -> str:
    """The would-have line for one pull: pinned version against what was really fetched / installed, and the fingerprint."""
    if not sha:
        fp = "no fingerprint yet"
    else:
        fp = "fingerprint matches" if got_sha and got_sha.lower() == str(sha).lower() else "fingerprint DOES NOT MATCH"
    return "pinned road would use %s %s; the earlier road got %s; %s" % (what, pinned_version or "(no row)", got_version or "(not read)", fp)


def offline(env=None) -> bool:
    return str(_env(env).get("CRISSA_OFFLINE") or "").strip().lower() in _ON


def offline_refusal(what: str, address: str, env=None) -> str:
    """"" when the call may go; else one plain sentence (offline mode is on)."""
    if offline(env):
        return "offline mode is on: %s would reach %s" % (what, address)
    return _one_question(address, what, _env(env))     # build 31: then the one question (kill-search, the Office lock)


def _one_question(url: str, what: str, env=None) -> str:
    """Build 31: the one outbound question (lib/crissa_egress.refusal): "" = go, else the plain sentence. Opens nothing."""
    import sys as _sys  # noqa: PLC0415
    _lib = str(Path(__file__).resolve().parent)
    if _lib not in _sys.path:
        _sys.path.insert(0, _lib)
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.refusal(url, what, env=env)


def rows(env=None, path=None) -> dict:
    p = Path(path or _env(env).get("CRISSA_PINNED_PULLS_LIST") or LIST_FILE)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for r in (d.get("tool_pulls") or []) if isinstance(d, dict) else []:
        if isinstance(r, dict) and r.get("id"):
            out[str(r["id"])] = r
    return out


def row(rid: str, env=None, path=None) -> dict | None:
    return rows(env, path).get(rid)


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint_note(sha) -> str:
    return "fingerprint checked" if sha else "version pinned, no fingerprint yet"


def verify_file(path, sha) -> tuple:
    """(ok, why). A null fingerprint passes with the note; a wrong one deletes the file and refuses."""
    if not sha:
        return True, fingerprint_note(sha)
    got = sha256_file(path)
    if got.lower() != str(sha).lower():
        try:
            Path(path).unlink()
        except OSError:
            pass
        return False, "the file's fingerprint does not match the tested list (%s…); it was removed and not used" % got[:12]
    return True, fingerprint_note(sha)


def from_line(address: str, note: str = "") -> str:
    return "From: %s%s" % (address, (" (%s)" % note) if note else "")


# ---- the app's Python packages ----------------------------------------------------------------------------------------

def _norm(name: str) -> str:
    return name.split("==")[0].strip().lower().replace("_", "-")


def python_matches(span: str, py) -> bool:
    """Does a row's "python" span cover this interpreter (major, minor)? Forms: "3.12", "3.11-3.13", ">=3.12". Anything else
    covers nothing."""
    try:
        m = re.fullmatch(r"\s*(>=)?\s*3\.(\d+)\s*(?:-\s*3\.(\d+))?\s*", str(span))
        if not m or (m.group(1) and m.group(3)):
            return False
        lo = int(m.group(2))
        hi = int(m.group(3)) if m.group(3) else lo
        major, minor = int(py[0]), int(py[1])
        return major == 3 and lo <= minor and (True if m.group(1) else minor <= hi)
    except (TypeError, ValueError, IndexError):
        return False


def venv_python_version(vpy) -> tuple:
    """(major, minor) of the Python a virtual environment really runs: read from its pyvenv.cfg ("version = 3.12.3"; the
    environment may be older than the Python running the launcher). Falls back to the running interpreter."""
    try:
        cfg = Path(vpy).parent.parent / "pyvenv.cfg"        # NOT resolved: a venv's python is a link to the base interpreter
        for ln in cfg.read_text(encoding="utf-8").splitlines():
            k, _, v = ln.partition("=")
            if k.strip() in ("version", "version_info"):
                m = re.match(r"\s*(\d+)\.(\d+)", v)
                if m:
                    return int(m.group(1)), int(m.group(2))
    except (OSError, ValueError):
        pass
    return tuple(sys.version_info[:2])


def for_python(rw: dict, py) -> dict:
    """The row as this Python sees it. A row with "by_python" yields the entry that covers `py` (its version and sha256 laid
    over the row, "python_row" naming the span); no entry covers it, or the entry is null (not provable): version None and
    "python_missing" True, so the road uses the earlier install and says so, never a stop. A row without "by_python" applies to
    every Python as before."""
    by = rw.get("by_python")
    if not by:
        return rw
    out = {k: v for k, v in rw.items() if k != "by_python"}
    for e in by:
        if isinstance(e, dict) and python_matches(e.get("python", ""), py):
            out["version"] = e.get("version")
            out["sha256"] = e.get("sha256")
            out["python_row"] = str(e["python"])
            if not out["version"]:
                out["python_missing"] = True
                out["sha256"] = None
                out["why"] = e.get("why") or ""
            return out
    out.update(version=None, sha256=None, python_missing=True, why="no row covers this Python")
    return out


def no_row_line(rw: dict, py) -> str:
    return ("no tested version of %s for Python %d.%d%s; the earlier install is used (nothing is stopped)"
            % (rw.get("package"), py[0], py[1], (" (%s)" % rw["why"]) if rw.get("why") else ""))


def pip_pins(names, env=None, path=None, py=None) -> list:
    """The pip spec for each name: `name==version` from its row, chosen by the Python (`py` = (major, minor); default the
    running interpreter). A name with no row, or whose row has no version for this Python, stays as it was asked. Returns
    [(spec, row_or_None)]; a row with no version for this Python carries version None and python_missing True."""
    py = tuple(py) if py else tuple(sys.version_info[:2])
    by = {_norm(r.get("package", "")): r for r in rows(env, path).values() if r.get("kind") == "pip"}
    out = []
    for n in names:
        r = by.get(_norm(n))
        r = for_python(r, py) if r else None
        out.append(("%s==%s" % (r["package"], r["version"]) if r and r.get("version") else n, r))
    return out


def pip_address(rw: dict) -> str:
    return "%s/project/%s/%s/" % (str(rw.get("address") or "https://pypi.org").rstrip("/"), rw["package"], rw["version"])


def installed_version_ok(version_of, pinned: list) -> tuple:
    """After an install: every pinned package's installed version equals its row. `version_of(name)` -> str|None."""
    for spec, rw in pinned:
        if rw and rw.get("version") and version_of(rw["package"]) != str(rw["version"]):
            return False, "%s is installed at a version other than the tested %s" % (rw["package"], rw["version"])
    return True, ""


# ---- the Krew box's pull ----------------------------------------------------------------------------------------------

def hub_lib_spec(env=None, path=None) -> tuple:
    """("huggingface_hub==X", row) or ("huggingface_hub", None) when no row."""
    r = row("pip-huggingface-hub", env, path)
    if r and r.get("version"):
        return "%s==%s" % (r["package"], r["version"]), r
    return "huggingface_hub", None


def tested_model(repo: str, env=None, path=None) -> dict | None:
    """The brain row of config/tested-pulls.json for this repository, or None (a typed repository is then unverified)."""
    p = Path(path or _env(env).get("CRISSA_PINNED_PULLS_LIST") or LIST_FILE)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    extra = str(_env(env).get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() in ("1", "true", "yes", "on")
    for r in (d.get("pulls") or []) if isinstance(d, dict) else []:
        if isinstance(r, dict) and r.get("extra") and not extra:       # (build 31, S83 mend) rows not offered are not tested rows
            continue
        if (isinstance(r, dict) and r.get("kind") == "brain" and str(r.get("repo") or "").lower() == repo.lower()
                and r.get("revision")):
            return r
    return None


def verify_snapshot(folder, rw: dict) -> tuple:
    """Every listed file of a brain row that carries a sha256 matches (size too when listed). (ok, why); a mismatch names the
    file. Files with no listed fingerprint are counted, not failed."""
    unchecked = 0
    for f in rw.get("files") or []:
        if not isinstance(f, dict) or not f.get("path"):
            continue
        p = Path(folder) / f["path"]
        if not p.is_file():
            return False, "%s is missing from the pulled files" % f["path"]
        if f.get("size") and p.stat().st_size != int(f["size"]):
            return False, "%s is not the tested size" % f["path"]
        if not f.get("sha256"):
            unchecked += 1
            continue
        if sha256_file(p).lower() != str(f["sha256"]).lower():
            return False, "%s does not match the tested fingerprint" % f["path"]
    return True, ("%d file(s) have no listed fingerprint" % unchecked) if unchecked else "fingerprints checked"
