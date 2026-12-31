"""The Control Panel's brain card and free-room line (build 26, slices a + c; switch CRISSA_PANEL_BRAIN, default OFF).

HIS WORDS (12-05, the mock round 2b his eye passed: share DESIGN-20261205-model-toggle-and-pulls/): "never did get my model
toggle. which am i using?"; "Seems like models should be either or so space is relative to difference"; "do we really
only have 19gb free?" (so no bare GB figure: every size says what it is, and the free room is shown ONCE, top right).

WHAT THE KIT'S BRAIN IS (read 12-05): the kit never starts a brain. It speaks OpenAI chat to the address in the agent file
(<state home>/agent.json, lib/crissa_agent.py; kind "local" = http://127.0.0.1:8000/v1, model "ops"), and the agent file
also carries the BRAIN CHOICE (BRAIN_CHOICES "reasoning-first": side_ask_prefix + think_cap, read by the bridge). WHAT
SERVES that address on a machine with a card is the ops lane: ops.service runs scripts/start-ops.sh with the OPS_* lines
of ONE drop-in that lib/brain_picker.py writes from a preset (config/house-brains.json); an Inkling OPS_MODEL is exec'd
through scripts/inkling-lane.sh, whose --enable-custom-logit-processor comes from OPS_INKLING_CUSTOM_LOGIT=1. So a brain
switch has TWO halves and this module moves them TOGETHER: the server half (brain_picker's one drop-in, its pattern
exactly) and the agent half (crissa_agent.save {"brain"}). A choice whose halves disagree is refused at load, and a write
that fails half way puts the other half back.

THE SWITCH (POST /v1/brain): refused while another runs, for the brain in use, for one not on this computer, for a
choice whose agent half this kit cannot hold, and when no brain picker is installed. Otherwise, in a thread:
  1. the old brain's speed is measured (one fixed ask, tokens a second from the server's own usage count);
  2. it waits for a quiet moment (lib/crissa_skin_days.busy_reason: no line on air, no turn with the brain, no open
     conversation, Setup not running); it never went quiet within quiet_wait_s = nothing changed;
  3. it announces once (a hook: the spoken line is not wired here; the text is in the state file's `say` list);
  4. both halves are written; ops.service is restarted; it waits for the server to answer /v1/models;
  5. THE BRAIN TEST, pass = all of it: it answers a fixed question; it calls a tool when asked to; both side asks (the turn
     reading and the line before a look-up) come back with text (the reasoning-first shape when the choice says so: last
     night's Inkling lesson, 60 of 60 empty until the prefix); its speed is at least speed_share of the old one's; a
     reasoning-first brain also takes the thinking budget (a refusal = the server's flag is missing);
  6. pass: its card hold is measured (nvidia-smi rows of the server on that port) and kept per brain for the fit figure;
     fail: the old drop-in text and the old agent keys come back by themselves, ops.service is restarted, and the old
     brain must answer again. The result is said once.
Never a second brain beside the first (his 11-28 ruling): one lane, one port.

THE FIT FIGURE: the DIFFERENCE from the brain in use, from MEASURED holds only (the running server's own rows now; the
target's hold as kept after its own first run); anything else is "unknown". The disk figure is only the folder's size,
labelled "on disk". Pull (build 28): ok only with a valid brain row on the tested list (config/tested-pulls.json, "kind": "brain"), the disk
passing and offline mode off (lib/crissa_brain_pull.py); with no row the key is grey and says "No tested download is listed
for this brain yet." POST /v1/brain {"pull": choice id, "licence": true} pulls it; a pull never switches or starts a brain.

THE FREE ROOM: "card N GB free · disk N GB free", read when the page is drawn (nvidia-smi; the state home's filesystem);
no card = the card part is absent.

THE SWITCH IS HONEST (build 31; the User 12-07: "I just tried to start Thinking Machines from The CP toggle", "not wired I
guess"; 12-05 "which am i using?"). Three things, each read from lib/crissa_brain_serving (the weights FOLDER the server
really runs, never the name it answers to):
  a. THE CARD NAMES THE BRAIN SERVING ("Serving now: <folder>", or "unknown" when it cannot be told) and the lit key
     follows that, not the last drop-in written. Kill CRISSA_BRAIN_SERVING_NAME=0.
  b. A START ROAD FIRST: before the measure, the wait and the announce the switch asks road_refusal(): the brain service
     the picker restarts must be installed, the brain answering now must be that service's own (a brain started another
     way, a container or the person's own server, is never stopped by a restart of the service, so it would keep the port
     and the card), and the agent file's address must be on this computer. No road = refused at once in one plain
     sentence, nothing written; the card greys its switch keys with the same sentence. Read again after the quiet wait.
  c. WHICH MODEL ANSWERS: after the restart wait_new() waits for the TARGET's own folder to be the one serving (not for
     anything to answer on the port), the brain test runs only on that brain, "passed" is written only while it still
     serves, and a put-back says what serves now (state `serving`, and in the said line). An older server still on the
     port, another model, or a model that cannot be told = not switched, put back, with the reason.
  Kill for b + c: CRISSA_BRAIN_SWITCH_HONEST=0 (the switch as it was: it waits, then the picker decides; anything that
  answers on the port is tested).

THE STORED START AND STOP PAIRS (build 31; lib/crissa_brain_roads.py, <state home>/brain-roads.json: one stop / start pair
per brain, written by the person). The service restart above is ONE road; on a computer whose brain is a kept container
it stops nothing. With the pairs the Switch has a second road (run_swap): the brain serving now is stopped by ITS stored
stop, the switch waits until that server has left the card and the port (wait_card), the target is started by its stored
start, wait_new() waits for the TARGET's own folder, the brain test runs, and on any failure the target is stopped and
the old brain started again and waited for (wait_serving). After a pass the store's boot brain is the brain switched to
(config key boot_follows_switch), so a boot starts it. The agent half (the brain choice in the agent file) moves with it
and comes back on a failure; the service's drop-in is not written on this road. The card carries a read-out row
(view()["roads"]): each stored pair, which brain a boot will start, and for each brain that could be pressed what a
press runs, command by command.
  CRISSA_BRAIN_SWAP_ROAD = report (shipped) | 1 | 0. report = the row and "a press WOULD run ..." are shown and nothing
  is run: the Switch decides exactly as without the store. 1 = the pairs are the road whenever they are stored (a whole
  pair for the target and for the brain answering now; anything less is refused at once, before any wait). 0 = the
  store is not read and the card carries no row.
  CRISSA_BRAIN_SWAP_ROOM = report (shipped) | 1 | 0: after the stop, the card's free memory against the target's
  measured need (the card memory table's row for the choice's preset). report = recorded in the state (`room`), the
  swap goes on; 1 = a target with no room is not started and the old brain is put back; 0 = not read.
  New config keys (defaults in config()): stop_wait_s 120 (the wait for the card), road_cmd_timeout_s 180 (one stored
  command), boot_follows_switch true.

No text a person sees says "her" or "she": the worn agent's name, or "the agent".
Kill: CRISSA_PANEL_BRAIN=0 (the default): the routes answer 404 and the page carries nothing new.
Paths for tests: HOUSE_SYSTEMD_USER_DIR, HOUSE_BRAIN_PROC_ROOT (brain_picker's own), HOUSE_BRAINS_JSON, CRISSA_HOME,
CRISSA_PANEL_BRAIN_DIRS, CRISSA_PANEL_BRAIN_CONFIG; systemctl and nvidia-smi are found on PATH.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "crissa-panel-brain.json"
GB = 1e9
MIB = 1024 * 1024
_FALSE = ("", "0", "off", "false", "no")
_LOCK = threading.Lock()
_RUN: dict = {"thread": None}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_BRAIN", "0")).strip().lower() not in _FALSE


def _home(home=None) -> Path:
    if home:
        return Path(home)
    import crissa_home  # noqa: PLC0415
    return crissa_home.home()


def row_offered(c, extra_on: bool) -> bool:
    """(S114) Whether a row of the card is LISTED: the older rule, unchanged (a row marked "extra" only at CRISSA_BRAIN_ROWS_EXTRA 1).
    A row's own "offered" (true / false) is a card field inside the extra rows (see offered_of), never a way to list a row at 0."""
    if not isinstance(c, dict):
        return False
    return extra_on or not c.get("extra")


def offered_of(c) -> bool:
    """(S114) The row's own data: is it offered. Absent = offered. A listed row that is not offered says so on the card."""
    v = (c or {}).get("offered")
    return v if isinstance(v, bool) else True


def tested_of(c: dict) -> dict:
    """(S114) What the card says about whether a switch to this row has ever passed: the row's own "proven" sentence, else
    "Not tested yet". Never a claim that an untested row works."""
    p = str((c or {}).get("proven") or "").strip()
    if p:
        return {"state": "tested", "line": p}
    return {"state": "untested", "line": "Not tested yet: no switch to this brain has passed."}


PROVEN_WORDS = {"talk": {"yes": "Talk: tested, works.", "no": "Talk: not reliable on this brain yet.", "not tested": "Talk: not tested."},
                "documents": {"yes": "Documents: tested, works.", "no": "Document jobs are not reliable on this brain yet.",
                              "not tested": "Documents: not tested."}}


def proven_for_of(c) -> dict:
    """(S114) What a switch to this row is proven FOR on this kit, as the row's own data: talk and documents, each yes | no | not tested
    (absent or any other word = not tested), with the plain sentence the card shows on the row and in the Switch's confirm line.
    A documents "no" is said, never a refusal. Nothing here goes to the brain."""
    raw = (c or {}).get("proven_for")
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for k in ("talk", "documents"):
        v = str(raw.get(k) or "not tested").strip().lower()
        out[k] = v if v in ("yes", "no") else "not tested"
    out["line"] = " ".join(PROVEN_WORDS[k][out[k]] for k in ("talk", "documents"))
    return out


def speed_rule(env=None) -> str:
    """(S114) CRISSA_BRAIN_SPEED_RULE: old (shipped) = the new brain must reach speed_share of the OLD brain's speed; row = the
    new brain is held to its own row's floor (speed_floor_tok_s) when the row has one (a row without one keeps the old rule)."""
    e = os.environ if env is None else env
    return "row" if str(e.get("CRISSA_BRAIN_SPEED_RULE", "old")).strip().lower() == "row" else "old"


