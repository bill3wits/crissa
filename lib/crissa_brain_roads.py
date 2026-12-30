"""HOW EACH BRAIN IS STARTED AND STOPPED ON THIS COMPUTER: one stored description, a stop / start pair per brain (build 31).

WHY (the User 12-07: "I just tried to start Thinking Machines from The CP toggle", "not wired I guess"; "Please tell me
why you didn't manage a simple start script toggle?"). The kit ships no engine: a brain on this computer is whatever
server the person runs, very often a kept container. Until now the kit knew ONE thing about it, a single start command
for the boot (<state home>/brain-start.json), and the Control Panel's Switch had one road of its own, a restart of a
brain service that never stops a brain started another way. So on such a computer the honest Switch could only refuse,
and the brain a boot started was a command nothing else read.

THE STORE: <state home>/brain-roads.json, written by this module only (the one door), read by the boot order
(lib/crissa_brain_order.py) and by the brain card and its Switch (lib/crissa_panel_brain.py):

    {"boot": "qwen4",
     "brains": {"qwen4": {"start": ["docker", "start", "my-qwen4"], "stop": ["docker", "stop", "-t", "20", "my-qwen4"]},
                "qwen":  {"start": "docker start my-27b",          "stop": "docker stop -t 20 my-27b"}}}

  A key is a brain as the card lists it (the choice's id), or, for a brain that is no listed choice, its model folder's
  name. A command is a list of words, or one line that is split into words; it is run WITHOUT a shell, with a time
  limit, and must return when the start or the stop has been asked for (a container tool's start, a service manager's
  start). `boot` names the brain a boot starts. Naming a command here is the person's permission to run it: nothing is
  fetched, nothing else is started, and no command ever comes from a page or a request, only from this file.
  A row with only one half is said as a problem: a boot can still use its start, the Switch needs the whole pair (the
  stop is how a failed switch is put back).

THE OLD FORM stays readable: brain-start.json {"command": [...]} and CRISSA_BRAIN_START are read exactly as before by the
boot order. `adopt` copies the old command into the store as the start of the brain the person names.

THE SWITCH'S ROAD, from the pairs (plan(); run by lib/crissa_panel_brain.run_swap): stop the brain serving now by ITS
stored stop, wait until its server has left the card and the port, start the target by its stored start, wait until the
TARGET's own model is the one answering, run the brain test; on any failure stop the target and start the old brain
again. After a pass the store's `boot` is the brain switched to, so the choice survives a boot.

THE SWITCH: CRISSA_BRAIN_SWAP_ROAD = report (shipped; any unknown word) | 1 | 0.
  report  nothing is run from the store. The card shows the stored pairs, which brain a boot starts and what a press
          WOULD run, command by command; the boot order runs the old form and its record says what the store would run.
  1       the Switch uses the stored pairs as its road and the boot order starts the store's boot brain.
  0       the store is not read: the card, the Switch and the boot order are as they were.

No text a person reads here says a pronoun for the agent. Nothing here guesses a command: a stop is worked out from a
start only by `adopt`, only for the two plain forms, and it is shown.

A person at a terminal (the one door's hand):
    python3 crissa_brain_roads.py show
    python3 crissa_brain_roads.py set KEY --start "COMMAND" --stop "COMMAND"
    python3 crissa_brain_roads.py boot KEY
    python3 crissa_brain_roads.py adopt KEY          (brain-start.json's command becomes KEY's start, and the boot brain)
    python3 crissa_brain_roads.py forget KEY
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

SWITCH_ENV = "CRISSA_BRAIN_SWAP_ROAD"
ROOM_ENV = "CRISSA_BRAIN_SWAP_ROOM"
WAIT_ENV = "CRISSA_BRAIN_SWAP_WAIT"
STORE = "brain-roads.json"
OLD_FORM = "brain-start.json"
RUN_TIMEOUT_S = 180.0
_TRUE = ("1", "on", "true", "yes", "act")
_FALSE = ("0", "off", "false", "no")


def _three(v: str) -> str:
    v = str(v or "").strip().lower()
    return "act" if v in _TRUE else ("off" if v in _FALSE else "report")


def mode(env=None) -> str:
    """"act" | "report" | "off". Read per call."""
    e = os.environ if env is None else env
    # report (shipped) | 1 | 0: at 1 the brain card's Switch stops and starts brains by the stored pairs and a boot starts the stored boot brain; report = shown, never run
    return _three(e.get("CRISSA_BRAIN_SWAP_ROAD", "report"))


def acts(env=None) -> bool:
    return mode(env) == "act"


def room_mode(env=None) -> str:
    """"act" | "report" | "off": may a swap refuse to start a target for which the card has no room?"""
    e = os.environ if env is None else env
    # report (shipped) | 1 | 0: at 1 a swap does not start a target whose measured need is more than the card has free after the stop; report = recorded, the swap goes on
    return _three(e.get("CRISSA_BRAIN_SWAP_ROOM", "report"))


def wait_mode(env=None) -> str:
    """"act" | "report" | "off": mid-swap turn guard (text only), phase pause clips, and background-job wait in quiet wait."""
    e = os.environ if env is None else env
    # report (shipped) | 1 | 0: at 1 mid-swap turns get a text notice (no voice), each phase asks for one silent pause clip, and the quiet wait also waits on open jobs; report = logged only, nothing seen or heard changes
    return _three(e.get("CRISSA_BRAIN_SWAP_WAIT", "report"))


def wait_acts(env=None) -> bool:
    return wait_mode(env) == "act"


def _home(home=None) -> Path:
    if home:
        return Path(home)
    import crissa_home  # noqa: PLC0415
    return Path(crissa_home.home())


def store_path(home=None) -> Path:
    return _home(home) / STORE


# ---- the read --------------------------------------------------------------------------------------------------------
def _argv(v) -> list:
    """A stored command as a list of words ([] = none, or not a command)."""
    if isinstance(v, str):
        try:
            v = shlex.split(v)
        except ValueError:
            return []
    if isinstance(v, list) and v and all(isinstance(x, str) and x for x in v):
        return list(v)
    return []


def show(argv) -> str:
    """One command as a person reads it."""
    return shlex.join([str(x) for x in (argv or [])])


def load(home=None) -> dict:
    """{"exists", "boot", "brains": {key: {"start": [..], "stop": [..], "whole": bool}}, "problems": [one sentence each]}.
    Never raises; a file that cannot be read gives no rows and says so."""
    out = {"exists": False, "boot": "", "brains": {}, "problems": []}
    p = store_path(home)
    if not p.is_file():
        return out
    out["exists"] = True
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        rows = d.get("brains") if isinstance(d, dict) else None
        if not isinstance(rows, dict):
            raise ValueError("no brains")
    except (OSError, ValueError):
        out["problems"].append('%s could not be read as {"brains": {name: {"start": command, "stop": command}}}: nothing in it is used' % STORE)
        return out
    for key, r in rows.items():
        key = str(key).strip()
        if not key or not isinstance(r, dict):
            out["problems"].append("%s: the entry %s is not a start and stop pair" % (STORE, key or "(no name)"))
            continue
        start, stop = _argv(r.get("start")), _argv(r.get("stop"))
        if not start and not stop:
            out["problems"].append("%s: %s has no command that can be read" % (STORE, key))
            continue
        if not (start and stop):
            out["problems"].append("%s: %s has a %s command but no %s command, so the switch cannot use it"
                                   % (STORE, key, "start" if start else "stop", "stop" if start else "start"))
        out["brains"][key] = {"start": start, "stop": stop, "whole": bool(start and stop)}
    out["boot"] = str(d.get("boot") or "").strip()
    return out


def row_of(store: dict, keys) -> tuple:
    """(key, row) of the first of `keys` that names a stored row (a name is matched whatever its case); (None, None)."""
    rows = (store or {}).get("brains") or {}
    low = {k.lower(): k for k in rows}
    for k in keys or []:
        hit = low.get(str(k or "").strip().lower())
        if hit:
            return hit, rows[hit]
    return None, None


def boot_start(home=None, store: dict | None = None) -> dict | None:
    """The stored boot brain's start: {"key", "command"}; None when the store names no boot brain or it has no start."""
    s = load(home) if store is None else store
    key, r = row_of(s, [s.get("boot")]) if s.get("boot") else (None, None)
    if r is None or not r["start"]:
        return None
    return {"key": key, "command": list(r["start"])}


