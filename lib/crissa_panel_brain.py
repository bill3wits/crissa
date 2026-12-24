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


def config(path=None) -> dict:
    p = Path(path or os.environ.get("CRISSA_PANEL_BRAIN_CONFIG") or CONFIG)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("choices", [])
    d.setdefault("server_flag", "OPS_INKLING_CUSTOM_LOGIT")
    d.setdefault("speed_share", 0.5)
    d.setdefault("quiet_wait_s", 1800)
    d.setdefault("ready_timeout_s", 900)
    d.setdefault("poll_s", 2.0)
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


def _preset(bp, key: str) -> dict | None:
    if bp is None:
        return None
    return next((p for p in bp.presets("ops") if p["key"] == key), None)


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
    if am is None or name not in (getattr(am, "BRAIN_CHOICES", None) or {}):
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


def _hover(label: str, facts: dict, on_disk: int | None, extra: str = "") -> str:
    bits = [facts.get("name") or label]
    if on_disk is not None:
        bits.append("%s GB on disk" % gb_word(on_disk / GB))
    if facts.get("context"):
        bits.append("context %s" % format(facts["context"], ","))
    if facts.get("license"):
        bits.append(facts["license"])
    if extra:
        bits.append(extra)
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


def _live_served_choice(home, cfg: dict, bp, fetch=None) -> tuple[str | None, str]:
    """Read-only 0.5 s GET to the local model server's /get_model_info when ops.service has no MainPID.
    Returns (choice_id, model_path_or_label) if a configured choice matches what is serving, else (None, '')."""
    if fetch is None and not live_probe_on():
        return None, ""
    def _get(url):
        with urllib.request.urlopen(urllib.request.Request(url), timeout=0.6) as r:  # noqa: S310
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
    sig = " ".join([
        str(info.get("model_type") or ""),
        str(info.get("reasoning_parser") or ""),
        str(info.get("model_path") or ""),
        " ".join(str(a) for a in (info.get("architectures") or [])),
    ]).lower()
    if not sig.strip():
        return None, ""
    for ch in cfg.get("choices") or []:
        cid = str(ch.get("id") or "").lower()
        pre = str(ch.get("preset") or "").lower()
        if (cid == "qwen4" or "qwen4" in pre) and "qwen4" in sig:
            return ch["id"], _model_of(ch, bp) or str(info.get("served_model_name") or "ops")
        if ("inkling" in pre or cid == "thinking-machines") and "inkling" in sig:
            return ch["id"], _model_of(ch, bp) or str(info.get("served_model_name") or "ops")
        if ("27b" in pre or cid == "qwen") and ("qwen3" in sig or "qwen2" in sig or "27b" in sig) and "qwen4" not in sig:
            return ch["id"], _model_of(ch, bp) or str(info.get("served_model_name") or "ops")
    return None, str(info.get("served_model_name") or "")


NOPICKER_LINE = "This kit uses the model server you run. Switching here comes later."


def served_info(home=None, fetch=None) -> dict:
    """What the model server the agent file names says it serves (GET only, 1.5 s): {"ok", "line", "hover"}. The family is read from
    /get_model_info (served name, architecture), else the served id from /models; 'not answering' when neither answers. Never raises."""
    def _get(url):
        with urllib.request.urlopen(urllib.request.Request(url), timeout=1.5) as r:   # noqa: S310  the agent file's own address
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