def speed_floor_for(t: dict | None) -> float | None:
    """(S114) The target row's own lowest speed, only for a card row that names one; None = today's rule."""
    ch = (t or {}).get("choice") if isinstance((t or {}).get("choice"), dict) else None
    try:
        v = float((ch or {}).get("speed_floor_tok_s"))
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def config(path=None) -> dict:
    p = Path(path or os.environ.get("CRISSA_PANEL_BRAIN_CONFIG") or CONFIG)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("choices", [])
    extra_on = str(os.environ.get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() in ("1", "true", "yes", "on")   # 0 (shipped) | 1: the rows not offered are on the card too (the owner's own machine)
    d["choices"] = [c for c in d["choices"] if row_offered(c, extra_on)]
    d.setdefault("server_flag", "OPS_INKLING_CUSTOM_LOGIT")
    d.setdefault("speed_share", 0.5)
    d.setdefault("quiet_wait_s", 1800)
    d.setdefault("ready_timeout_s", 900)
    d.setdefault("poll_s", 2.0)
    d.setdefault("stop_wait_s", 120)                 # (build 31) the stored-pair road: how long a stopped server may take to leave the card
    d.setdefault("road_cmd_timeout_s", 180)          # ... one stored start or stop command
    d.setdefault("boot_follows_switch", True)        # ... after a pass a boot starts the brain switched to
    return d


# ---- the two halves ------------------------------------------------------------------------------------------------
def picker():
    """lib/brain_picker where the machine carries it (the owner's own install behaves as it always did), else the kit's own
    lib/crissa_brain_picker (build 28), else None (then nothing can be switched from here)."""
    try:
        import brain_picker  # noqa: PLC0415
        return brain_picker
    except Exception:  # noqa: BLE001
        pass
    try:
        import crissa_brain_picker  # noqa: PLC0415
        return crissa_brain_picker
    except Exception:  # noqa: BLE001
        return None


def agent_mod():
    try:
        import crissa_agent  # noqa: PLC0415
        return crissa_agent
    except Exception:  # noqa: BLE001
        return None


def _kit_extra_presets(bp, have: list) -> list:
    """(build 31, S90) The presets of THIS KIT'S OWN file (config/crissa-brain-presets.json) that the picker's named file lacks, as
    the picker lists a preset ({key, label, short, notes, env, default[, thinking]}). Read only, never written; the rows marked
    "extra" only at CRISSA_BRAIN_ROWS_EXTRA 1. A model folder NAME is looked for where the picker looks, then beside the
    folders that the named file's own presets name by a full path (the owner's brains live in one such folder)."""
    try:
        import crissa_brain_picker as kit  # noqa: PLC0415
        d = json.loads(Path(kit.KIT_PRESETS).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    rows = d.get("presets") if isinstance(d, dict) else None
    if not isinstance(rows, dict):
        return []
    extra_on = str(os.environ.get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() in ("1", "true", "yes", "on")
    menv = bp.lane_of("ops")["model_env"]
    beside = []
    for p in have:
        m = str((p.get("env") or {}).get(menv) or "")
        if m.startswith("/") and Path(m).parent not in beside:
            beside.append(Path(m).parent)
    got = {p["key"] for p in have}
    out = []
    for key, p in rows.items():
        if key in got or not isinstance(p, dict) or (p.get("extra") and not extra_on):
            continue
        env = {str(k): str(v) for k, v in (p.get("env") or {}).items()}
        if menv in env:
            m = bp.resolve_model(env[menv])
            if not (m.startswith("/") and Path(m).is_dir()):
                m = next((str(b / env[menv]) for b in beside if "/" not in env[menv] and (b / env[menv]).is_dir()), m)
            env[menv] = m
        item = {"key": key, "label": str(p.get("label") or key), "short": str(p.get("short") or key),
                "notes": str(p.get("notes") or ""), "env": env, "default": False}
        if isinstance(p.get("thinking"), dict):
            item["thinking"] = p["thinking"]
        out.append(item)
    return out


def presets_of(bp) -> list:
    """THE ONE PLACE the card reads the presets (build 31, S90): the picker's own list; and, only while the stored pairs act
    (CRISSA_BRAIN_SWAP_ROAD at 1), the kit's own presets the picker's named file lacks (a brain the stored pairs can start must
    not be hidden by a presets file that predates it). At report / 0: the picker's list, as before."""
    got = list(bp.presets("ops"))
    rm = roads_mod()
    if rm is None or not rm.acts():
        return got
    return got + _kit_extra_presets(bp, got)


def _preset(bp, key: str) -> dict | None:
    if bp is None:
        return None
    return next((p for p in presets_of(bp) if p["key"] == key), None)


def pair_error(choice: dict, cfg: dict, bp=None) -> str:
    """'' when the choice's two halves agree: reasoning-first <=> the server flag on. Anything else is the reason."""
    bp = picker() if bp is None else bp
    p = _preset(bp, str(choice.get("preset") or ""))
    if p is None:
        return "its preset %r is not in the brain picker's presets" % choice.get("preset")
    flag = str(p["env"].get(cfg["server_flag"], "0")).strip() == "1"
    rf = str(choice.get("agent_brain") or "") == "reasoning-first"
    if rf and not flag:
        return "the reasoning-first choice needs %s=1 in its preset" % cfg["server_flag"]
    if flag and not rf:
        return "%s=1 is set but the agent's reasoning-first choice is not" % cfg["server_flag"]
    return ""


def agent_can_hold(name: str, am=None) -> str:
    """'' when this kit's agent file can take the brain choice `name` ('' always can); else why not."""
    if not name:
        return ""
    am = agent_mod() if am is None else am
    known = (am._all_brain_choices() if am is not None and hasattr(am, "_all_brain_choices") else getattr(am, "BRAIN_CHOICES", None)) or {}
    if am is None or name not in known:
        return "this kit has no %s brain choice" % name
    if name not in am.brain_choices():
        return "the %s choice is off here (CRISSA_REASONING_FIRST_CHOICE)" % name
    return ""


# ---- reading this computer -----------------------------------------------------------------------------------------
def _run(argv: list, timeout: float = 5.0) -> str | None:
    if not shutil.which(argv[0]):
        return None
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def card_free_bytes() -> int | None:
    out = _run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"])
    if not out:
        return None
    try:
        return int(float(out.strip().splitlines()[0].strip()) * MIB)
    except (ValueError, IndexError):
        return None


def disk_free_bytes(home=None) -> int | None:
    p = _home(home)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(str(p)).free
    except OSError:
        return None


def gb_word(n: float) -> str:
    return ("%.0f" % n) if abs(n) >= 10 else ("%.1f" % n)


def free_room(home=None) -> dict:
    """Slice c: read now. card None = no card (the card part is absent)."""
    c, d = card_free_bytes(), disk_free_bytes(home)
    parts = []
    if c is not None:
        parts.append("card %s GB free" % gb_word(c / GB))
    if d is not None:
        parts.append("disk %s GB free" % gb_word(d / GB))
    return {"card_gb": None if c is None else round(c / GB, 1), "disk_gb": None if d is None else round(d / GB, 1),
            "line": " · ".join(parts), "hover": "Read when this page is drawn", "at": time.time()}


def _proc_root() -> Path:
    return Path(os.environ.get("HOUSE_BRAIN_PROC_ROOT") or "/proc")


def _cmdline(pid: int) -> str:
    try:
        return (_proc_root() / str(pid) / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        return ""


def _ppid(pid: int) -> int:
    try:
        raw = (_proc_root() / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
        return int(raw.rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def _serves_port(pid: int, port: int) -> bool:
    """This card process, or one of its three nearest parents, is a server started on `port`."""
    tags = ("--port %d" % port, "--port=%d" % port)
    p = pid
    for _ in range(4):
        cl = _cmdline(p)
        if any(t in cl + " " for t in tags):
            return True
        p = _ppid(p)
        if p <= 1:
            break
    return False


def card_hold_bytes(port: int = 8000) -> int | None:
    """What the brain's server on `port` holds on the card now (every nvidia-smi compute row of it); None = cannot tell."""
    out = _run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"])
    if out is None:
        return None
    total, seen = 0, False
    for line in out.strip().splitlines():
        try:
            pid_s, mib_s = [x.strip() for x in line.split(",")[:2]]
            pid, mib = int(pid_s), float(mib_s)
        except ValueError:
            continue
        if _serves_port(pid, port):
            total += int(mib * MIB)
            seen = True
    return total if seen else None


def folder_bytes(path: str) -> int | None:
    p = Path(path)
    if not (p / "config.json").is_file():
        return None
    n = 0
    for f in p.rglob("*"):
        try:
            if f.is_file() and ".cache" not in f.parts:
                n += f.stat().st_size
        except OSError:
            pass
    return n


def model_facts(path: str) -> dict:
    """What the model's own files say: its name, max context, licence (README front matter). Nothing typed by us."""
    p = Path(path)
    name = p.name
    if p.parent.name == "snapshots":                       # a hub cache snapshot: the repo's name, not the revision
        name = p.parent.parent.name.split("--", 2)[-1]
    out = {"name": name}
    try:
        c = json.loads((p / "config.json").read_text(encoding="utf-8"))
        t = c.get("text_config") if isinstance(c.get("text_config"), dict) else c
        ctx = t.get("max_position_embeddings") or c.get("max_position_embeddings")
        if isinstance(ctx, int):
            out["context"] = ctx
        out["architectures"] = list(c.get("architectures") or [])
    except (OSError, ValueError, AttributeError):
        pass
    try:
        txt = (p / "README.md").read_text(encoding="utf-8", errors="replace")
        if txt.startswith("---"):
            for ln in txt.split("---", 2)[1].splitlines():
                if ln.strip().lower().startswith("license:"):
                    out["license"] = ln.split(":", 1)[1].strip().strip("'\"")
                    break
    except OSError:
        pass
    return out


LM_ENDS = ("ForCausalLM", "ForConditionalGeneration")


def model_dirs(home=None) -> list[Path]:
    got = str(os.environ.get("CRISSA_PANEL_BRAIN_DIRS") or "").strip()
    if got:
        return [Path(x).expanduser() for x in got.split(os.pathsep) if x.strip()]
    hf = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")
    return [Path(hf) / "hub", _home(home) / "models"]


def _is_brain(d: Path) -> bool:
    try:
        c = json.loads((d / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    archs = c.get("architectures") if isinstance(c, dict) else None
    if not archs or not any(str(a).endswith(LM_ENDS) for a in archs):
        return False
    return any(d.glob("*.safetensors"))


def brains_on_disk(home=None) -> list[dict]:
    """Custom: every brain folder in the model folders (a plain folder or a hub cache snapshot)."""
    seen, out = set(), []
    for root in model_dirs(home):
        if not root.is_dir():
            continue
        cands = []
        for d in sorted(root.iterdir()):
            if not d.is_dir():
                continue
            snaps = d / "snapshots"
            if snaps.is_dir():
                cands.extend(sorted(s for s in snaps.iterdir() if s.is_dir()))
            else:
                cands.append(d)
        for d in cands:
            key = str(d.resolve())
            if key in seen or not _is_brain(d):
                continue
            seen.add(key)
            f = model_facts(str(d))
            out.append({"path": str(d), "label": f["name"], "facts": f})
    return out


# ---- what is kept per brain: its measured card hold and speed ------------------------------------------------------
def _holds_file(home=None) -> Path:
    return _home(home) / "brain-holds.json"


def holds(home=None) -> dict:
    try:
        d = json.loads(_holds_file(home).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_hold(model: str, home=None, **vals) -> None:
    d = holds(home)
    row = dict(d.get(model) or {})
    row.update({k: v for k, v in vals.items() if v is not None}, at=time.time())
    d[model] = row
    p = _holds_file(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ---- the view ------------------------------------------------------------------------------------------------------
def _model_of(choice: dict, bp) -> str:
    p = _preset(bp, str(choice.get("preset") or ""))
    if p is None or bp is None:
        return ""
    return p["env"].get(bp.lane_of("ops")["model_env"], bp.lane_of("ops")["script_default"])


def _fit(target_model: str, cur_model: str, cur_hold: int | None, kept: dict) -> dict:
    t = (kept.get(target_model) or {}).get("card_bytes")
    if not isinstance(t, (int, float)) or cur_hold is None:
        return {"card_gb": None, "text": "card: unknown",
                "hover": "The change on the card from the brain in use. Unknown until this brain has run once on this "
                         "computer and the brain in use answers."}
    diff = (float(t) - float(cur_hold)) / GB
    sign = "+" if diff > 0.05 else ("−" if diff < -0.05 else "±")
    return {"card_gb": round(diff, 1), "text": "%s%s GB card" % (sign, gb_word(abs(diff))),
            "hover": "The change on the card from the brain in use (one runs at a time), from what each brain's server "
                     "held when it last ran here."}


def thinking_note(ch: dict, bp) -> str:
    """The plain sentence a brain's card must carry when its thinking cannot be switched off (the preset's `thinking` field, build 31);
    "" for every other brain, and for a picker that does not carry the field."""
    try:
        for p in presets_of(bp):
            if p.get("key") == ch.get("preset"):
                t = p.get("thinking")
                if isinstance(t, dict) and t.get("can_turn_off") is False:
                    return str(t.get("note") or "")
    except Exception:  # noqa: BLE001
        pass
    return ""


def _hover(label: str, facts: dict, on_disk: int | None, extra: str = "", thinking: str = "") -> str:
    bits = [facts.get("name") or label]
    if on_disk is not None:
        bits.append("%s GB on disk" % gb_word(on_disk / GB))
    if facts.get("context"):
        bits.append("context %s" % format(facts["context"], ","))
    if facts.get("license"):
        bits.append(facts["license"])
    if extra:
        bits.append(extra)
    if thinking:
        bits.append(thinking)
    return " · ".join(bits)


PULL_GREY = {"ok": False, "why": "No tested download is listed for this brain yet."}


def _pull(choice: dict, home=None) -> dict:
    """The Pull key's state for an absent brain: a tested brain row (lib/crissa_brain_pull.py), the disk, offline mode. No row =
    exactly PULL_GREY (the key stays grey and its hover says so)."""
    try:
        import crissa_brain_pull as bpull  # noqa: PLC0415
        return bpull.view_for(choice, home)
    except Exception:  # noqa: BLE001
        return dict(PULL_GREY)


def agent_name(home=None) -> str:
    """The worn agent's name for the few words a person sees (lib/crissa_home.her_name); 'the agent' when none is known."""
    try:
        import crissa_home  # noqa: PLC0415
        n = crissa_home.her_name()
    except Exception:  # noqa: BLE001
        n = ""
    return str(n or "").strip() or "the agent"


def nopicker_on() -> bool:
    """(12-07, his 'I just tried to start Thinking Machines from The CP toggle' / 'not wired I guess') Kill CRISSA_PANEL_BRAIN_NOPICKER=0."""
    return os.environ.get("CRISSA_PANEL_BRAIN_NOPICKER", "1").strip().lower() not in ("0", "false", "no", "off")


def live_probe_on() -> bool:
    """When ops.service is stopped (e.g. Qwen4 runs in Docker on :8000), probe /get_model_info once to show which
    choice is actually serving. Tests set CRISSA_PANEL_BRAIN_LIVE_PROBE=0 in conftest.py."""
    return os.environ.get("CRISSA_PANEL_BRAIN_LIVE_PROBE", "1").strip().lower() not in ("0", "false", "no", "off")


def honest_on() -> bool:
    """(build 31) The start road is checked first and the switch checks WHICH model answers. Kill CRISSA_BRAIN_SWITCH_HONEST=0."""
    return os.environ.get("CRISSA_BRAIN_SWITCH_HONEST", "1").strip().lower() not in ("0", "false", "no", "off")


def serving_mod():
    try:
        import crissa_brain_serving  # noqa: PLC0415
        return crissa_brain_serving
    except Exception:  # noqa: BLE001
        return None


def serving_now(home=None, http=None) -> dict | None:
    """What the brain at the agent file's address really is (lib/crissa_brain_serving.read: GET only, this computer only).
    None = no read was made: the module is not carried, or no `http` was handed in and the live read is fenced off
    (CRISSA_PANEL_BRAIN_LIVE_PROBE=0, the test suite's fence)."""
    sm = serving_mod()
    if sm is None or (http is None and not live_probe_on()):
        return None
    try:
        acfg = _agent_cfg(home)
        return sm.read(_base(acfg), key=str(acfg.get("key") or ""), http=http, proc=_proc_root(), home=_home(home))
    except Exception:  # noqa: BLE001  a read never breaks the card
        return None


def _serving_name(s: dict | None) -> str:
    sm = serving_mod()
    return sm.name_of(s) if (sm is not None and s is not None) else ""


def _is_serving(s: dict | None, model: str) -> bool | None:
    """True / False = the brain serving is / is not the model folder `model`; None = it cannot be told."""
    sm = serving_mod()
    return sm.matches(s, model) if (sm is not None and s is not None) else None


def _road_open(req, timeout: float):
    """Build 31: the brain card reads the agent file's address through the one outbound question (lib/crissa_egress): a brain
    on this computer or this network opens as before; one elsewhere is not read while offline mode, kill-search or the Office
    lock says no (the card then shows it as not answering)."""
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.road_urlopen(req, timeout, "the brain card's read")


def _live_served_choice(home, cfg: dict, bp, fetch=None) -> tuple[str | None, str]:
    """Read-only 0.5 s GET to the local model server's /get_model_info when ops.service has no MainPID.
    Returns (choice_id, model_path_or_label) if a configured choice matches what is serving, else (None, '')."""
    if fetch is None and not live_probe_on():
        return None, ""
    def _get(url):
        with _road_open(urllib.request.Request(url), 0.6) as r:
            return json.loads(r.read(200000).decode("utf-8", "replace") or "{}")
    get = fetch or _get
    try:
        base = _base(_agent_cfg(home)).rstrip("/")
        root = base[: -len("/v1")] if base.endswith("/v1") else base
        info = get(root + "/get_model_info") if root else {}
    except Exception:  # noqa: BLE001
        return None, ""
    if not isinstance(info, dict) or not info:
        return None, ""
    served_name = str(info.get("served_model_name") or "")
    served_l = served_name.strip().lower()
    sig = " ".join([
        str(info.get("model_type") or ""),
        str(info.get("reasoning_parser") or ""),
        str(info.get("model_path") or ""),
        served_name,
        " ".join(str(a) for a in (info.get("architectures") or [])),
    ]).lower()
    if not sig.strip():
        return None, ""
    for ch in cfg.get("choices") or []:
        cid = str(ch.get("id") or "").lower()
        pre = str(ch.get("preset") or "").lower()
        if (cid == "qwen4" or "qwen4" in pre) and "qwen4" in sig:
            return ch["id"], _model_of(ch, bp) or served_name or "ops"
        if ("inkling" in pre or cid == "thinking-machines") and "inkling" in sig:
            return ch["id"], _model_of(ch, bp) or served_name or "ops"
        if ("gemma4" in pre or cid == "gemma4") and ("gemma4" in sig or "gemma-4" in sig or served_l == "gemma"):
            return ch["id"], _model_of(ch, bp) or served_name or "ops"
        if ("27b" in pre or cid == "qwen") and ("qwen3" in sig or "qwen2" in sig or "27b" in sig) and "qwen4" not in sig:
            return ch["id"], _model_of(ch, bp) or served_name or "ops"
    return None, served_name


NOPICKER_LINE = "This kit uses the model server you run. Switching here comes later."


# ---- the stored start and stop pairs (build 31, lib/crissa_brain_roads.py) ---------------------------------------------------
def roads_mod():
    try:
        import crissa_brain_roads  # noqa: PLC0415
        return crissa_brain_roads
    except Exception:  # noqa: BLE001
        return None


def _target_keys(t: dict) -> list:
    """The names a target may be stored under: the card's choice id, then its model folder's name."""
    keys = [str(t["choice"].get("id") or "")] if t.get("kind") == "choice" else []
    m = str(t.get("model") or "").rstrip("/")
    if m:
        sm = serving_mod()
        keys += [sm.folder_label(m) if sm is not None else Path(m).name, Path(m).name]
    return [k for k in keys if k]


def _serving_keys(sv: dict | None, cfg: dict, bp) -> tuple[list, str]:
    """(the names the brain serving now may be stored under, the name a person knows it by): the listed choice whose model
    folder it is, then the folder's own name. ([], "") = which model serves cannot be told (nothing is guessed)."""
    sm = serving_mod()
    ident = (sv or {}).get("identity")
    if sm is None or not ident:
        return [], ""
    keys, label = [], ""
    for c in cfg["choices"]:
        m = _model_of(c, bp)
        if m and sm.matches(sv, m) is True:
            keys.append(str(c.get("id") or ""))
            label = label or str(c.get("label") or "")
    keys.append(ident["name"])
    if ident.get("path"):
        keys.append(Path(ident["path"]).name)
    return [k for k in keys if k], label or ident["name"]


def pair_plan(t: dict, home=None, bp=None, serving: dict | None = None, store: dict | None = None) -> dict | None:
    """What a press on `t` runs from the stored pairs (crissa_brain_roads.plan: ok / why / the steps / the lines a person
    reads). None = the store is not read: the module is not carried, or CRISSA_BRAIN_SWAP_ROAD=0. Writes and runs nothing."""
    rm = roads_mod()
    if rm is None or rm.mode() == "off":
        return None
    bp = picker() if bp is None else bp
    store = rm.load(_home(home)) if store is None else store
    answering = None if serving is None else bool(serving.get("answering"))
    keys, label = _serving_keys(serving, config(), bp) if answering else ([], "")
    return rm.plan(store, target_keys=_target_keys(t), target_label=t["label"], answering=answering, old_keys=keys,
                   old_label=label, old_name=_serving_name(serving) if answering else "")


def _swap_plan(t: dict, home, bp, serving: dict | None) -> dict | None:
    """The plan the Switch will RUN: only with CRISSA_BRAIN_SWAP_ROAD at 1 and a whole stored road; else None."""
    rm = roads_mod()
    if rm is None or not rm.acts():
        return None
    p = pair_plan(t, home, bp, serving)
    return p if (p is not None and p["ok"]) else None


def need_gb_of(t: dict) -> float | None:
    """The card memory the target needs free at its start, in the card's own GB (MiB / 1024): the measured row of the card
    memory table whose preset is the choice's (lib/crissa_card_memory.py). None = no listed choice, or never measured."""
    if t.get("kind") != "choice":
        return None
    try:
        import crissa_card_memory as cm  # noqa: PLC0415
        n = cm.brain_need_for_preset(str(t["choice"].get("preset") or ""))
    except Exception:  # noqa: BLE001
        return None
    try:
        return float(n["need_gb"]) if n and n.get("need_gb") else None
    except (TypeError, ValueError):
        return None


WOULD_HEAD = {("report", True): "The swap road is not on, so nothing is run. A press would run:",
              ("report", False): "The swap road is not on. With it on, a press would be refused:",
              ("act", True): "A press runs:", ("act", False): ""}
ROADS_HOVER = {"report": " The swap road is not on (CRISSA_BRAIN_SWAP_ROAD): nothing here is run, the lines say what would be.",
               "act": " The swap road is on: the switch on this card runs these commands."}


def roads_view(home, cfg: dict, bp, sv: dict | None, choices: list, custom: list, unit_running: bool) -> dict | None:
    """The card's read-out row: each stored pair, which brain a boot will start, and what a press on each brain that could
    be pressed runs (or would run), command by command. Also sets a pressable brain's own `road` when the pairs are the
    road (CRISSA_BRAIN_SWAP_ROAD at 1). None = the store is not read. Nothing is written or run."""
    rm = roads_mod()
    mode = rm.mode() if rm is not None else "off"
    if mode == "off":
        return None
    store = rm.load(_home(home))
    sm = serving_mod()
    rows, seen = [], set()
    for ch in cfg["choices"]:
        m = _model_of(ch, bp) if bp is not None else ""
        t = {"kind": "choice", "choice": ch, "label": ch["label"], "model": m}
        key, r = rm.row_of(store, _target_keys(t))
        if r is None:
            if store["brains"]:
                rows.append({"key": "", "label": ch["label"], "line": "%s · none stored" % ch["label"], "whole": False,
                             "boot": False, "listed": True})
            continue
        seen.add(key)
        rows.append(_road_row(rm, store, key, r, ch["label"], True))
    for key, r in store["brains"].items():
        if key not in seen:
            rows.append(_road_row(rm, store, key, r, key, False))
    labels = {x["key"]: x["label"] for x in rows if x["key"]}
    would: dict = {}
    if bp is not None and honest_on() and store["brains"]:
        acting = mode == "act"
        todo = [(c["id"], {"kind": "choice", "choice": ch, "label": ch["label"], "model": _model_of(ch, bp),
                           "agent_brain": str(ch.get("agent_brain") or "")}, c)
                for ch, c in zip(cfg["choices"], choices) if c["state"] == "ready"]
        todo += [("custom:" + x["path"], {"kind": "custom", "label": Path(x["path"]).name, "model": x["path"], "agent_brain": ""}, x)
                 for x in custom if not x.get("in_use")]
        for wid, t, shown in todo:
            p = pair_plan(t, home, bp, sv, store)
            if p is None:
                continue
            would[wid] = {"ok": p["ok"], "why": p["why"], "lines": p["lines"], "head": WOULD_HEAD[(mode, p["ok"])]}
            if acting:                               # the pairs are the road: this brain's own key says so, or says why not
                why = road_refusal(t, home, bp, sv, unit_running=unit_running)
                shown["road"] = {"ok": not why, "why": why}
                if not why and p["lines"]:               # (S90) the hover of a pressable brain names what a press runs
                    shown["hover"] = (shown.get("hover") or "") + " \u00b7 " + WOULD_HEAD[("act", True)] + " " + "; ".join(x.rstrip(".") for x in p["lines"])
    out = {"mode": mode, "store": rm.STORE, "rows": rows, "would": would, "problems": list(store["problems"]),
           "line": ("Start and stop, as stored on this computer (%s):" % rm.STORE) if rows
                   else "No start and stop commands are stored on this computer (%s)." % rm.STORE,
           "hover": ("How each brain is started and stopped on this computer, as the person stored it in %s in the state "
                     "folder. A command is run without a shell, and only by this card's switch and by a boot." % rm.STORE)
                    + ROADS_HOVER[mode],
           "boot": _boot_words(rm, home, labels)}
    wmode = rm.wait_mode()
    if wmode == "act":
        out["during"] = during_summary(home)
    if wmode != "off":
        out["busy"] = busy_status(home, mode=mode, probe_bridge=False)
    return out


def _boot_words(rm, home, labels: dict) -> dict:
    try:
        return rm.boot_words(_home(home), None, labels)
    except Exception as e:  # noqa: BLE001  a kit without the boot order's module: the row stands, the boot line says it cannot tell
        return {"line": "Which brain a boot starts could not be read (%s)." % type(e).__name__, "hover": "", "from": "", "key": "",
                "command": ""}


def _road_row(rm, store: dict, key: str, r: dict, label: str, listed: bool) -> dict:
    bits = [label, ("start: " + rm.show(r["start"])) if r["start"] else "no start command",
            ("stop: " + rm.show(r["stop"])) if r["stop"] else "no stop command"]
    if not r["whole"]:
        bits.append("the switch cannot use half a pair")
    return {"key": key, "label": label, "line": " · ".join(bits), "whole": bool(r["whole"]), "boot": key == store["boot"],
            "listed": listed}


def served_info(home=None, fetch=None) -> dict:
    """What the model server the agent file names says it serves (GET only, 1.5 s): {"ok", "line", "hover"}. The family is read from
    /get_model_info (served name, architecture), else the served id from /models; 'not answering' when neither answers. Never raises."""
    def _get(url):
        with _road_open(urllib.request.Request(url), 1.5) as r:   # the agent file's own address
            return json.loads(r.read(200000).decode("utf-8", "replace") or "{}")
    get = fetch or _get
    try:
        base = _base(_agent_cfg(home)).rstrip("/")
        root = base[: -len("/v1")] if base.endswith("/v1") else base
    except Exception:  # noqa: BLE001
        base = root = ""
    info, name = {}, ""
    if root:
        try:
            info = get(root + "/get_model_info") or {}
        except Exception:  # noqa: BLE001
            info = {}
        if not isinstance(info, dict) or not info:
            try:
                ms = (get(base + "/models") or {}).get("data") or []
                name = str((ms[0] or {}).get("id") or "") if ms else ""
            except Exception:  # noqa: BLE001
                name = ""
    served = str((info or {}).get("served_model_name") or name or "").strip()
    path = str((info or {}).get("model_path") or "").strip()
    arch = ""
    archs = (info or {}).get("architectures")
    if isinstance(archs, list) and archs:
        arch = str(archs[0])
        for suf in ("ForConditionalGeneration", "ForCausalLM"):
            arch = arch.replace(suf, "")
        arch = arch.replace("_", ".")
    if not served and not arch and not path:
        return {"ok": False, "line": "Not answering now.", "hover": "The model server named in the agent file does not answer (%s)." % (base or "no address")}
    shown = Path(path).name if path and path not in ("/model", "/models") else ""
    label = shown or served
    fam = (" (" + arch + " family)") if arch and arch.lower() not in label.lower() else ""
    return {"ok": True, "line": "Answering now: %s%s." % (label or "a model", fam),
            "hover": "Read from the model server just now: served as %s%s." % (served or "?", (", " + arch) if arch else "")}


def view(home=None, http=None) -> dict:
    cfg, bp, am = config(), picker(), agent_mod()
    cur = bp.current("ops") if bp else {"key": None, "model": "", "running": False}
    unit_running = bool(cur.get("running"))
    live_cid = None
    if not cur.get("running"):
        live_cid, live_model = _live_served_choice(home, cfg, bp)
        if live_cid or live_model:
            cur = {"key": next((c.get("preset") for c in cfg["choices"] if c["id"] == live_cid), None),
                   "model": live_model, "running": True}
    # (build 31) THE BRAIN REALLY SERVING decides the lit key when it can be told: the weights folder the server runs,
    # not the last drop-in written and not the name the server answers to.
    sm = serving_mod()
    sv = serving_now(home, http) if (sm is not None and sm.name_on()) else None
    sv_label = ""
    if sv is not None and sv.get("answering") and sv.get("identity"):
        hit = next((c for c in cfg["choices"] if _model_of(c, bp) and sm.matches(sv, _model_of(c, bp))), None)
        if hit is not None:
            sv_label = str(hit.get("label") or "")
            cur = dict(cur, key=hit.get("preset"), model=_model_of(hit, bp), running=True)
        elif cur.get("model") and sm.matches(sv, cur["model"]) is True:
            cur = dict(cur, running=True)                # what the brain service says it runs IS what serves: kept as read
        else:
            cur = dict(cur, key=None, model=sv["identity"].get("path") or sv["identity"]["name"], running=True)
    port = _port_of_agent(home)
    cur_hold = card_hold_bytes(port) if cur.get("running") else None
    kept = holds(home)
    if cur.get("running") and cur_hold is not None and cur.get("model"):
        keep_hold(cur["model"], home, card_bytes=cur_hold)          # the brain in use: measured now
        kept = holds(home)
    choices, in_use = [], None
    for ch in cfg["choices"]:
        model = _model_of(ch, bp)
        why = ("no brain picker on this computer" if bp is None else pair_error(ch, cfg, bp)
               or agent_can_hold(str(ch.get("agent_brain") or ""), am))
        present = bool(model) and Path(model, "config.json").is_file()
        use = bool(cur.get("running")) and cur.get("key") == ch.get("preset")
        if use:
            in_use = ch["id"]
        facts = model_facts(model) if present else {"name": ch["label"]}
        size = folder_bytes(model) if present else None
        st = "in_use" if use else ("off" if why else ("ready" if present else "absent"))
        tn = thinking_note(ch, bp) if bp is not None else ""
        choices.append({"id": ch["id"], "label": ch["label"], "state": st, "refused": why, "present": present, "tested": tested_of(ch), "offered": offered_of(ch), "proven_for": proven_for_of(ch),
                        "fit": None if use else _fit(model, cur.get("model", ""), cur_hold, kept),
                        "disk_gb": None if size is None else round(size / GB, 1),
                        "hover": _hover(ch["label"], facts, size, {"in_use": "in use", "off": why,
                                                                    "absent": "not on this computer"}.get(st, ""), tn),
                        "pull": None if present else _pull(ch, home)})
        if tn:                                    # (build 31) only a brain whose thinking cannot be switched off carries the sentence as its own field
            choices[-1]["thinking_note"] = tn
    custom = []
    if bp is not None:
        known = {str(Path(_model_of(c, bp))) for c in cfg["choices"] if _model_of(c, bp)}
        for b in brains_on_disk(home):
            if str(Path(b["path"])) in known:
                continue
            use = bool(cur.get("running")) and cur.get("key") is None and (
                str(Path(cur.get("model") or "")) == str(Path(b["path"])) or _is_serving(sv, b["path"]) is True)
            if use:
                in_use = "custom"
            custom.append({"path": b["path"], "label": b["label"], "in_use": use,
                           "hover": _hover(b["label"], b["facts"], None, "in use" if use else "")})
    if in_use is None and cur.get("running"):
        in_use = "custom"
    out = {"ok": True, "on": True, "agent": agent_name(home), "in_use": in_use, "running": bool(cur.get("running")),
           "model": cur.get("model") or "", "choices": choices, "custom": custom, "pair": pairing(home, bp, am),
           "switch": switch_news(state(home), cur.get("model") or "", brain_run_started(port, cur.get("pid") or 0) if cur.get("running") else None),
           "free": free_room(home),
           "hover": "One brain runs at a time; the lit one is in use. The card figure is the change from the brain in "
                    "use, measured from what each brain's server holds on the card."}
    if bp is None and nopicker_on():          # (12-07) a kit without a brain picker: the keys are greyed AND disabled, one line says why, one says what answers
        out.update(picker=False, nopicker=NOPICKER_LINE, served=served_info(home))
    if sv is not None:                        # (build 31) the card's own line: which brain serves, or "unknown" / "No brain answers now."
        out["serving"] = sm.words(sv, sv_label)
    if bp is not None and honest_on():        # (build 31) no start road = the switch keys are greyed with the reason, before any press
        why = road_refusal(None, home, bp, sv, unit_running=unit_running)
        out["road"] = {"ok": not why, "why": why}
    try:                                      # (build 31) the stored start and stop pairs: a read-out row; never breaks the card
        rv = roads_view(home, cfg, bp, sv, choices, custom, unit_running)
    except Exception as e:  # noqa: BLE001
        rv = {"mode": "report", "store": "", "rows": [], "would": {}, "problems": [], "hover": "",
              "line": "The stored start and stop commands could not be read (%s)." % type(e).__name__, "boot": {}}
    if rv is not None:
        out["roads"] = rv
        if "road" in out and rv.get("mode") == "act" and rv.get("rows"):
            out["road"] = _card_road_by_pairs(choices, custom)
    try:                                      # (build 32 §2) Easy/Dev mode & Crew lane metadata (only when CRISSA_PANEL_BRAIN_FLAGS != 0)
        import crissa_brain_flags as bf  # noqa: PLC0415
        if bf.on():
            out["brain_flags_on"] = True
            out["ops_lane"] = {
                "lane": "ops",
                "unit": bp.lane_of("ops")["unit"] if bp is not None else "ops.service",
                "model": cur.get("model") or "",
                "flags": bf.get_lane_flags("ops", home),
            }
            out["crew_lane"] = bf.crew_lane_summary(home)
    except Exception:  # noqa: BLE001 - optional metadata never breaks the brain card
        pass
    try:                                      # (build 32 §3) Dynamic Model Registry (only when CRISSA_MODELS_REGISTRY != 0)
        import crissa_models_registry as mr  # noqa: PLC0415
        if mr.on():
            out["registry_on"] = True
            out["registry"] = mr.merged_view(home, active_id=in_use, active_path=cur.get("model") or "")
    except Exception:  # noqa: BLE001 - optional metadata never breaks the brain card
        pass
    try:                                      # (build 32 Slice 9) Self-contained Core/Krew split & live VRAM fit
        import crissa_krew_vram_fit as kvf  # noqa: PLC0415
        if kvf.on():
            out["krew_vram_fit_on"] = True
    except Exception:  # noqa: BLE001 - optional metadata never breaks the brain card
        pass
    return out


def _card_road_by_pairs(choices: list, custom: list) -> dict:
    """(build 31, S90) With the stored pairs acting the card's own road is what the pairs say per brain (the same verdict the press
    asks): pressable when any brain that could be pressed has a whole pair; else the first such brain's own sentence. The old
    road's sentence (a brain service that did not start the brain answering) is not the reason for a brain the pairs cover."""
    rows = [x["road"] for x in list(choices) + list(custom) if isinstance(x.get("road"), dict)]
    if not rows or any(r["ok"] for r in rows):
        return {"ok": True, "why": ""}
    return {"ok": False, "why": rows[0]["why"]}


def pairing(home=None, bp=None, am=None) -> dict:
    """Do the server's flag (as pinned for the next start) and the agent's reasoning choice agree now?"""
    bp = picker() if bp is None else bp
    am = agent_mod() if am is None else am
    if bp is None or am is None:
        return {"ok": True, "why": ""}
    flag = str(bp.pinned("ops")["env"].get(config()["server_flag"], "0")) == "1"
    rf = str(am.load(_home(home)).get("brain") or "") == "reasoning-first"
    if flag == rf:
        return {"ok": True, "why": ""}
    return {"ok": False, "why": "The brain server's thinking-budget flag and the agent's reasoning choice disagree"}


# ---- the state of a switch (one at a time) --------------------------------------------------------------------------
def _state_file(home=None) -> Path:
    return _home(home) / "brain-switch.json"


def state(home=None) -> dict:
    try:
        d = json.loads(_state_file(home).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _put(home, **kw) -> dict:
    d = state(home)
    now_t = time.time()
    d.update(kw, at=now_t)
    if str(d.get("phase") or "") in NO_BRAIN_PHASES:
        d["heartbeat"] = now_t
    p = _state_file(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return d


RUNNING = ("measuring", "waiting", "switching", "testing", "putting_back")
NO_BRAIN_PHASES = ("switching", "testing", "putting_back")   # (build 31) minutes while no brain answers on the port
SWITCH_HEARTBEAT_S = 90.0                                    # dead-swap fallback: clears if heartbeat stops for 90 s


def touch_switch(home=None) -> None:
    """Refresh the swap heartbeat timestamp while a no-brain phase is actively running."""
    sw = state(home)
    if str(sw.get("phase") or "") in NO_BRAIN_PHASES:
        _put(home, heartbeat=time.time())


def brain_answering_live(home=None, expected_model: str = "", *, http=None) -> bool:
    """Fast local check: does a brain answer /v1/models (and match expected_model when served info is readable)?
    Never probes a live port under the test suite fence unless `http` is explicitly supplied."""
    if http is None and not live_probe_on():
        return False
    try:
        acfg = _agent_cfg(home)
        base = _base(acfg)
        if not base:
            return False
        sm = serving_mod()
        if sm is not None and not sm.is_local(base):
            return False
        key = str(acfg.get("key") or "")
        if http is not None:
            code, _ = http(base + "/models")
        else:
            code, _ = _http_json(base + "/models", None, key, 0.5)
        if code != 200:
            return False
        if expected_model and sm is not None:
            sv = serving_now(home, http=http)
            if sv is not None and sv.get("answering"):
                m = _is_serving(sv, expected_model)
                if m is False:
                    return False
        return True
    except Exception:  # noqa: BLE001
        return False


def swap_in_flight(home=None, *, now: float | None = None, stale_s: float | None = None, brain_up=None) -> dict | None:
    """(build 31) When a brain switch is currently in a no-brain phase (switching / testing / putting_back), heartbeat
    is fresh (default 90 s), and the brain is not already answering, return {"phase", "target", "age_s", "at", "heartbeat"};
    else None. Pure file read unless `brain_up` is given."""
    sw = state(home)
    ph = str(sw.get("phase") or "")
    if ph not in NO_BRAIN_PHASES:
        return None
    now_t = time.time() if now is None else float(now)
    try:
        at = float(sw.get("at") or 0.0)
        hb = float(sw.get("heartbeat") or at)
    except (TypeError, ValueError):
        at = hb = 0.0
    lim = float(SWITCH_HEARTBEAT_S if stale_s is None else stale_s)
    age = now_t - hb
    if hb <= 0.0 or age > lim or age < -60.0:
        return None
    if brain_up is not None:
        try:
            if brain_up(sw):
                return None
        except Exception:  # noqa: BLE001
            pass
    return {"phase": ph, "target": str(sw.get("target") or "").strip(), "age_s": int(max(0.0, age)),
            "at": at, "heartbeat": hb}


def mid_swap_line(info: dict | None) -> str:
    """(build 31) True, pronoun-free text notice for a turn arriving mid-swap (never 'Hang on', never 'a moment')."""
    ph = str((info or {}).get("phase") or "")
    target = str((info or {}).get("target") or "").strip()
    if ph == "putting_back":
        if target:
            return ("Putting the previous brain back right now after trying %s — this takes several minutes. "
                    "Try again when the switch finishes." % target)
        return "Putting the previous brain back right now — this takes several minutes. Try again when the switch finishes."
    if target:
        return "Switching brains to %s right now — this takes several minutes. Try again when the switch finishes." % target
    return "Switching brains right now — this takes several minutes. Try again when the switch finishes."


def during_summary(home=None, sw: dict | None = None) -> dict:
    """(build 31) Honest summary of what happens during the no-brain minutes of a swap (pronoun-free)."""
    info = swap_in_flight(home) if sw is None else (
        {"phase": str(sw.get("phase") or ""), "target": str(sw.get("target") or "")}
        if isinstance(sw, dict) and str(sw.get("phase") or "") in NO_BRAIN_PHASES else None
    )
    target = (info or {}).get("target") or ""
    if info:
        what = ("putting the previous brain back" if info["phase"] == "putting_back"
                else ("switching to " + target if target else "switching brains"))
        line = ("Quiet while %s (%s) — this takes several minutes. One silent pause clip (up to 9 s) plays per phase "
                "transition and the face rests on its plate loop otherwise; turns get a text notice until a brain answers."
                % (what, info["phase"].replace("_", " ")))
    else:
        line = ("During a switch, one silent pause clip (up to 9 s) plays at each phase transition and the face rests on "
                "its plate loop for the rest of the wait; turns get a text notice until a brain answers.")
    return {
        "active": bool(info),
        "phase": (info or {}).get("phase", ""),
        "target": target,
        "silent_pause_clips": True,
        "one_clip_per_phase": True,
        "spoken_filler": False,
        "spoken_mid_swap_turn": False,
        "turn_line": mid_swap_line(info),
        "line": line,
    }


def open_jobs(home=None) -> list[dict]:
    """(build 31) Queued or running background jobs on disk (<home>/jobs/job-*.json and <home>/team/jobs/*/job.json)."""
    h = _home(home)
    out: list[dict] = []
    jdir = h / "jobs"
    try:
        for p in sorted(jdir.glob("job-*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and str(d.get("state") or "") in ("queued", "running"):
                out.append({"source": "job_queue", "id": str(d.get("id") or p.stem),
                            "title": str(d.get("title") or d.get("kind") or p.stem).strip()[:80],
                            "state": str(d.get("state") or "")})
    except OSError:
        pass
    tdir = h / "team" / "jobs"
    try:
        for p in sorted(tdir.glob("*/job.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and str(d.get("state") or "") == "running" and not d.get("ended_at"):
                out.append({"source": "team", "id": str(d.get("id") or p.parent.name),
                            "title": str(d.get("title") or p.parent.name).strip()[:80],
                            "state": "running"})
    except OSError:
        pass
    return out


def _setup_running(home=None) -> bool:
    """Structured check of <home>/init-run.json status == 'running' (no free-text matching)."""
    try:
        d = json.loads((_home(home) / "init-run.json").read_text(encoding="utf-8"))
        return isinstance(d, dict) and d.get("status") == "running"
    except (OSError, ValueError):
        return False


def _read_bridge_health(health=None, *, probe_bridge: bool = True) -> tuple[str, dict | str | None]:
    """Read ear bridge /health as a structured status:
    ('ok', dict) | ('down', None) when nothing listens | ('error', reason) when unreadable | ('fenced', None)."""
    if isinstance(health, dict):
        return "ok", health
    if isinstance(health, Exception):
        return "error", type(health).__name__
    if health == "error":
        return "error", "unreadable"
    if not probe_bridge or not live_probe_on():
        return "fenced", None
    try:
        import crissa_ports  # noqa: PLC0415
        url = crissa_ports.url("bridge") + "/health"
        with _road_open(urllib.request.Request(url), 1.0) as r:
            d = json.loads(r.read(65536).decode("utf-8", "replace") or "{}")
            return ("ok", d) if isinstance(d, dict) else ("error", "bad_json")
    except urllib.error.URLError as e:
        if isinstance(e.reason, ConnectionRefusedError):
            return "down", None
        return "error", type(e).__name__
    except ConnectionRefusedError:
        return "down", None
    except Exception as e:  # noqa: BLE001
        return "error", type(e).__name__


def busy_refusal(home=None, *, health=None, jobs: list | None = None, probe_bridge: bool = True) -> str:
    """(build 31) '' when no conversation session, background job, or Setup run is open; else ONE plain, pronoun-free
    refusal sentence ending in 'Nothing was changed.' Reads ONLY structured fields (never words inside another module's
    text). Fails CLOSED when bridge /health is unreadable."""
    if _setup_running(home):
        return "Setup is running, so the brain cannot be switched now. Nothing was changed."
    found = open_jobs(home) if jobs is None else list(jobs)
    if found:
        if len(found) == 1:
            title = str(found[0].get("title") or found[0].get("id") or "").strip()
            tag = (" (%s)" % title) if title else ""
            return ("A background job is open%s, so the brain cannot be switched now. "
                    "Wait until it finishes or cancel it. Nothing was changed." % tag)
        return ("%d background jobs are open, so the brain cannot be switched now. "
                "Wait until they finish or cancel them. Nothing was changed." % len(found))
    st, h = _read_bridge_health(health, probe_bridge=probe_bridge)
    if st == "error":
        return ("Cannot tell whether a conversation session or job is open (the ear did not answer), "
                "so the brain cannot be switched now. Nothing was changed.")
    if st == "ok" and isinstance(h, dict):
        h_jobs = int(h.get("jobs_active") or 0)
        if h_jobs > 0:
            if h_jobs == 1:
                return ("A background job is open, so the brain cannot be switched now. "
                        "Wait until it finishes or cancel it. Nothing was changed.")
            return ("%d background jobs are open, so the brain cannot be switched now. "
                    "Wait until they finish or cancel them. Nothing was changed." % h_jobs)
        if h.get("session_open"):
            return ("A conversation session is open, so the brain cannot be switched now. "
                    "End the session first. Nothing was changed.")
        if h.get("dispatch_busy"):
            return ("A turn is with the brain right now, so the brain cannot be switched now. "
                    "Try again once it finishes. Nothing was changed.")
    return ""


def busy_status(home=None, *, mode: str = "report", health=None, probe_bridge: bool = False) -> dict:
    """(build 31) Structured busy status for the card view (no extra bridge HTTP GET on panel draw by default)."""
    jobs = open_jobs(home)
    why = busy_refusal(home, health=health, jobs=jobs, probe_bridge=probe_bridge)
    return {"busy": bool(why), "why": why, "jobs": jobs, "mode": mode}


# ---- which result is news: a test result belongs to the brain run it was taken on (build 30, P2) -----------------------
NEWS_S = 3600.0          # a result older than this is history, not the state, whatever else is known
_FAIL_PHASES = ("put_back", "put_back_down", "not_switched")


def process_started(pid: int, proc=None) -> float | None:
    """When a process began (epoch seconds), from /proc/<pid>/stat field 22 and the boot time; None = cannot tell."""
    root = Path(proc) if proc else _proc_root()
    try:
        raw = (root / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
        ticks = int(raw.rsplit(")", 1)[1].split()[19])
        btime = next(int(ln.split()[1]) for ln in (root / "stat").read_text().splitlines() if ln.startswith("btime "))
        return btime + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def brain_run_started(port: int, pid: int = 0) -> float | None:
    """When the brain run serving now began: the unit's main process when it has one, else the oldest card process that
    serves `port` (a container's server). None = cannot tell."""
    pids = [int(pid)] if pid and int(pid) > 1 else []
    if not pids:
        out = _run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"])
        for line in (out or "").splitlines():
            try:
                p = int(line.split(",")[0])
            except ValueError:
                continue
            if p > 1 and _serves_port(p, port):
                pids.append(p)
    times = [t for t in (process_started(p) for p in pids) if t]
    return min(times) if times else None


def switch_news(sw: dict, serving_model: str, run_started: float | None, now: float | None = None) -> dict:
    """The switch state as the panel may call it the CURRENT state. A switch in flight always is. A finished result is only
    while it is about the brain serving now: not older than the serving run's start, not for another model (a pass), and not
    older than NEWS_S. Else the page gets {"current": False, "note": "Last test <date>: failed."} and no phase, so nothing
    is drawn red; the raw result stays in the file."""
    if not isinstance(sw, dict) or not sw.get("phase"):
        return {}
    if sw["phase"] in RUNNING:
        return sw
    now = time.time() if now is None else now
    at = float(sw.get("at") or 0)
    age = max(0.0, now - at)
    stale = age > NEWS_S or bool(run_started and run_started > at + 5)
    if sw["phase"] == "passed" and sw.get("model") and serving_model and str(Path(sw["model"])) != str(Path(serving_model)):
        stale = True
    if not stale:
        return dict(sw, current=True, age_s=int(age))
    word = {"passed": "passed", "not_switched": "did not switch"}.get(sw["phase"], "failed")
    day = time.strftime("%Y-%m-%d", time.localtime(at)) if at else "unknown date"
    return {"current": False, "age_s": int(age), "at": at, "note": "Last test %s: %s." % (day, word)}


# ---- the stand-in-able world a switch runs in ------------------------------------------------------------------------
class World:
    """Everything a switch touches outside this module; a test hands in its own (fast sleep, a fake quiet)."""

    def __init__(self, home=None, *, quiet=None, say=None, sleep=time.sleep, now=time.monotonic, http=None, serving=None,
                 pause=None, busy_check=None):
        self.home = _home(home)
        self.quiet = quiet or self._kit_quiet
        self.say_hook = say
        self.sleep, self.now = sleep, now
        self.http = http or _http_json
        self.serving_hook = serving
        self.pause_hook = pause
        self.busy_check = busy_check or self._kit_busy

    def serving(self) -> dict | None:
        """(build 31) Which brain really serves now, over the switch's own wire (GET only). None = it cannot be read."""
        if self.serving_hook is not None:
            return self.serving_hook()
        key = str(_agent_cfg(self.home).get("key") or "")
        if self.http is _http_json:                       # a read never waits a chat's two minutes on a server that hangs
            return serving_now(self.home, http=lambda u: _http_json(u, None, key, 5.0))
        return serving_now(self.home, http=lambda u: self.http(u, None, key))

    def _kit_quiet(self) -> str:
        try:
            import crissa_skin_days  # noqa: PLC0415  the kit's own 'is it quiet now' (Setup, a line, a turn, a conversation)
            why = crissa_skin_days.busy_reason(self.home)
            if why:
                return why
        except Exception as e:  # noqa: BLE001
            return "cannot tell: %s" % type(e).__name__
        rm = roads_mod()
        if rm is not None and rm.wait_acts():             # (build 31, CRISSA_BRAIN_SWAP_WAIT=1) wait on open jobs only when acting
            jobs = open_jobs(self.home)
            if jobs:
                return "a background job is open (%s)" % (jobs[0].get("title") or jobs[0].get("id") or "job")
        return ""

    def _kit_busy(self) -> str:
        """(build 31) Immediate refusal check for an open session or open background job (does not consume self.quiet)."""
        return busy_refusal(self.home)

    def touch_switch(self) -> None:
        touch_switch(self.home)

    def pause_fill(self, op: str, *, phase: str = "", target: str = "", need_s: float = 6.0) -> dict | None:
        """(build 31, CRISSA_BRAIN_SWAP_WAIT) One silent pause clip per phase transition (never a spoken 'Hang on').
        off = nothing; report (shipped) = record wait_clip_would only, post nothing; act (1) = POST /v1/stall or hook."""
        rm = roads_mod()
        wmode = rm.wait_mode() if rm is not None else "report"
        if wmode == "off":
            return None
        body = ({"op": "play", "need_s": float(need_s), "line": "brain-swap", "by": "brain-swap"}
                if op == "play" else {"op": "end", "why": "brain swap finished", "by": "brain-swap"})
        rec = {"op": op, "phase": phase, "target": target, "active": op == "play",
               "silent": True, "one_clip_per_phase": True, "spoken_filler": False}
        if wmode != "act":
            _put(self.home, wait_clip_would=rec)
            return None
        _put(self.home, wait_clip=rec)
        if self.pause_hook is not None:
            try:
                return self.pause_hook(op, body)
            except Exception:  # noqa: BLE001
                return None
        if not live_probe_on():
            return None
        try:
            import tool_work_down  # noqa: PLC0415
            import crissa_ports  # noqa: PLC0415
            if not tool_work_down.stall_on():
                return None
            req = urllib.request.Request(
                crissa_ports.url("player") + "/v1/stall",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _road_open(req, 1.5) as r:
                return json.loads(r.read(65536).decode("utf-8", "replace") or "{}")
        except Exception:  # noqa: BLE001  no player or 404 never breaks a brain switch
            return None

    def say(self, text: str) -> None:
        d = state(self.home)
        said = list(d.get("say") or [])
        said.append({"text": text, "at": time.time()})
        _put(self.home, say=said[-10:])
        if self.say_hook:
            try:
                self.say_hook(text)
            except Exception:  # noqa: BLE001
                pass

    def restart(self, unit: str) -> tuple[bool, str]:
        try:
            r = subprocess.run(["systemctl", "--user", "restart", unit], capture_output=True, text=True, timeout=120)
            return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:200]
        except (OSError, subprocess.SubprocessError) as e:
            return False, str(e)[:200]

    def run(self, argv: list, timeout: float = 180.0) -> tuple[int, str]:
        """(build 31) One STORED start or stop command (crissa_brain_roads.run_cmd: no shell, a time limit)."""
        rm = roads_mod()
        return rm.run_cmd(argv, timeout) if rm is not None else (126, "this kit carries no command runner")

    def card_servers(self, port: int) -> list:
        """(build 31) The server processes started on `port` that hold the card now ([] = none, or no card to ask)."""
        sm = serving_mod()
        try:
            return sm.servers_on(port, proc=_proc_root()) if sm is not None else []
        except Exception:  # noqa: BLE001
            return []

    def card_free_gb(self) -> float | None:
        """(build 31) The card's free memory now, in its own GB (MiB / 1024); None = it cannot be read."""
        b = card_free_bytes()
        return None if b is None else b / float(1024 * MIB)


def _http_json(url: str, body: dict | None = None, key: str = "", timeout: float = 120.0) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    h = {"Content-Type": "application/json"}
    if key:
        h["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
    try:
        with _road_open(req, timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (OSError, ValueError):
        return 0, {}


def _agent_cfg(home) -> dict:
    am = agent_mod()
    return am.load(_home(home)) if am else {}


def _base(cfg: dict) -> str:
    am = agent_mod()
    u = am.chat_url(cfg) if am else str(cfg.get("url") or "")
    return u[: -len("/chat/completions")] if u.endswith("/chat/completions") else u


def _port_of_agent(home=None) -> int:
    import urllib.parse  # noqa: PLC0415
    try:
        return int(urllib.parse.urlsplit(str(_agent_cfg(home).get("url") or "")).port or 8000)
    except (ValueError, TypeError):
        return 8000


# ---- the brain test ------------------------------------------------------------------------------------------------
SPEED_ASK = "Count from one to forty in words, separated by commas."
ANSWER_ASK = "In one short sentence: what is two plus two?"
TOOL = {"type": "function", "function": {"name": "get_time", "description": "The current time on this computer.",
                                         "parameters": {"type": "object", "properties": {}}}}
TOOL_ASK = "What time is it? Use the get_time tool."
SIDE_TURN = [{"role": "system", "content": "Read the person's turn. Answer only JSON: {\"done\": true|false, "
                                           "\"to_me\": true|false}."},
             {"role": "user", "content": "Hey, what's the weather like today?"}]
SIDE_LOOKUP = [{"role": "system", "content": "Say one short sentence telling the person you are looking it up now."},
               {"role": "user", "content": "Look up Genesis chapter one."}]


def with_prefix(payload: dict, prefix: str) -> dict:
    """modules/ear/crissa_bridge/reasoning_first.with_prefix, the same bytes (a test holds them equal): the side-ask
    shape that made Inkling's side asks answer (share RESULT-20261205-inkling-side-ask-fix-test.md)."""
    out = copy.deepcopy(payload)
    out["messages"] = list(out.get("messages") or []) + [{"role": "assistant", "content": prefix}]
    out["continue_final_message"] = True
    return out


def _text(reply: dict) -> str:
    try:
        return str(((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    except (AttributeError, IndexError):
        return ""


def _budget() -> str:
    for d in ("crissa_bridge", "crissa_bridge"):
        p = ROOT / "modules" / "ear" / d / "reasoning_first_budget.json"
        try:
            s = json.loads(p.read_text(encoding="utf-8")).get("custom_logit_processor")
            if isinstance(s, str) and s.strip():
                return s
        except (OSError, ValueError):
            continue
    return ""


def speed(world: World, cfg: dict) -> float | None:
    """Tokens a second on one fixed ask, from the server's own usage count; None = it did not answer."""
    body = {"model": cfg.get("model") or "ops", "messages": [{"role": "user", "content": SPEED_ASK}],
            "max_tokens": 200, "temperature": 0, "stream": False}
    t0 = time.monotonic()
    code, r = world.http(_base(cfg) + "/chat/completions", body, str(cfg.get("key") or ""))
    dt = max(1e-3, time.monotonic() - t0)
    try:
        n = int((r.get("usage") or {}).get("completion_tokens") or 0)
    except (TypeError, ValueError, AttributeError):
        n = 0
    return (n / dt) if code == 200 and n > 0 else None


def as_bridge_on(env=None) -> bool:
    # 1 (shipped) | 0: at 1 the brain test's two side asks are built by the function the bridge's real side asks use (crissa_agent.small_ask_keys, caps, temperature); at 0 they are the bare asks of before, byte for byte
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BRAIN_TEST_AS_BRIDGE", "1")).strip().lower() not in _FALSE


def row_thinking_of(t: dict, bp) -> dict | None:
    """The `thinking` field of the target's preset row (how its brain is kept from reasoning in a small ask), or None."""
    try:
        key = str((t.get("choice") or {}).get("preset") or "") if t.get("kind") == "choice" else ""
        for p in presets_of(bp) if (bp is not None and key) else []:
            if p.get("key") == key and isinstance(p.get("thinking"), dict):
                return p["thinking"]
    except Exception:  # noqa: BLE001
        pass
    return None


FAILED_CHECK_WORDS = {"answers": "it did not answer a plain question",
                      "uses_a_tool": "it did not use a tool when asked to",
                      "side_turn": "it gave no answer to the short question that reads a turn",
                      "side_lookup": "it gave no short line to say before a look-up",
                      "thinking_budget": "its thinking limit did not hold",
                      "speed": "it was too slow"}


def failed_checks_sentence(label: str, checks: dict) -> str:
    """The plain reason a brain test failed, naming each check that did (the card shows it as the switch's `why`)."""
    bad = [FAILED_CHECK_WORDS.get(k, k.replace("_", " ")) for k, v in (checks or {}).items()
           if v is False and k not in ("starts", "is_the_new_brain")]
    if not bad:
        return ""
    return "%s failed its test: %s." % (label, "; ".join(bad))


def brain_test(world: World, cfg: dict, *, reasoning_first: bool, old_speed: float | None, share: float,
               row_thinking: dict | None = None, prefix_retry: bool | None = None, floor: float | None = None) -> dict:
    """Pass = every check passes. Each check's result is kept, so a fail says which. floor = the target row's own lowest speed
    (S114): used only at CRISSA_BRAIN_SPEED_RULE=row; at old (shipped) the speed is compared with the old brain's, as before."""
    url, key, model = _base(cfg) + "/chat/completions", str(cfg.get("key") or ""), cfg.get("model") or "ops"
    checks: dict = {}

    def ask(messages, **kw):
        b = {"model": model, "messages": messages, "stream": False}
        b.update(kw)
        return world.http(url, b, key)

    code, r = ask([{"role": "user", "content": ANSWER_ASK}], max_tokens=512)
    checks["answers"] = code == 200 and bool(_text(r).strip())
    code, r = ask([{"role": "user", "content": TOOL_ASK}], tools=[TOOL], tool_choice="auto", max_tokens=512)
    try:
        calls = ((r.get("choices") or [{}])[0].get("message") or {}).get("tool_calls") or []
    except (AttributeError, IndexError):
        calls = []
    checks["uses_a_tool"] = code == 200 and bool(calls)
    retry = reasoning_first if prefix_retry is None else bool(prefix_retry)
    for name, msgs, prefix, cap in (("side_turn", SIDE_TURN, "{", 80), ("side_lookup", SIDE_LOOKUP, "", 40)):
        body = {"model": model, "messages": msgs, "max_tokens": cap, "stream": False}
        if as_bridge_on():                                   # (build 31) asked as the bridge asks: the one function, its caps, its temperature
            am = agent_mod()
            if am is not None and hasattr(am, "small_ask_keys"):
                body.update(max_tokens=am.SMALL_ASK_CAPS[name], temperature=am.SMALL_ASK_TEMPERATURE)
                body.update(am.small_ask_keys(True, row_thinking))
        code, r = world.http(url, body, key)
        txt = _text(r) if code == 200 else ""
        if not txt.strip() and retry:                        # the choice's side_ask_prefix "auto": once more, prefixed
            code, r = world.http(url, with_prefix(body, prefix), key)
            txt = _text(r) if code == 200 else ""
        checks[name] = bool(txt.strip())
    if reasoning_first:
        s = _budget()
        if s:
            code, r = ask([{"role": "user", "content": ANSWER_ASK}], max_tokens=512, custom_logit_processor=s,
                          custom_params={"thinking_budget": 64})
            checks["thinking_budget"] = code == 200 and bool(_text(r).strip())
    sp = speed(world, cfg)
    if floor is not None and speed_rule() == "row":
        checks["speed"] = sp is not None and sp >= float(floor)
    else:
        checks["speed"] = sp is not None and (old_speed is None or sp >= share * old_speed)
    return {"ok": all(checks.values()), "checks": checks, "tok_s": None if sp is None else round(sp, 1),
            "old_tok_s": None if old_speed is None else round(old_speed, 1), "share": share}


def wait_ready(world: World, cfg: dict, limit_s: float, poll_s: float) -> bool:
    t0 = world.now()
    while world.now() - t0 <= limit_s:
        world.touch_switch()
        code, _ = world.http(_base(cfg) + "/models", None, str(cfg.get("key") or ""))
        if code == 200:
            return True
        world.sleep(poll_s)
    return False


CONFIRM_N = 3            # reads in a row that find another (or an untold) model before the wait gives up on the new one


def wait_new(world: World, t: dict, since: float, limit_s: float, poll_s: float) -> tuple[str, dict | None]:
    """(build 31) Wait until the TARGET's own model folder is the one serving, not until anything answers on the port.
    -> (verdict, the last read): "new" = it serves; "old" = a server that began before the restart still holds the port
    (it was never stopped); "other" = another model answers; "unknown" = a model answers and which one cannot be told;
    "down" = nothing answered in time. "other" / "unknown" are believed after CONFIRM_N reads in a row."""
    t0, seen, last = world.now(), 0, ("down", None)
    while world.now() - t0 <= limit_s:
        world.touch_switch()
        s = world.serving()
        if s is not None and s.get("answering"):
            stale = [x for x in (s.get("servers") or []) if x.get("started") and x["started"] < since - 5.0]
            m = _is_serving(s, t["model"])
            if stale:
                return "old", s
            if m is True:
                return "new", s
            seen += 1
            last = ("other" if m is False else "unknown", s)
            if seen >= CONFIRM_N:
                return last
        else:
            seen = 0
        world.sleep(poll_s)
    return last


def unit_there(bp) -> bool:
    """Is the brain service the picker restarts installed on this computer? The picker's own read where it has one."""
    f = getattr(bp, "unit_installed", None)
    if callable(f):
        return bool(f("ops"))
    name = bp.lane_of("ops")["unit"]
    dirs = [bp.dropin_path("ops").parent.parent, Path("/etc/systemd/user"), Path("/usr/lib/systemd/user")]
    return any((d / name).is_file() for d in dirs)


def _off_this_computer(home) -> str:
    """The sentence when the agent file's address is not on this computer ('' when it is, or it cannot be told)."""
    sm = serving_mod()
    if sm is None:
        return ""
    try:
        base = _base(_agent_cfg(home))
    except Exception:  # noqa: BLE001
        base = ""
    if base and not sm.is_local(base):
        return ("The brain %s talks to is set in Connect to %s, which is not on this computer, so there is no brain "
                "here to switch. Nothing was changed." % (agent_name(home), sm.host_port(base)[0] or "another address"))
    return ""


def road_refusal(t: dict | None, home=None, bp=None, serving: dict | None = None, unit_running: bool | None = None) -> str:
    """(build 31) '' when a START ROAD exists on this computer for the target `t` (None = for any brain); else ONE plain
    sentence. Asked FIRST, before the measure, the wait and the announce; nothing is written by it. The first road is the
    brain service the picker restarts, so it is no road when: that service is not installed; the brain answering now was
    not started by it (a restart of the service would leave that brain holding the port and the card); the agent file's
    address is not on this computer. `serving` = a crissa_brain_serving.read() when one was made.
    The second road (CRISSA_BRAIN_SWAP_ROAD at 1, a named target): the stored start and stop pairs. Where pairs are stored
    they ARE the road: whole for the target and for the brain answering now = '', anything less = the plan's own sentence."""
    bp = picker() if bp is None else bp
    if bp is None:
        return "no brain picker on this computer: its brain is not switched from here"
    rm = roads_mod()
    if t is not None and rm is not None and rm.acts():      # (build 31) THE STORED PAIRS are the road wherever they are stored
        p = pair_plan(t, home, bp, serving)
        if p is not None and (p["ok"] or p["stored"]):
            return _off_this_computer(home) or ("" if p["ok"] else p["why"])
    unit = bp.lane_of("ops")["unit"]
    if not unit_there(bp):
        return ("No way to start a brain is installed on this computer (the brain service %s is missing), so nothing can "
                "be switched from here. Nothing was changed." % unit)
    why = _off_this_computer(home)
    if why:
        return why
    if serving is not None and serving.get("answering"):
        if unit_running is None:
            unit_running = bool(bp.current("ops").get("running"))
        if not unit_running:
            name = _serving_name(serving)
            return ("The brain answering now (%s) was not started by the brain service this switch restarts (%s), so the "
                    "switch cannot stop it to start another. Nothing was changed."
                    % (name if name != "unknown" else "which model: unknown", unit))
    return ""


# ---- the switch ----------------------------------------------------------------------------------------------------
def _target(body: dict, cfg: dict, bp) -> dict | None:
    cid = str((body or {}).get("choice") or "")
    if cid:
        ch = next((c for c in cfg["choices"] if c["id"] == cid), None)
        return None if ch is None else {"kind": "choice", "choice": ch, "label": ch["label"],
                                        "model": _model_of(ch, bp), "agent_brain": str(ch.get("agent_brain") or "")}
    path = str((body or {}).get("custom") or "")
    if path:
        return {"kind": "custom", "label": Path(path).name, "model": path, "agent_brain": ""}
    return None


def refusal(body: dict, home=None, http=None, *, health=None) -> tuple[str, dict | None]:
    """('' , target) = may start; else (why, None). Nothing is written by this."""
    cfg, bp, am = config(), picker(), agent_mod()
    if bp is None:
        return "no brain picker on this computer: its brain is not switched from here", None
    if am is None:
        return "no agent file module in this kit", None
    if not bp.enabled():
        return "the brain picker is off (HOUSE_BRAIN_PICKER=0)", None
    if state(home).get("phase") in RUNNING and _RUN.get("thread") is not None and _RUN["thread"].is_alive():
        return "a switch is already running", None
    t = _target(body, cfg, bp)
    if t is None:
        return "no such brain", None
    if t["kind"] == "choice":
        why = pair_error(t["choice"], cfg, bp) or agent_can_hold(t["agent_brain"], am)
        if why:
            return why, None
    else:
        allowed = {str(Path(b["path"])) for b in brains_on_disk(home)}
        if str(Path(t["model"])) not in allowed:
            return "that folder is not a brain on this computer", None
    if not t["model"] or not Path(t["model"], "config.json").is_file():
        return "not on this computer", None
    cur = bp.current("ops")
    sv = serving_now(home, http) if honest_on() else None
    told = _is_serving(sv, t["model"]) if (sv is not None and sv.get("answering")) else None
    if told is True:                                   # (build 31) the brain really serving IS this one, however it was started
        return "already in use", None
    if told is None and cur.get("running") and str(Path(cur.get("model") or "")) == str(Path(t["model"])):
        return "already in use", None
    if honest_on():                                    # (build 31) a start road FIRST: refused here, before any wait or announce
        why = road_refusal(t, home, bp, sv, unit_running=bool(cur.get("running")))
        if why:
            return why, None
    rm = roads_mod()
    if rm is not None and rm.acts():                   # (build 31) refuse open session or background job at once when acting
        bwhy = busy_refusal(home, health=health)
        if bwhy:
            return bwhy, None
    return "", t


def _write_server(bp, t: dict) -> None:
    """The server half: brain_picker's ONE drop-in (a preset by set_brain; a custom folder as OPS_MODEL alone, the same
    file and pattern). Never restarts and owes nothing: the switch restarts at its own quiet moment."""
    if t["kind"] == "choice":
        got = bp.set_brain(t["choice"]["preset"], by="control-panel brain card", owe=lambda *a, **k: None)
        if not got.get("ok"):
            raise RuntimeError(got.get("refused") or "the brain picker refused")
        return
    text = ("# ops brain: %s (a folder on this computer) - written by lib/crissa_panel_brain.py from the Control Panel, %s.\n"
            "# Rollback: rm this file && systemctl --user daemon-reload, then a restart of ops.service.\n"
            "[Service]\nEnvironment=%s=%s\n" % (t["label"], time.strftime("%Y-%m-%d %H:%M"),
                                                 bp.lane_of("ops")["model_env"], t["model"]))
    bp._atomic_write(bp.dropin_path("ops"), text)
    bp.daemon_reload()


def _restore_server(bp, old_text: str | None) -> None:
    p = bp.dropin_path("ops")
    if old_text is None:
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    else:
        bp._atomic_write(p, old_text)
    bp.daemon_reload()


def _agent_keys(am, home) -> dict:
    try:
        cur = json.loads(am.path(_home(home)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    return {k: cur[k] for k in am.BRAIN_KEYS if k in cur} if hasattr(am, "BRAIN_KEYS") else {}


def _restore_agent(am, home, old_keys: dict) -> None:
    """Put the agent file's brain keys back exactly as they were (other keys untouched). A kit with no brain keys, or a
    file whose keys are already the old ones, is not written at all."""
    if not hasattr(am, "BRAIN_KEYS") or _agent_keys(am, home) == old_keys:
        return
    p = am.path(_home(home))
    try:
        cur = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(cur, dict):
            cur = {}
    except (OSError, ValueError):
        cur = {}
    for k in getattr(am, "BRAIN_KEYS", ()):
        cur.pop(k, None)
    cur.update(old_keys)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=1)
    os.replace(tmp, p)


def write_pair(t: dict, home=None, bp=None, am=None) -> dict:
    """Both halves, or neither: the drop-in first, then the agent's choice; a failed second half puts the first back.
    Returns what was there before ({dropin, agent}) for the way back."""
    bp = picker() if bp is None else bp
    am = agent_mod() if am is None else am
    p = bp.dropin_path("ops")
    old = {"dropin": p.read_text(encoding="utf-8") if p.is_file() else None, "agent": _agent_keys(am, home)}
    _write_server(bp, t)
    try:
        if hasattr(am, "BRAIN_KEYS"):
            am.save({"brain": t["agent_brain"]}, _home(home))
        elif t["agent_brain"]:
            raise ValueError("this kit has no brain choice")
    except Exception:
        _restore_server(bp, old["dropin"])
        raise
    return old


def put_back(old: dict, home=None, bp=None, am=None) -> None:
    bp = picker() if bp is None else bp
    am = agent_mod() if am is None else am
    _restore_server(bp, old.get("dropin"))
    _restore_agent(am, home, old.get("agent") or {})


SAID = {"announce": "Switching brains now. Quiet for a few minutes.",
        "passed": "The brain switch worked.",
        "failed": "The new brain failed its test, so I put the old one back.",
        "failed_down": "The new brain failed its test and the old one did not come back. It needs a look."}


NOT_NEW = {"old": "The brain that was serving (%(now)s) still holds the port: the restart did not stop it, so %(target)s never served.",
           "other": "After the start the brain answering is %(now)s, not %(target)s.",
           "unknown": "After the start a model answers, but which model it is cannot be told, so the switch to %(target)s is not confirmed.",
           "down": "%(target)s did not answer in time."}


def _said(key: str, serving: dict | None, honest: bool) -> str:
    """The line said once at the end; with the honest switch it also says what serves now (never a guess)."""
    if not honest or serving is None:
        return SAID[key]
    name = _serving_name(serving)
    tail = {"not answering": " No brain answers now.", "unknown": " Which model serves now cannot be told."}.get(
        name, " Serving now: %s." % name)
    return SAID[key] + tail


SWAP_KEYS = ("road", "plan", "ran", "room", "boot")       # what a swap by the stored pairs adds to the state file
SAID_SWAP = {"no_start": "The new brain did not start, so I put the old one back.",
             "no_start_still": "The new brain was not started. The old one is still serving.",
             "failed_none": "The new brain failed its test, so I stopped it. No brain was running before, and none is now."}


def _drop(home, *keys) -> None:
    """Take an earlier switch's keys out of the state file, so a later switch never carries another's record."""
    d = state(home)
    if not any(k in d for k in keys):
        return
    for k in keys:
        d.pop(k, None)
    p = _state_file(home)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def wait_card(world: World, port: int, limit_s: float, poll_s: float) -> tuple[bool, list]:
    """(build 31) Wait until nothing answers at the brain's address AND no server started on its port holds the card.
    -> (clear, the server processes still on the card at the limit)."""
    t0 = world.now()
    while True:
        world.touch_switch()
        s = world.serving()
        pids = world.card_servers(port)
        if not (s is not None and s.get("answering")) and not pids:
            return True, []
        if world.now() - t0 > limit_s:
            return False, pids
        world.sleep(poll_s)


def wait_serving(world: World, model: str, limit_s: float, poll_s: float) -> tuple[bool, dict | None]:
    """(build 31) Wait until the model folder `model` is the one serving (the way back: is the old brain answering again?)."""
    t0 = world.now()
    while True:
        world.touch_switch()
        s = world.serving()
        if s is not None and s.get("answering") and _is_serving(s, model) is True:
            return True, s
        if world.now() - t0 > limit_s:
            return False, s
        world.sleep(poll_s)


def wait_room(world: World, need_gb: float, limit_s: float, poll_s: float) -> dict | None:
    """(build 31) The card's free memory against the target's need, read until there is room or the limit passes.
    {"need_gb", "free_gb", "enough"}; None = the card's free memory cannot be read (then nothing is checked)."""
    t0 = world.now()
    while True:
        world.touch_switch()
        free = world.card_free_gb()
        if free is None:
            return None
        if free >= need_gb or world.now() - t0 > limit_s:
            return {"need_gb": round(need_gb, 1), "free_gb": round(free, 1), "enough": free >= need_gb}
        world.sleep(poll_s)


def _old_model(serving: dict | None) -> str:
    ident = (serving or {}).get("identity") or {}
    return str(ident.get("path") or ident.get("name") or "")


def _guard_no_brain(world: World, target: str, fn):
    """Run a no-brain swap/switch phase body; when CRISSA_BRAIN_SWAP_WAIT acts, end any pause clip and clear a stuck
    phase truthfully on unexpected exception (inert at shipped 'report' and '0')."""
    if not roads_mod().wait_acts():
        return fn()
    try:
        return fn()
    except BaseException:
        world.pause_fill("end", phase="error", target=target)
        if str(state(world.home).get("phase") or "") in NO_BRAIN_PHASES:
            _put(world.home, phase="interrupted",
                 why="the switch stopped unexpectedly; which brain serves is not known")
        raise


def run_swap(t: dict, world: World, plan: dict, before: dict | None) -> dict:
    """(build 31) The switch by THE STORED PAIRS, in the calling thread: stop the brain serving by its own stored stop, wait
    for the card, start the target, wait for the target's own model, test it; on any failure stop the target and start the
    old brain again. Every command run is kept in the state (`ran`: the command, its exit code, its last words)."""
    cfg, bp, am, home = config(), picker(), agent_mod(), world.home
    rm = roads_mod()
    port = _port_of_agent(home)
    poll, ready_s, stop_s = float(cfg["poll_s"]), float(cfg["ready_timeout_s"]), float(cfg["stop_wait_s"])
    ran: list = []

    def do(step: dict) -> int:
        code, words = world.run(list(step["argv"]), float(cfg["road_cmd_timeout_s"]))
        ran.append({"do": step["do"], "brain": step["brain"], "command": rm.show(step["argv"]), "exit": int(code),
                    "output": str(words or "")[-200:]})
        _put(home, ran=ran)
        return int(code)

    bwhy = world.busy_check()
    if bwhy:                                     # (build 31) open session or background job: refuse at once, before speed/wait/announce
        return _put(home, phase="not_switched", target=t["label"], model=t["model"], checks=None, why=bwhy,
                    serving=_serving_name(before))
    _put(home, phase="measuring", target=t["label"], model=t["model"], checks=None, why="", serving="", road="stored pair",
         plan=plan["lines"], ran=[])
    old_speed = speed(world, _agent_cfg(home)) if plan["old"] else None
    if old_speed is None and _old_model(before):
        kept = (holds(home).get(_old_model(before)) or {}).get("tok_s")
        old_speed = float(kept) if isinstance(kept, (int, float)) else None
    _put(home, phase="waiting", old_tok_s=old_speed)
    t0 = world.now()
    while True:
        why = world.quiet()
        if not why:
            break
        bwhy = world.busy_check()                # structured busy check (never word matching on quiet text)
        if bwhy:
            return _put(home, phase="not_switched", why=bwhy, serving=_serving_name(before))
        if world.now() - t0 > float(cfg["quiet_wait_s"]):
            return _put(home, phase="not_switched", why="it never went quiet: " + why)
        _put(home, phase="waiting", why=why)
        world.sleep(poll)
    bwhy = world.busy_check()                    # re-check after waiting for a line on air (a session or job may have opened)
    if bwhy:
        return _put(home, phase="not_switched", why=bwhy, serving=_serving_name(before))
    before = world.serving()                     # the wait can be long: the road and the plan are read again before anything is said or run
    why = road_refusal(t, home, bp, before)
    plan = None if why else _swap_plan(t, home, bp, before)
    if plan is None:
        return _put(home, phase="not_switched", serving=_serving_name(before),
                    why=why or "The stored start and stop pairs are no longer the road for this switch. Nothing was changed.")
    old_model = _old_model(before)
    steps = {s["do"]: s for s in plan["steps"]}
    back = {s["do"]: s for s in plan["back"]}
    world.say(SAID["announce"])
    _put(home, phase="switching", why="", plan=plan["lines"])
    world.pause_fill("play", phase="switching", target=t["label"])
    return _guard_no_brain(world, t["label"], lambda: _run_swap_body(
        t, world, plan, before, cfg, am, rm, home, port, poll, ready_s, stop_s, ran, do, old_speed, old_model, steps, back))


def _run_swap_body(t, world, plan, before, cfg, am, rm, home, port, poll, ready_s, stop_s, ran, do,
                   old_speed, old_model, steps, back) -> dict:
    old_agent = _agent_keys(am, home)
    res = {"ok": False, "checks": {"starts": False}}
    fail, started, got = "", False, None
    since = time.time()
    if "stop" in steps:
        code = do(steps["stop"])
        if code != 0:
            who = steps["stop"]["brain"]
            now = world.serving()
            if now is not None and now.get("answering") and old_model and _is_serving(now, old_model) is True:
                world.pause_fill("end", phase="not_switched", target=t["label"])
                world.say(_said_swap("no_start_still", now))
                return _put(home, phase="not_switched", serving=_serving_name(now), checks=res["checks"],
                            why="The stop command for %s ended with %d, and %s still serves. Nothing else was changed." % (who, code, who))
            fail = "The stop command for %s ended with %d." % (who, code)
    if not fail:
        clear, _pids = wait_card(world, port, stop_s, poll)
        if not clear and "stop" in steps:
            fail = ("%s's server did not leave the card and its port in %g s after its stop command, so %s was not started."
                    % (steps["stop"]["brain"], stop_s, t["label"]))
        elif not clear:
            fail = "A server is on the card at the brain's port though no brain answers, so %s was not started." % t["label"]
    if not fail and rm.room_mode() != "off":     # room for the target: recorded; acted on only at CRISSA_BRAIN_SWAP_ROOM=1
        need = need_gb_of(t)
        room = wait_room(world, need, min(stop_s, 30.0), poll) if need else None
        if room is not None:
            acted = rm.room_mode() == "act" and not room["enough"]
            _put(home, room=dict(room, acted=acted))
            if acted:
                fail = ("There is not room on the card for %s: it needs %s GB free and %s GB is free."
                        % (t["label"], gb_word(room["need_gb"]), gb_word(room["free_gb"])))
    if not fail:
        try:                                     # the agent half moves with the server half (put back below on any failure)
            if hasattr(am, "BRAIN_KEYS"):
                am.save({"brain": t["agent_brain"]}, _home(home))
            elif t["agent_brain"]:
                raise ValueError("this kit has no brain choice")
        except Exception as e:  # noqa: BLE001
            fail = "The agent's brain choice could not be written (%s), so %s was not started." % (str(e)[:120], t["label"])
    if not fail:
        started = True
        code = do(steps["start"])
        if code != 0:
            words = ran[-1]["output"][-160:]
            fail = "The start command for %s ended with %d%s." % (t["label"], code, (": " + words.rstrip(".")) if words else "")
    tested = False
    if not fail:
        verdict, got = wait_new(world, t, since, ready_s, poll)
        up = verdict == "new"
        if verdict != "down":
            res["checks"] = {"starts": True, "is_the_new_brain": up}
        if not up:
            fail = NOT_NEW[verdict] % {"now": _serving_name(got) or "unknown", "target": t["label"]}
    if not fail:
        _put(home, phase="testing")
        world.pause_fill("play", phase="testing", target=t["label"])
        tested = True
        res = brain_test(world, _agent_cfg(home), reasoning_first=t["agent_brain"] == "reasoning-first", old_speed=old_speed,
                         share=float(cfg["speed_share"]), floor=speed_floor_for(t), row_thinking=row_thinking_of(t, picker()),
                         prefix_retry=t["agent_brain"] in ("reasoning-first", "side-prefix"))
        got = world.serving()                    # "passed" is written only while the new brain is still the one serving
        still = _is_serving(got, t["model"]) is True
        res["checks"] = dict({"starts": True, "is_the_new_brain": still}, **res["checks"])
        if not still:
            res["ok"] = False
            fail = NOT_NEW["other"] % {"now": _serving_name(got) or "unknown", "target": t["label"]}
        elif not res["ok"]:                      # (build 31) a failed test says which checks failed: the put-back's reason was empty
            fail = failed_checks_sentence(t["label"], res["checks"])
    if res["ok"] and not fail:
        keep_hold(t["model"], home, card_bytes=card_hold_bytes(port), tok_s=res.get("tok_s"))
        boot = ""
        if cfg.get("boot_follows_switch", True):  # the choice survives a boot: the store's boot brain is the brain switched to
            try:
                b = rm.set_boot(home, plan["target"])
                boot = str(b.get("boot") or "") if b.get("ok") else ""
            except OSError:
                boot = ""
        world.pause_fill("end", phase="passed", target=t["label"])
        world.say(_said("passed", got, True))
        _trigger_knowledge_refresh("models", force=True)
        return _put(home, phase="passed", checks=res["checks"], tok_s=res.get("tok_s"), why="", serving=_serving_name(got),
                    boot=boot)
    # ---- the way back: the agent half, then the target off the card, then the old brain by its own start
    _put(home, phase="putting_back", checks=res["checks"], why=fail)
    world.pause_fill("play", phase="putting_back", target=t["label"])
    _restore_agent(am, home, old_agent)
    why = fail
    if started:
        do(back["stop"])
        clear, _pids = wait_card(world, port, stop_s, poll)
        if not clear:
            why = (why + " " if why else "") + "After its stop command %s's server is still on the card." % t["label"]
    if "start" in back:
        do(back["start"])
        ok_back, after = wait_serving(world, old_model, ready_s, poll)
        if not ok_back and after is not None and after.get("answering"):
            why = (why + " " if why else "") + "After the put-back the brain answering is %s, not %s." % (
                _serving_name(after), _serving_name(before))
        key = ("failed" if tested or res["checks"].get("starts") else "no_start") if ok_back else "failed_down"
    else:                                        # no brain answered before the press: none must answer after a failed one
        after = world.serving()
        ok_back = not (after is not None and after.get("answering"))
        key = "failed_none" if ok_back else "failed_down"
    world.pause_fill("end", phase="put_back" if ok_back else "put_back_down", target=t["label"])
    world.say(_said_swap(key, after))
    return _put(home, phase="put_back" if ok_back else "put_back_down", checks=res["checks"], tok_s=res.get("tok_s"),
                why=why, serving=_serving_name(after))


def _said_swap(key: str, serving: dict | None) -> str:
    """The end line of a swap by the stored pairs: the switch's own lines, plus three of this road's; what serves now is added."""
    if key in SAID:
        return _said(key, serving, True)
    name = _serving_name(serving) if serving is not None else ""
    tail = {"": "", "not answering": " No brain answers now.", "unknown": " Which model serves now cannot be told."}.get(
        name, " Serving now: %s." % name)
    return SAID_SWAP[key] + ("" if key == "failed_none" else tail)


def run_switch(t: dict, world: World) -> dict:
    """The whole switch, in the calling thread. Returns the final state."""
    cfg, bp, am, home = config(), picker(), agent_mod(), world.home
    unit = bp.lane_of("ops")["unit"]
    honest = honest_on() and serving_mod() is not None
    before = None
    if roads_mod() is not None and roads_mod().mode() != "off":
        _drop(home, *SWAP_KEYS)                  # an earlier swap's record (its commands, its room figures) never rides along
    if honest:                                   # (build 31) a start road FIRST: before the measure, the wait and the announce
        before = world.serving()
        why = road_refusal(t, home, bp, before)
        if why:
            return _put(home, phase="not_switched", target=t["label"], model=t["model"], checks=None, why=why,
                        serving=_serving_name(before))
        plan = _swap_plan(t, home, bp, before)   # (build 31) the stored start and stop pairs are the road: the swap runs by them
        if plan is not None:
            return run_swap(t, world, plan, before)
    rm = roads_mod()
    if rm is not None and rm.acts():
        bwhy = world.busy_check()
        if bwhy:
            return _put(home, phase="not_switched", target=t["label"], model=t["model"], checks=None, why=bwhy,
                        **({"serving": _serving_name(before)} if honest else {}))
    _put(home, phase="measuring", target=t["label"], model=t["model"], checks=None, why="", **({"serving": ""} if honest else {}))
    acfg = _agent_cfg(home)
    old_speed = speed(world, acfg)
    if old_speed is None:
        kept = (holds(home).get(bp.current("ops").get("model") or "") or {}).get("tok_s")
        old_speed = float(kept) if isinstance(kept, (int, float)) else None
    _put(home, phase="waiting", old_tok_s=old_speed)
    t0 = world.now()
    while True:
        why = world.quiet()
        if not why:
            break
        if world.now() - t0 > float(cfg["quiet_wait_s"]):
            return _put(home, phase="not_switched", why="it never went quiet: " + why)
        _put(home, phase="waiting", why=why)
        world.sleep(float(cfg["poll_s"]))
    if honest:                                   # the wait can be long: the road is read again before anything is said or written
        before = world.serving()
        why = road_refusal(t, home, bp, before)
        if why:
            return _put(home, phase="not_switched", why=why, serving=_serving_name(before))
    world.say(SAID["announce"])
    _put(home, phase="switching", why="")
    world.pause_fill("play", phase="switching", target=t["label"])
    return _guard_no_brain(world, t["label"], lambda: _run_switch_body(t, world, cfg, bp, am, home, unit, honest, before, old_speed))


def _run_switch_body(t, world, cfg, bp, am, home, unit, honest, before, old_speed) -> dict:
    try:
        old = write_pair(t, home, bp, am)
    except Exception as e:  # noqa: BLE001  neither half moved
        world.pause_fill("end", phase="not_switched", target=t["label"])
        return _put(home, phase="not_switched", why="nothing changed: %s" % str(e)[:160])
    since = time.time()
    ok, note = world.restart(unit)
    acfg = _agent_cfg(home)
    res = {"ok": False, "checks": {"starts": False}}
    not_new = ""
    if honest:                                   # (build 31) WHICH model answers, not whether anything answers
        verdict, got = wait_new(world, t, since, float(cfg["ready_timeout_s"]), float(cfg["poll_s"])) if ok else ("down", None)
        up = verdict == "new"
        if verdict != "down":
            res["checks"] = {"starts": True, "is_the_new_brain": up}
        if not up:
            not_new = NOT_NEW[verdict] % {"now": _serving_name(got) or "unknown", "target": t["label"]}
    else:
        up = ok and wait_ready(world, acfg, float(cfg["ready_timeout_s"]), float(cfg["poll_s"]))
    if up:
        _put(home, phase="testing")
        world.pause_fill("play", phase="testing", target=t["label"])
        res = brain_test(world, acfg, reasoning_first=t["agent_brain"] == "reasoning-first", old_speed=old_speed,
                         share=float(cfg["speed_share"]), floor=speed_floor_for(t), row_thinking=row_thinking_of(t, bp),
                         prefix_retry=t["agent_brain"] in ("reasoning-first", "side-prefix"))
        res["checks"] = dict({"starts": True}, **res["checks"])
        if honest:                               # "passed" is written only while the new brain is still the one serving
            got = world.serving()
            still = _is_serving(got, t["model"]) is True
            res["checks"] = dict({"starts": True, "is_the_new_brain": still}, **res["checks"])
            if not still:
                res["ok"] = False
                not_new = NOT_NEW["other"] % {"now": _serving_name(got) or "unknown", "target": t["label"]}
    if res["ok"]:
        keep_hold(t["model"], home, card_bytes=card_hold_bytes(_port_of_agent(home)), tok_s=res.get("tok_s"))
        world.pause_fill("end", phase="passed", target=t["label"])
        world.say(_said("passed", got if honest else None, honest))
        _trigger_knowledge_refresh("models", force=True)
        return _put(home, phase="passed", checks=res["checks"], tok_s=res.get("tok_s"), why="",
                    **({"serving": _serving_name(got)} if honest else {}))
    if not not_new and not (note if not ok else ""):     # (build 31, S83 mend) a failed test says which checks failed, as on the swap road
        not_new = failed_checks_sentence(t["label"], res["checks"])
    _put(home, phase="putting_back", checks=res["checks"], why=(note if not ok else "") or not_new)
    world.pause_fill("play", phase="putting_back", target=t["label"])
    put_back(old, home, bp, am)
    ok2, _ = world.restart(unit)
    back = ok2 and wait_ready(world, _agent_cfg(home), float(cfg["ready_timeout_s"]), float(cfg["poll_s"]))
    after = world.serving() if honest else None
    why = not_new
    if honest and back and before is not None and before.get("identity") and after is not None:
        same = _is_serving(after, before["identity"].get("path") or before["identity"]["name"])
        if same is False:                        # something answers, and it is not the brain that was serving before
            back = False
            why = (why + " " if why else "") + "After the put-back the brain answering is %s, not %s." % (
                _serving_name(after), before["identity"]["name"])
    world.pause_fill("end", phase="put_back" if back else "put_back_down", target=t["label"])
    world.say(_said("failed" if back else "failed_down", after, honest))
    return _put(home, phase="put_back" if back else "put_back_down", checks=res["checks"], tok_s=res.get("tok_s"),
                **({"why": why, "serving": _serving_name(after)} if honest else {}))


def start(body: dict, home=None, world: World | None = None, spawn=None) -> dict:
    """POST /v1/brain: refuse with the reason, or start the switch in a thread (spawn for tests)."""
    with _LOCK:
        http = None                                       # a world handed in (a test's) is also the wire the refusal reads over
        if world is not None:
            key = str(_agent_cfg(world.home).get("key") or "")
            http = lambda u: world.http(u, None, key)     # noqa: E731
        why, t = refusal(body, home, http=http)
        if why:
            return {"ok": False, "error": why}
        w = world or World(home)
        rm = roads_mod()
        if rm is not None and rm.acts():
            bwhy = w.busy_check()
            if bwhy:
                return {"ok": False, "error": bwhy}
        _put(w.home, phase="measuring", target=t["label"], model=t["model"], checks=None, why="", say=[])
        if spawn is not None:
            spawn(lambda: run_switch(t, w))
        else:
            th = threading.Thread(target=run_switch, args=(t, w), name="brain-switch", daemon=True)
            _RUN["thread"] = th
            th.start()
    return {"ok": True, "switch": state(w.home)}


def pull_start(body: dict, home=None) -> dict:
    """POST /v1/brain {"pull": choice id, "licence": true}: the pull of a brain that is not on this computer (its row, the disk
    and offline mode decide; the licence tick only where the row asks). It never switches or starts a brain."""
    cid = str((body or {}).get("pull") or "")
    ch = next((c for c in config()["choices"] if c["id"] == cid), None)
    if ch is None:
        return {"ok": False, "error": "No such brain."}
    bp = picker()
    model = _model_of(ch, bp)
    if model and Path(model, "config.json").is_file():
        return {"ok": False, "error": "%s is already on this computer." % ch["label"]}
    import crissa_brain_pull as bpull  # noqa: PLC0415
    return bpull.start(ch, home, licence=(body or {}).get("licence") is True)


def _trigger_knowledge_refresh(sources_str: str = "models", force: bool = True, env=None,
                               post=None, sync: bool = False) -> bool:
    """Fire-and-forget POST /v1/refresh to the loopback knowledge lane; never blocks or fails the caller."""
    import threading
    import urllib.parse
    import urllib.request
    e = os.environ if env is None else env
    if str(e.get("CRISSA_KNOWLEDGE_AUTO_REFRESH", "1")).strip().lower() in ("0", "off", "false", "no"):
        return False
    url = str(e.get("CRISSA_KNOWLEDGE_URL") or "").strip()
    if not url:
        try:
            import crissa_ports  # noqa: PLC0415
            url = str(crissa_ports.url("knowledge") or "").strip()
        except Exception:  # noqa: BLE001
            return False
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        return False
    target = url.rstrip("/") + "/v1/refresh"
    payload = {"source": str(sources_str), "force": bool(force)}

    def _send():
        try:
            if post is not None:
                post(target, payload)
                return
            req = urllib.request.Request(target, data=json.dumps(payload).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=2.5):  # noqa: S310 - loopback only
                pass
        except Exception:  # noqa: BLE001
            pass

    if sync:
        _send()
    else:
        threading.Thread(target=_send, name="knowledge-refresh-hook", daemon=True).start()
    return True


def _stored_pair_for_lane(lane: str, home: Path, rm) -> tuple[str | None, dict | None]:
    """Return (key, row) for a whole stored brain-roads.json pair for `lane`, else (None, None)."""
    if lane != "ops" or rm is None:
        return None, None
    try:
        store = rm.load(home)
    except Exception:  # noqa: BLE001
        return None, None
    brains = (store or {}).get("brains") if isinstance(store, dict) else None
    if not isinstance(brains, dict) or not brains:
        return None, None
    boot = str(store.get("boot") or "").strip()
    if boot:
        key, row = rm.row_of(store, [boot])
        if row is not None and row.get("whole"):
            return key, row
    whole_items = [(k, r) for k, r in brains.items() if isinstance(r, dict) and r.get("whole")]
    if len(whole_items) == 1:
        return whole_items[0]
    return None, None


def _crew_unit_and_endpoint() -> tuple[str, str]:
    import crissa_krew_door as kd  # noqa: PLC0415
    return str(kd.UNIT), str(kd.endpoint()).rstrip("/")


def _wait_endpoint(world: World, base_url: str, limit_s: float, poll_s: float, key: str = "") -> bool:
    """Poll <base_url>/models until HTTP 200 or timeout."""
    url = base_url.rstrip("/") + "/models"
    t0 = world.now()
    while world.now() - t0 <= limit_s:
        world.touch_switch()
        code, _ = world.http(url, None, key)
        if code == 200:
            return True
        world.sleep(poll_s)
    return False


def _easy_dropin_content(lane: str, flags: dict) -> str:
    """Render safe [Service] Environment= lines for user-owned 99-user-override.conf."""
    prefix = "OPS" if lane == "ops" else "CREW"
    lines = [
        "# Managed user override synced from brain-lane-overrides.json (%s lane)." % lane,
        "[Service]",
    ]
    eff = str(flags.get("reasoning_effort") or "").strip()
    if eff:
        lines.append("Environment=%s_REASONING_EFFORT=%s" % (prefix, eff))
    if flags.get("enable_thinking") is not None:
        lines.append("Environment=%s_ENABLE_THINKING=%s" % (prefix, "1" if flags["enable_thinking"] else "0"))
    if flags.get("thinking_budget") is not None:
        lines.append("Environment=%s_THINKING_BUDGET=%d" % (prefix, int(flags["thinking_budget"])))
    if flags.get("max_num_seqs") is not None:
        lines.append("Environment=%s_MAX_NUM_SEQS=%d" % (prefix, int(flags["max_num_seqs"])))
    if flags.get("context_length") is not None:
        lines.append("Environment=%s_CONTEXT_LENGTH=%d" % (prefix, int(flags["context_length"])))
    if flags.get("gpu_memory_utilization") is not None:
        val = ("%.4f" % float(flags["gpu_memory_utilization"])).rstrip("0").rstrip(".")
        lines.append("Environment=%s_GPU_MEMORY_UTILIZATION=%s" % (prefix, val))
    return "\n".join(lines) + "\n"


def _sync_easy_dropin(lane: str, home: Path, env, flags: dict) -> dict | None:
    """Atomically sync user-owned 99-user-override.conf when systemd drop-in dir exists or is configured.

    Returns snapshot of the drop-in prior to editing so rollback restores both files deterministically.
    """
    import crissa_brain_flags as bf  # noqa: PLC0415
    e = os.environ if env is None else env
    explicit_dir = bool(str(e.get("HOUSE_SYSTEMD_USER_DIR") or e.get("CRISSA_SYSTEMD_USER_DIR") or "").strip())
    tp, allowed_root = bf._resolve_dev_target(lane, "dropin", home, e)
    if not explicit_dir and not tp.parent.is_dir():
        return None
    bf._ensure_no_symlink_target(tp, allowed_root)
    snap = bf.snapshot(home, tp)
    content = _easy_dropin_content(lane, flags)
    data = bf._validate_dropin(content)
    bf._atomic_write_bytes(tp, data, mode=0o600)
    return snap


def _default_override_apply(
    lane: str,
    home: Path,
    env,
    world: World | None,
    *,
    roads=None,
    test_fn=None,
    probe_fn=None,
) -> dict:
    """Real default restart/probe path for Easy-mode or Dev-mode overrides (unit-testable with stand-ins).

    - Ops with a stored brain-roads.json pair: stop -> wait_card -> start -> wait ready/serving -> brain_test.
    - Ops on systemd (ops.service): restart unit -> wait_ready -> brain_test.
    - Crew on systemd (crissa_krew_door.UNIT): restart unit -> /models health probe.
    """
    cfg = config()
    poll = float(cfg["poll_s"])
    ready_s = float(cfg["ready_timeout_s"])
    stop_s = float(cfg["stop_wait_s"])
    cmd_timeout = float(cfg["road_cmd_timeout_s"])
    w = world or World(home)
    rm = roads if roads is not None else roads_mod()
    acfg = _agent_cfg(home)
    port = _port_of_agent(home)

    if lane == "ops":
        rkey, rrow = _stored_pair_for_lane("ops", home, rm)
        if rrow is not None and rrow.get("whole"):
            rc_stop, out_stop = w.run(list(rrow["stop"]), cmd_timeout)
            if rc_stop != 0:
                return {"ok": False, "road": "stored_pair", "key": rkey,
                        "error": "stop command failed (exit %d): %s" % (rc_stop, str(out_stop or "")[-160:])}
            clear, _pids = wait_card(w, port, stop_s, poll)
            if not clear:
                return {"ok": False, "road": "stored_pair", "key": rkey,
                        "error": "previous ops server did not leave the card and port in time"}
            rc_start, out_start = w.run(list(rrow["start"]), cmd_timeout)
            if rc_start != 0:
                return {"ok": False, "road": "stored_pair", "key": rkey,
                        "error": "start command failed (exit %d): %s" % (rc_start, str(out_start or "")[-160:])}
            ready = _wait_endpoint(w, _base(acfg), ready_s, poll, key=str(acfg.get("key") or "")) if probe_fn is None else bool(probe_fn(w, _base(acfg)))
            if not ready:
                return {"ok": False, "road": "stored_pair", "key": rkey,
                        "error": "ops brain did not answer after stored-pair restart"}
            res = test_fn(w, acfg) if test_fn is not None else brain_test(
                w, acfg,
                reasoning_first=str(acfg.get("brain") or "") == "reasoning-first",
                old_speed=None,
                share=float(cfg["speed_share"]),
            )
            ok = bool(res.get("ok"))
            return {"ok": ok, "road": "stored_pair", "key": rkey, "checks": res.get("checks"),
                    "error": "" if ok else str(res.get("error") or failed_checks_sentence(lane, res.get("checks") or {}))}

        bp = picker()
        unit = bp.lane_of("ops")["unit"] if bp is not None else "ops.service"
        ok_r, note = w.restart(unit)
        if not ok_r:
            return {"ok": False, "road": "systemd", "unit": unit,
                    "error": "restart of %s failed: %s" % (unit, note or "unknown error")}
        ready = _wait_endpoint(w, _base(acfg), ready_s, poll, key=str(acfg.get("key") or "")) if probe_fn is None else bool(probe_fn(w, _base(acfg)))
        if not ready:
            return {"ok": False, "road": "systemd", "unit": unit,
                    "error": "%s did not answer after restart" % unit}
        res = test_fn(w, acfg) if test_fn is not None else brain_test(
            w, acfg,
            reasoning_first=str(acfg.get("brain") or "") == "reasoning-first",
            old_speed=None,
            share=float(cfg["speed_share"]),
        )
        ok = bool(res.get("ok"))
        return {"ok": ok, "road": "systemd", "unit": unit, "checks": res.get("checks"),
                "error": "" if ok else str(res.get("error") or failed_checks_sentence(lane, res.get("checks") or {}))}

    # lane == "crew": systemd restart + Crew /models health probe (never silently skips!)
    unit, endpoint = _crew_unit_and_endpoint()
    ok_r, note = w.restart(unit)
    if not ok_r:
        return {"ok": False, "road": "systemd", "unit": unit,
                "error": "restart of %s failed: %s" % (unit, note or "unknown error")}
    ready = _wait_endpoint(w, endpoint, ready_s, poll) if probe_fn is None else bool(probe_fn(w, endpoint))
    if not ready:
        return {"ok": False, "road": "systemd", "unit": unit,
                "error": "%s did not answer its health probe after restart" % unit}
    return {"ok": True, "road": "systemd", "unit": unit, "probed": True}


def _default_override_rollback(
    lane: str,
    home: Path,
    env,
    world: World | None,
    *,
    roads=None,
    probe_fn=None,
) -> dict:
    """Deterministic supervisor rollback restart + recovery verification (never relies on an LLM).

    Called AFTER prior override bytes / drop-in / roads have been restored.
    Returns {restarted: bool, rollback_recovered: bool, ...} truthfully.
    """
    cfg = config()
    poll = float(cfg["poll_s"])
    ready_s = float(cfg["ready_timeout_s"])
    stop_s = float(cfg["stop_wait_s"])
    cmd_timeout = float(cfg["road_cmd_timeout_s"])
    w = world or World(home)
    rm = roads if roads is not None else roads_mod()
    acfg = _agent_cfg(home)
    port = _port_of_agent(home)

    if lane == "ops":
        rkey, rrow = _stored_pair_for_lane("ops", home, rm)
        if rrow is not None and rrow.get("whole"):
            rc_stop, _out_stop = w.run(list(rrow["stop"]), cmd_timeout)
            wait_card(w, port, stop_s, poll)
            rc_start, out_start = w.run(list(rrow["start"]), cmd_timeout)
            if rc_start != 0:
                return {
                    "restarted": False,
                    "rollback_recovered": False,
                    "road": "stored_pair",
                    "key": rkey,
                    "stop_exit": rc_stop,
                    "error": "rollback start failed (exit %d): %s" % (rc_start, str(out_start or "")[-160:]),
                }
            recovered = _wait_endpoint(w, _base(acfg), ready_s, poll, key=str(acfg.get("key") or "")) if probe_fn is None else bool(probe_fn(w, _base(acfg)))
            return {
                "restarted": True,
                "rollback_recovered": bool(recovered),
                "road": "stored_pair",
                "key": rkey,
                "stop_exit": rc_stop,
                "note": "previous brain answered" if recovered else "previous brain did not answer after rollback restart",
            }
        bp = picker()
        unit = bp.lane_of("ops")["unit"] if bp is not None else "ops.service"
        ok_r, note = w.restart(unit)
        if not ok_r:
            return {"restarted": False, "rollback_recovered": False, "road": "systemd", "unit": unit, "note": note}
        recovered = _wait_endpoint(w, _base(acfg), ready_s, poll, key=str(acfg.get("key") or "")) if probe_fn is None else bool(probe_fn(w, _base(acfg)))
        return {
            "restarted": True,
            "rollback_recovered": bool(recovered),
            "road": "systemd",
            "unit": unit,
            "note": note or ("previous brain answered" if recovered else "previous brain did not answer after rollback restart"),
        }

    unit, endpoint = _crew_unit_and_endpoint()
    ok_r, note = w.restart(unit)
    if not ok_r:
        return {"restarted": False, "rollback_recovered": False, "road": "systemd", "unit": unit, "note": note}
    recovered = _wait_endpoint(w, endpoint, ready_s, poll) if probe_fn is None else bool(probe_fn(w, endpoint))
    return {
        "restarted": True,
        "rollback_recovered": bool(recovered),
        "road": "systemd",
        "unit": unit,
        "note": note or ("crew answered" if recovered else "crew did not answer after rollback restart"),
    }


def _run_override_with_rollback(
    lane: str,
    *,
    home=None,
    env=None,
    write_fn,
    apply_fn=None,
    rollback_fn=None,
    world: World | None = None,
    refresh_post=None,
    sync_refresh: bool = False,
    roads=None,
    test_fn=None,
    probe_fn=None,
    sync_dropin: bool = False,
    _already_locked: bool = False,
) -> dict:
    """Snapshot -> validate & write -> apply/test -> deterministically restore & restart previous brain on ANY failure."""
    import contextlib  # noqa: PLC0415
    import crissa_brain_flags as bf  # noqa: PLC0415
    ln = bf.norm_lane(lane)
    h = _home(home)
    e = os.environ if env is None else env
    guard = contextlib.nullcontext() if _already_locked else _LOCK
    with guard:
        dropin_snap = None
        try:
            saved = write_fn(ln, h, e)
            if sync_dropin and isinstance(saved.get("new"), dict):
                dropin_snap = _sync_easy_dropin(ln, h, e, saved["new"])
        except ValueError as exc:
            return {"ok": False, "rolled_back": False, "rollback_recovered": False, "lane": ln, "error": str(exc)}
        snap = saved.get("snapshot")
        try:
            if apply_fn is not None:
                res = apply_fn(ln, h, saved)
            else:
                res = _default_override_apply(ln, h, e, world, roads=roads, test_fn=test_fn, probe_fn=probe_fn)
            if not isinstance(res, dict):
                res = {"ok": bool(res)}
            ok = bool(res.get("ok"))
            err = "" if ok else str(res.get("error") or res.get("why") or "apply or brain test failed")
        except Exception as exc:  # noqa: BLE001 - deterministic rollback on ANY exception
            ok = False
            res = {}
            err = "%s: %s" % (type(exc).__name__, str(exc)[:200])
        if ok:
            _trigger_knowledge_refresh("models", force=True, env=e, post=refresh_post, sync=sync_refresh)
            out = {
                "ok": True,
                "rolled_back": False,
                "lane": ln,
                "path": saved.get("path", ""),
                "backup": saved.get("backup", ""),
                "test": res,
            }
            for k in ("old", "new", "kind", "sha256"):
                if k in saved:
                    out[k] = saved[k]
            return out
        # Deterministic supervisor rollback: restore exact prior bytes (including synced drop-in), then restart/probe.
        restored = bf.restore(snap) if snap is not None else False
        if dropin_snap is not None:
            bf.restore(dropin_snap)
        rb_info: dict = {}
        try:
            if rollback_fn is not None:
                rb_raw = rollback_fn(ln, h, saved)
                if isinstance(rb_raw, dict):
                    rb_info = dict(rb_raw)
                    if "rollback_recovered" not in rb_info:
                        rb_info["rollback_recovered"] = bool(rb_info.get("restarted"))
                else:
                    rb_info = {"restarted": bool(rb_raw), "rollback_recovered": bool(rb_raw)}
            else:
                rb_info = _default_override_rollback(ln, h, e, world, roads=roads, probe_fn=probe_fn)
        except Exception as exc:  # noqa: BLE001
            rb_info = {"restarted": False, "rollback_recovered": False,
                       "error": "%s: %s" % (type(exc).__name__, str(exc)[:160])}
        recovered = bool(rb_info.get("rollback_recovered"))
        if not recovered and "did not answer" not in err.lower():
            err = "%s (rollback recovery did not verify the previous brain answered)" % err
        out = {
            "ok": False,
            "rolled_back": True,
            "rollback_recovered": recovered,
            "restored": bool(restored),
            "rollback": rb_info,
            "lane": ln,
            "path": saved.get("path", ""),
            "backup": saved.get("backup", ""),
            "error": err,
        }
        for k in ("old", "new", "kind"):
            if k in saved:
                out[k] = saved[k]
        return out


def apply_lane_flags(
    lane: str,
    patch: dict,
    *,
    home=None,
    env=None,
    apply_fn=None,
    rollback_fn=None,
    world: World | None = None,
    refresh_post=None,
    sync_refresh: bool = False,
    roads=None,
    test_fn=None,
    probe_fn=None,
    _already_locked: bool = False,
) -> dict:
    """Validate & save Easy-mode lane flags, sync user drop-in when configured, run swap/test, and auto-rollback on ANY failure."""
    import crissa_brain_flags as bf  # noqa: PLC0415
    return _run_override_with_rollback(
        lane,
        home=home,
        env=env,
        write_fn=lambda ln, h, _e: bf.save_lane_flags(ln, patch, h),
        apply_fn=apply_fn,
        rollback_fn=rollback_fn,
        world=world,
        refresh_post=refresh_post,
        sync_refresh=sync_refresh,
        roads=roads,
        test_fn=test_fn,
        probe_fn=probe_fn,
        sync_dropin=True,
        _already_locked=_already_locked,
    )


def apply_dev_override(
    lane: str,
    kind: str,
    content: str,
    *,
    home=None,
    env=None,
    apply_fn=None,
    rollback_fn=None,
    world: World | None = None,
    refresh_post=None,
    sync_refresh: bool = False,
    roads=None,
    test_fn=None,
    probe_fn=None,
) -> dict:
    """Validate & save a user-owned Dev-mode override, run swap/test hook, and auto-rollback on ANY failure."""
    import crissa_brain_flags as bf  # noqa: PLC0415
    return _run_override_with_rollback(
        lane,
        home=home,
        env=env,
        write_fn=lambda ln, h, e: bf.save_dev_override(ln, kind, content, h, e),
        apply_fn=apply_fn,
        rollback_fn=rollback_fn,
        world=world,
        refresh_post=refresh_post,
        sync_refresh=sync_refresh,
        roads=roads,
        test_fn=test_fn,
        probe_fn=probe_fn,
        sync_dropin=False,
    )


def panel_get(home=None) -> tuple[int, dict]:
    if not on():
        return 404, {"ok": False, "error": "the brain card is off (CRISSA_PANEL_BRAIN)"}
    try:
        return 200, view(home)
    except Exception as e:  # noqa: BLE001  a card never breaks the panel
        return 200, {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:160]), "free": free_room(home)}


def panel_post(body: dict, home=None) -> tuple[int, dict]:
    if not on():
        return 404, {"ok": False, "error": "the brain card is off (CRISSA_PANEL_BRAIN)"}
    if (body or {}).get("pull"):                       # the Pull key: {"pull": choice id, "licence": true}
        out = pull_start(body, home)
    else:
        out = start(body or {}, home)
    return (200 if out.get("ok") else 409), out


if __name__ == "__main__":                           # a read for a person at a terminal: python3 lib/crissa_panel_brain.py
    sys.path.insert(0, str(ROOT / "lib"))
    print(json.dumps(view(), indent=1))