# ---- the plan of one switch ----------------------------------------------------------------------------------------------
def plan(store: dict, *, target_keys, target_label: str, answering, old_keys=None, old_label: str = "", old_name: str = "") -> dict:
    """What a press would run to swap the brain serving now for the target, from the stored pairs.
    answering: True / False = a brain answers now or none does; None = that could not be read.
    old_keys: the names the serving brain may be stored under ([] = it answers and which model it is cannot be told);
    old_label: the name a person knows it by (the card's label); old_name: its model folder's name (said in a refusal).
    -> {"ok", "why", "stored", "target", "old", "steps": [{"do", "brain", "argv"}], "back": [...], "lines": [text]}"""
    out = {"ok": False, "why": "", "stored": bool((store or {}).get("brains")), "target": None, "old": None,
           "steps": [], "back": [], "lines": []}
    tkey, trow = row_of(store, target_keys)
    if trow is None or not trow["whole"]:
        out["why"] = ("No start and stop pair is stored for %s on this computer (%s), so it cannot be switched to from here. "
                      "Nothing was changed." % (target_label, STORE))
        return out
    out["target"] = tkey
    okey = orow = None
    if answering is None:
        out["why"] = "Which brain answers now could not be read, so nothing can be stopped or started from here. Nothing was changed."
        return out
    if answering:
        if not old_keys:
            out["why"] = ("A brain answers now, but which model it is cannot be told, so its stored stop command cannot be "
                          "chosen. Nothing was changed.")
            return out
        okey, orow = row_of(store, old_keys)
        if orow is None or not orow["whole"]:
            out["why"] = ("No start and stop pair is stored for the brain answering now (%s) on this computer (%s), so the "
                          "switch cannot stop it to start another. Nothing was changed." % (old_name or old_label or "unknown", STORE))
            return out
        out["old"] = okey
    steps, lines = [], []
    if orow is not None:
        steps.append({"do": "stop", "brain": old_label, "argv": list(orow["stop"])})
        lines.append("Stop %s: %s" % (old_label, show(orow["stop"])))
    else:
        lines.append("No brain answers now: nothing is stopped.")
    steps.append({"do": "wait_card", "brain": old_label, "argv": []})
    lines.append("Wait until that server has left the card and its port." if orow is not None
                 else "Check that no server is on the card at the brain's port.")
    steps.append({"do": "start", "brain": target_label, "argv": list(trow["start"])})
    lines.append("Start %s: %s" % (target_label, show(trow["start"])))
    steps.append({"do": "test", "brain": target_label, "argv": []})
    lines.append("Wait until %s is the brain answering, then run the brain test." % target_label)
    back = [{"do": "stop", "brain": target_label, "argv": list(trow["stop"])}]
    tail = show(trow["stop"])
    if orow is not None:
        back.append({"do": "start", "brain": old_label, "argv": list(orow["start"])})
        tail += ", then " + show(orow["start"])
    lines.append("If the start, the check or the test fails: %s." % tail)
    out.update(ok=True, steps=steps, back=back, lines=lines)
    return out