def view(home=None) -> dict:
    cfg, bp, am = config(), picker(), agent_mod()
    cur = bp.current("ops") if bp else {"key": None, "model": "", "running": False}
    live_cid = None
    if not cur.get("running"):
        live_cid, live_model = _live_served_choice(home, cfg, bp)
        if live_cid or live_model:
            cur = {"key": next((c.get("preset") for c in cfg["choices"] if c["id"] == live_cid), None),
                   "model": live_model, "running": True}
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
        choices.append({"id": ch["id"], "label": ch["label"], "state": st, "refused": why, "present": present,
                        "fit": None if use else _fit(model, cur.get("model", ""), cur_hold, kept),
                        "disk_gb": None if size is None else round(size / GB, 1),
                        "hover": _hover(ch["label"], facts, size, {"in_use": "in use", "off": why,
                                                                    "absent": "not on this computer"}.get(st, "")),
                        "pull": None if present else _pull(ch, home)})
    custom = []
    if bp is not None:
        known = {str(Path(_model_of(c, bp))) for c in cfg["choices"] if _model_of(c, bp)}
        for b in brains_on_disk(home):
            if str(Path(b["path"])) in known:
                continue
            use = bool(cur.get("running")) and cur.get("key") is None and str(Path(cur.get("model") or "")) == str(Path(b["path"]))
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
    return out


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
    d.update(kw, at=time.time())
    p = _state_file(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return d


RUNNING = ("measuring", "waiting", "switching", "testing", "putting_back")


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

    def __init__(self, home=None, *, quiet=None, say=None, sleep=time.sleep, now=time.monotonic, http=None):
        self.home = _home(home)
        self.quiet = quiet or self._kit_quiet
        self.say_hook = say
        self.sleep, self.now = sleep, now
        self.http = http or _http_json

    def _kit_quiet(self) -> str:
        try:
            import crissa_skin_days  # noqa: PLC0415  the kit's own 'is it quiet now' (Setup, a line, a turn, a conversation)
            return crissa_skin_days.busy_reason(self.home)
        except Exception as e:  # noqa: BLE001
            return "cannot tell: %s" % type(e).__name__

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


def _http_json(url: str, body: dict | None = None, key: str = "", timeout: float = 120.0) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    h = {"Content-Type": "application/json"}
    if key:
        h["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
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


def brain_test(world: World, cfg: dict, *, reasoning_first: bool, old_speed: float | None, share: float) -> dict:
    """Pass = every check passes. Each check's result is kept, so a fail says which."""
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
    for name, msgs, prefix, cap in (("side_turn", SIDE_TURN, "{", 80), ("side_lookup", SIDE_LOOKUP, "", 40)):
        body = {"model": model, "messages": msgs, "max_tokens": cap, "stream": False}
        code, r = world.http(url, body, key)
        txt = _text(r) if code == 200 else ""
        if not txt.strip() and reasoning_first:              # the choice's side_ask_prefix "auto": once more, prefixed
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
    checks["speed"] = sp is not None and (old_speed is None or sp >= share * old_speed)
    return {"ok": all(checks.values()), "checks": checks, "tok_s": None if sp is None else round(sp, 1),
            "old_tok_s": None if old_speed is None else round(old_speed, 1), "share": share}


def wait_ready(world: World, cfg: dict, limit_s: float, poll_s: float) -> bool:
    t0 = world.now()
    while world.now() - t0 <= limit_s:
        code, _ = world.http(_base(cfg) + "/models", None, str(cfg.get("key") or ""))
        if code == 200:
            return True
        world.sleep(poll_s)
    return False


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


def refusal(body: dict, home=None) -> tuple[str, dict | None]:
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
    if cur.get("running") and str(Path(cur.get("model") or "")) == str(Path(t["model"])):
        return "already in use", None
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


def run_switch(t: dict, world: World) -> dict:
    """The whole switch, in the calling thread. Returns the final state."""
    cfg, bp, am, home = config(), picker(), agent_mod(), world.home
    unit = bp.lane_of("ops")["unit"]
    _put(home, phase="measuring", target=t["label"], model=t["model"], checks=None, why="")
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
    world.say(SAID["announce"])
    _put(home, phase="switching", why="")
    try:
        old = write_pair(t, home, bp, am)
    except Exception as e:  # noqa: BLE001  neither half moved
        return _put(home, phase="not_switched", why="nothing changed: %s" % str(e)[:160])
    ok, note = world.restart(unit)
    acfg = _agent_cfg(home)
    up = ok and wait_ready(world, acfg, float(cfg["ready_timeout_s"]), float(cfg["poll_s"]))
    res = {"ok": False, "checks": {"starts": False}}
    if up:
        _put(home, phase="testing")
        res = brain_test(world, acfg, reasoning_first=t["agent_brain"] == "reasoning-first", old_speed=old_speed,
                         share=float(cfg["speed_share"]))
        res["checks"] = dict({"starts": True}, **res["checks"])
    if res["ok"]:
        keep_hold(t["model"], home, card_bytes=card_hold_bytes(_port_of_agent(home)), tok_s=res.get("tok_s"))
        world.say(SAID["passed"])
        return _put(home, phase="passed", checks=res["checks"], tok_s=res.get("tok_s"), why="")
    _put(home, phase="putting_back", checks=res["checks"], why=note if not ok else "")
    put_back(old, home, bp, am)
    ok2, _ = world.restart(unit)
    back = ok2 and wait_ready(world, _agent_cfg(home), float(cfg["ready_timeout_s"]), float(cfg["poll_s"]))
    world.say(SAID["failed"] if back else SAID["failed_down"])
    return _put(home, phase="put_back" if back else "put_back_down", checks=res["checks"], tok_s=res.get("tok_s"))


def start(body: dict, home=None, world: World | None = None, spawn=None) -> dict:
    """POST /v1/brain: refuse with the reason, or start the switch in a thread (spawn for tests)."""
    with _LOCK:
        why, t = refusal(body, home)
        if why:
            return {"ok": False, "error": why}
        w = world or World(home)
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