# ---- running one stored command ----------------------------------------------------------------------------------------
def run_cmd(argv, timeout: float = RUN_TIMEOUT_S) -> tuple:
    """One stored command: no shell, no input, a time limit. -> (exit code, its last words). 127 = the command was not
    found, 124 = it did not finish in time, 126 = it could not be run. Its words go to a scratch file, not a pipe, so a
    start that leaves a server running behind it still returns."""
    argv = [str(x) for x in (argv or [])]
    if not argv:
        return 126, "no command"
    try:
        with tempfile.TemporaryFile() as f:
            try:
                p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, check=False)  # noqa: S603
            except subprocess.TimeoutExpired:
                return 124, "the command did not finish in %s s" % ("%g" % timeout)
            f.seek(0)
            return p.returncode, f.read(200000).decode("utf-8", "replace").strip()[-400:]
    except FileNotFoundError:
        return 127, "the command was not found: %s" % argv[0]
    except OSError as e:
        return 126, "the command could not be run: %s" % type(e).__name__


# ---- the one door: every write of the store ----------------------------------------------------------------------------
def _write(home, store: dict) -> None:
    p = store_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    d = {"boot": str(store.get("boot") or ""),
         "brains": {k: {"start": list(r.get("start") or []), "stop": list(r.get("stop") or [])}
                    for k, r in (store.get("brains") or {}).items()}}
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
            f.write("\n")
        os.chmod(tmp, 0o600)                                  # commands this computer will run: the person's own file
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def set_pair(home, key: str, start, stop) -> dict:
    """Store (or replace) one brain's pair. An empty half is refused: a pair is both."""
    key = str(key or "").strip()
    a, b = _argv(start), _argv(stop)
    if not key:
        return {"ok": False, "why": "No brain was named."}
    if not a or not b:
        return {"ok": False, "why": "A pair is a start command and a stop command; one of them could not be read."}
    s = load(home)
    s["brains"][key] = {"start": a, "stop": b}
    _write(home, s)
    return {"ok": True, "key": key, "start": a, "stop": b}


def set_boot(home, key: str) -> dict:
    """Name the brain a boot starts ('' = none: the old form, if any, is used)."""
    s = load(home)
    key = str(key or "").strip()
    if key:
        hit, r = row_of(s, [key])
        if r is None or not r["start"]:
            return {"ok": False, "why": "No start command is stored for %s, so a boot cannot start it." % key}
        key = hit
    if s["boot"] == key and s["exists"]:
        return {"ok": True, "boot": key, "changed": False}
    s["boot"] = key
    _write(home, s)
    return {"ok": True, "boot": key, "changed": True}


def forget(home, key: str) -> dict:
    s = load(home)
    hit, _ = row_of(s, [key])
    if hit is None:
        return {"ok": False, "why": "Nothing is stored for %s." % key}
    s["brains"].pop(hit)
    if s["boot"] == hit:
        s["boot"] = ""
    _write(home, s)
    return {"ok": True, "key": hit}


def derive_stop(start) -> list:
    """The stop that undoes a PLAIN start: `<container tool> start NAME` -> `<tool> stop NAME`; `systemctl [--user] start
    UNIT` -> `systemctl [--user] stop UNIT`. Anything else gives [] (never guessed). Used by adopt() only, and shown."""
    a = _argv(start)
    if len(a) == 3 and Path(a[0]).name in ("docker", "podman", "nerdctl") and a[1] == "start" and not a[2].startswith("-"):
        return [a[0], "stop", a[2]]
    if a and Path(a[0]).name == "systemctl" and a.count("start") == 1 and len(a) in (3, 4):
        rest = [x for x in a[1:] if x != "start"]
        if all(x == "--user" for x in rest[:-1]) and not rest[-1].startswith("-"):
            return [("stop" if x == "start" else x) for x in a]
    return []


def adopt(home, key: str, env=None, stop=None) -> dict:
    """The old form into the store: brain-start.json's (or CRISSA_BRAIN_START's) one command becomes the start of the brain
    the person names, with the stop given or, for a plain start, worked out; that brain becomes the boot brain. The old
    file is left as it was."""
    import crissa_brain_order as bo  # noqa: PLC0415
    cmd = bo.old_settings(_home(home), env).get("command") or []
    if not cmd:
        return {"ok": False, "why": "No start command is named in %s." % OLD_FORM}
    b = _argv(stop) or derive_stop(cmd)
    if not b:
        return {"ok": False, "why": "The stop command for `%s` cannot be worked out; name it with --stop." % show(cmd)}
    got = set_pair(home, key, cmd, b)
    if got["ok"]:
        set_boot(home, key)
    return got


# ---- which brain a boot will start (a read-out) ------------------------------------------------------------------------
BOOT_HOVER = ("A brain on this computer is started once at a boot, after the drawn head is ready, and only when no brain answers "
              "yet. Read just now from %s in the state folder.")


def boot_words(home=None, env=None, labels: dict | None = None) -> dict:
    """What a boot will start, as the boot order itself reads it now: {"line", "hover", "from", "key", "command"}.
    labels = {stored key: the name a person knows the brain by}."""
    import crissa_brain_order as bo  # noqa: PLC0415
    labels = labels or {}
    s = load(home)
    cur = bo.settings(_home(home), env)
    cmd, src = list(cur.get("command") or []), str(cur.get("from") or "")
    out = {"from": src, "key": str(cur.get("brain") or ""), "command": show(cmd),
           "hover": BOOT_HOVER % (STORE if src == "roads" else ("%s (the old form)" % OLD_FORM if src == "file" else "the settings"))}
    name = lambda k: str(labels.get(k) or k)                  # noqa: E731
    stored = boot_start(home, s)
    tail = ""
    if stored is not None and src != "roads" and mode(env) == "report" and stored["command"] != cmd:
        tail = " The stored boot brain is %s (%s); it is used once the swap road is on." % (name(stored["key"]), show(stored["command"]))
    if not bo.on(env):
        out["line"] = "A boot starts no brain: the start order is off (%s=0)." % bo.SWITCH_ENV
    elif not cmd:
        out["line"] = "A boot starts no brain: no start command is named on this computer." + tail
    elif src == "roads":
        out["line"] = "A boot starts: %s (%s)." % (name(out["key"]), show(cmd))
    else:
        where = OLD_FORM if src == "file" else bo.COMMAND_ENV
        hit = next((k for k, r in s["brains"].items() if r["start"] == cmd), None)
        if hit is not None:
            out["key"] = hit
            out["line"] = "A boot starts: %s (%s, from %s)." % (name(hit), show(cmd), where) + tail
        else:
            out["line"] = "A boot starts the command in %s: %s. Which brain that is is not stored." % (where, show(cmd)) + tail
    return out


# ---- a person at a terminal ------------------------------------------------------------------------------------------------
def main(argv=None) -> int:
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(description="How each brain is started and stopped on this computer (%s)." % STORE)
    ap.add_argument("--home", default="", help="the state folder (default: this install's)")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("show")
    p = sub.add_parser("set")
    p.add_argument("key")
    p.add_argument("--start", required=True)
    p.add_argument("--stop", required=True)
    p = sub.add_parser("boot")
    p.add_argument("key")
    p = sub.add_parser("adopt")
    p.add_argument("key")
    p.add_argument("--stop", default="")
    p = sub.add_parser("forget")
    p.add_argument("key")
    a = ap.parse_args(argv)
    home = a.home or None
    if a.cmd in (None, "show"):
        s = load(home)
        print("%s (%s); the swap road is %s (%s)" % (store_path(home), "read" if s["exists"] else "not there", mode(), SWITCH_ENV))
        for k, r in s["brains"].items():
            print("  %s%s\n    start: %s\n    stop:  %s" % (k, "   (the boot brain)" if k == s["boot"] else "",
                                                             show(r["start"]) or "none", show(r["stop"]) or "none"))
        for x in s["problems"]:
            print("  PROBLEM: " + x)
        print(boot_words(home)["line"])
        return 0
    got = {"set": lambda: set_pair(home, a.key, a.start, a.stop), "boot": lambda: set_boot(home, a.key),
           "adopt": lambda: adopt(home, a.key, stop=a.stop), "forget": lambda: forget(home, a.key)}[a.cmd]()
    print(json.dumps(got) if got.get("ok") else got.get("why", "refused"))
    return 0 if got.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
