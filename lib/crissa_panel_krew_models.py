"""The Control Panel's second model box (the Crissa Kit tab, beside the brain card).

The brain card chooses the model the agent talks to. This box chooses the Krew
language model on port 8005. It lists every model in the user's own Hugging Face
hub (HF_HOME, HUGGINGFACE_HUB_CACHE, and the brain card's model folders). A text
model whose weight files fit on this computer's card is highlighted. A model that
is in the hub but cannot fit is dimmed. Nothing here is a fixed card size: the
free and used figures come from nvidia-smi on the machine that is asking.

A switch unloads whatever is on that port and loads the new weights. The line on
the row is the difference: "needs N GB" when the new weights are larger than the
hold that comes back, "returns N GB" when they are smaller. The room for the new
weights is the free card memory plus that hold.

The first Pull of a model that is not on disk yet runs scripts/crissa-krew-model-pull.py
(or the crissa-named twin). That script installs huggingface_hub the first time
this Python does not have it, then downloads into the user's hub. It does not
start the lane. Choosing a model writes the path for the next start of the lane
and does not restart anything.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

GB = 1e9
MIB = 1024 * 1024
PORT_DEFAULT = 8005
LM_ENDS = ("ForCausalLM", "ForConditionalGeneration")
REPO_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}/[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
SKIP_TOP = {".locks", "blobs", ".cache"}
_FALSE = ("", "0", "off", "false", "no")


def gb_word(n: float) -> str:
    return ("%.0f" % n) if abs(n) >= 10 else ("%.1f" % n)


def _home(home=None) -> Path:
    if home:
        return Path(home)
    for name in ("crissa_home", "crissa_home"):
        try:
            mod = __import__(name)
            return Path(mod.home())
        except Exception:  # noqa: BLE001
            pass
    return Path.home() / ".crissa"


def port(env=None) -> int:
    e = os.environ if env is None else env
    for key in ("CRISSA_KREW_PORT", "CRISSA_KREW_PORT", "CREW_PORT"):
        raw = str(e.get(key) or "").strip()
        if raw.isdigit():
            return int(raw)
    return PORT_DEFAULT


def hub_roots(env=None) -> list[Path]:
    """Where this user's hub lives. A set path wins; otherwise the usual cache. No machine path is built in."""
    e = os.environ if env is None else env
    roots: list[Path] = []
    cache = str(e.get("HUGGINGFACE_HUB_CACHE") or "").strip()
    if cache:
        roots.append(Path(cache).expanduser())
    hf = str(e.get("HF_HOME") or "").strip()
    if hf:
        roots.append(Path(hf).expanduser() / "hub")
    extra = str(e.get("CRISSA_PANEL_BRAIN_DIRS") or e.get("CRISSA_PANEL_BRAIN_DIRS") or "").strip()
    if extra:
        roots.extend(Path(x).expanduser() for x in extra.split(os.pathsep) if x.strip())
    if not roots:
        roots.append(Path.home() / ".cache" / "huggingface" / "hub")
    out, seen = [], set()
    for r in roots:
        try:
            key = str(r.resolve()) if r.exists() else str(r)
        except OSError:
            key = str(r)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _run_cmd(argv: list, timeout: float = 5.0) -> str | None:
    if not shutil.which(argv[0]):
        return None
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def card_memory(run=None) -> dict:
    """This computer's card, from nvidia-smi. read False = the card could not be asked."""
    run = _run_cmd if run is None else run
    out = run(["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free",
               "--format=csv,noheader,nounits"])
    if not out:
        return {"read": False, "total": None, "used": None, "free": None}
    try:
        total_s, used_s, free_s = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        total, used, free = (int(float(total_s) * MIB), int(float(used_s) * MIB), int(float(free_s) * MIB))
    except (ValueError, IndexError):
        return {"read": False, "total": None, "used": None, "free": None}
    return {"read": True, "total": total, "used": used, "free": free}


def _proc_root() -> Path:
    return Path(os.environ.get("HOUSE_BRAIN_PROC_ROOT") or "/proc")


def _cmdline(pid: int, root: Path | None = None) -> str:
    try:
        return ((root or _proc_root()) / str(pid) / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        return ""


def _ppid(pid: int, root: Path | None = None) -> int:
    try:
        raw = ((root or _proc_root()) / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
        return int(raw.rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def _serves_port(pid: int, port_n: int, root: Path | None = None) -> bool:
    tags = ("--port %d" % port_n, "--port=%d" % port_n)
    p = pid
    for _ in range(4):
        if any(t in _cmdline(p, root) + " " for t in tags):
            return True
        p = _ppid(p, root)
        if p <= 1:
            break
    return False


def hold_on_port(port_n: int, run=None, proc_root: Path | None = None) -> tuple[int | None, str]:
    """(bytes held by the server on this port, its command line). None = the card could not be asked.
    0 = the card answered and nothing on that port holds any of it."""
    run = _run_cmd if run is None else run
    out = run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"])
    if out is None:
        return None, ""
    total, lines = 0, []
    root = proc_root or _proc_root()
    for line in out.strip().splitlines():
        try:
            pid_s, mib_s = [x.strip() for x in line.split(",")[:2]]
            pid, mib = int(pid_s), float(mib_s)
        except ValueError:
            continue
        if _serves_port(pid, port_n, root):
            total += int(mib * MIB)
            lines.append(_cmdline(pid, root))
    return total, "\n".join(lines)


def _repo_id(folder_name: str) -> str:
    if folder_name.startswith("models--"):
        return folder_name[len("models--"):].replace("--", "/")
    return ""


def _snapshot(repo: Path) -> Path | None:
    ref = repo / "refs" / "main"
    try:
        if ref.is_file():
            rev = ref.read_text(encoding="utf-8").strip()
            got = repo / "snapshots" / rev
            if rev and got.is_dir():
                return got
    except OSError:
        pass
    snaps = repo / "snapshots"
    if snaps.is_dir():
        kids = [p for p in snaps.iterdir() if p.is_dir()]
        if not kids:
            return None
        kids.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        return kids[0]
    if (repo / "config.json").is_file():
        return repo
    return None


def _read_config(folder: Path) -> dict:
    try:
        d = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _kind(cfg: dict) -> str:
    archs = cfg.get("architectures") if isinstance(cfg.get("architectures"), list) else []
    if any(str(a).endswith(LM_ENDS) for a in archs):
        return "text"
    return "other"


def weight_bytes(folder: Path) -> int | None:
    """The weight files' own size. The index total is that size when the repo wrote one."""
    idx = folder / "model.safetensors.index.json"
    try:
        if idx.is_file():
            meta = json.loads(idx.read_text(encoding="utf-8")).get("metadata") or {}
            n = meta.get("total_size")
            if isinstance(n, (int, float)) and n > 0:
                return int(n)
    except (OSError, ValueError, AttributeError):
        pass
    n, found = 0, False
    try:
        for f in folder.glob("*.safetensors"):
            if f.is_file():
                n += f.stat().st_size
                found = True
    except OSError:
        return None
    return n if found else None


def _present(folder: Path) -> bool:
    try:
        return (folder / "config.json").is_file() and any(folder.glob("*.safetensors"))
    except OSError:
        return False


def models_in_hub(roots: list[Path] | None = None) -> list[dict]:
    """One row per model folder. Datasets, kernels and the hub's blob store are not models."""
    seen, out = set(), []
    for root in roots if roots is not None else hub_roots():
        if not root.is_dir():
            continue
        try:
            kids = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for kid in kids:
            if not kid.is_dir() or kid.name in SKIP_TOP or kid.name.startswith("datasets--") \
                    or kid.name.startswith("kernels--") or kid.name.startswith("spaces--"):
                continue
            snap = _snapshot(kid)
            repo = _repo_id(kid.name)
            # A hub folder with no config yet is still a model: the first Pull finishes it.
            if snap is None and not repo:
                continue
            folder = snap or kid
            try:
                key = str(folder.resolve())
            except OSError:
                key = str(folder)
            if key in seen:
                continue
            cfg = _read_config(folder) if snap is not None else {}
            if not cfg and not repo:
                continue
            seen.add(key)
            label = repo.split("/")[-1] if repo else folder.name
            if snap is not None and snap.parent.name == "snapshots":
                label = repo.split("/")[-1] if repo else kid.name
            out.append({"path": str(folder), "repo": repo, "label": label, "kind": _kind(cfg),
                        "present": _present(folder) if snap is not None else False,
                        "weight": weight_bytes(folder) if snap is not None else None,
                        "arch": ", ".join(str(a) for a in (cfg.get("architectures") or [])[:2])})
    return out


def swap_of(need: int | None, hold: int | None) -> dict:
    """The card memory a switch takes or gives back. need and hold are bytes; either missing = unknown."""
    if need is None or hold is None:
        return {"way": "unknown", "gb": None, "text": "card: unknown",
                "hover": "The change on the card from the model on this port. Unknown until the weight size and the "
                         "card can both be read."}
    diff = int(need) - int(hold)
    gb = diff / GB
    if abs(gb) < 0.05:
        return {"way": "same", "gb": 0.0, "text": "same card use",
                "hover": "The new weights are the same size as what this port holds now."}
    if diff > 0:
        return {"way": "required", "gb": round(gb, 1), "text": "needs %s GB" % gb_word(gb),
                "hover": "Switching unloads the model on this port first. The new weights still need this much more "
                         "card memory than that unload gives back."}
    return {"way": "returned", "gb": round(abs(gb), 1), "text": "returns %s GB" % gb_word(abs(gb)),
            "hover": "Switching unloads the model on this port first. The new weights are smaller, so this much card "
                     "memory comes back."}


def _fits(row: dict, free: int | None, hold: int | None, port_n: int) -> tuple[bool, str]:
    if row["kind"] != "text":
        return False, "not a text model for the krew lane"
    if not row["present"]:
        return False, "its weight files are not on this computer yet"
    if row["weight"] is None:
        return False, "its weight size is not in the files"
    if free is None or hold is None:
        return False, "this computer's card memory could not be read"
    if int(row["weight"]) <= int(free) + int(hold):
        return True, ""
    return False, "not enough card memory, even after the model on port %d is unloaded" % port_n


def _using(row: dict, cmdline: str) -> bool:
    path = row["path"]
    if path and path in cmdline:
        return True
    repo = row["repo"]
    return bool(repo) and repo in cmdline


def _choice_file(home=None) -> Path:
    return _home(home) / "krew-model.json"


def _pull_file(home=None) -> Path:
    return _home(home) / "krew-model-pull.json"


def read_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path: Path, d: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def choice(home=None) -> dict:
    return read_json(_choice_file(home))


def pull_state(home=None) -> dict:
    d = read_json(_pull_file(home))
    pid = d.get("pid")
    if d.get("phase") in ("install", "pulling") and isinstance(pid, int):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            d["phase"] = "failed"
            d["note"] = d.get("note") or "the pull stopped"
        except OSError:
            pass
    return d or {"phase": "idle"}


def view(home=None, *, roots=None, run=None, port_n: int | None = None, proc_root: Path | None = None) -> dict:
    port_n = port(None) if port_n is None else port_n
    mem = card_memory(run)
    hold, cmdline = hold_on_port(port_n, run, proc_root) if mem["read"] else (None, "")
    rows = []
    for row in models_in_hub(roots if roots is not None else hub_roots()):
        ok, why = _fits(row, mem["free"], hold, port_n)
        using = _using(row, cmdline)
        if using:
            swap = {"way": "same", "gb": 0.0, "text": "on this port",
                    "hover": "This is the model on the port now. A switch unloads it first."}
        else:
            swap = swap_of(row["weight"] if row["present"] else None, hold)
        rows.append({**row, "fit": ok and not using, "dim": not ok and not using, "in_use": using, "why": why,
                     "weight_gb": None if row["weight"] is None else round(row["weight"] / GB, 1),
                     "swap": swap,
                     "hover": _hover(row, swap, why, using, mem)})
    rows.sort(key=lambda r: (0 if r["in_use"] else 1 if r["fit"] else 2, r["label"].lower()))
    def gb(n):
        return None if n is None else round(n / GB, 1)
    return {"ok": True, "port": port_n,
            "gpu": {"read": mem["read"], "total_gb": gb(mem["total"]), "used_gb": gb(mem["used"]),
                    "free_gb": gb(mem["free"]),
                    "hover": "Read from this computer's card just now." if mem["read"]
                    else "This computer's card memory could not be read."},
            "hold_gb": gb(hold),
            "models": rows, "choice": choice(home), "pull": pull_state(home),
            "hover": "Models in this computer's Hugging Face hub. Bright ones fit on the card as the language model "
                     "on port %d. Dim ones are in the hub and do not fit. The line is the card memory a switch needs "
                     "or gives back." % port_n}


def _hover(row, swap, why, using, mem) -> str:
    bits = [row["label"]]
    if row["repo"]:
        bits.append(row["repo"])
    if row["weight"] is not None:
        bits.append("weights %s GB" % gb_word(row["weight"] / GB))
    if mem["free"] is not None:
        bits.append("card %s GB free" % gb_word(mem["free"] / GB))
    if using:
        bits.append("on this port now")
    elif swap.get("text"):
        bits.append(swap["text"])
    if why:
        bits.append(why)
    bits.append("The size is the weight files. A long context takes more.")
    return " · ".join(bits)


def _under_hub(path: Path, roots: list[Path]) -> bool:
    try:
        got = path.resolve()
    except OSError:
        return False
    for root in roots:
        try:
            root_r = root.resolve()
        except OSError:
            continue
        if got == root_r or root_r in got.parents:
            return True
    return False


def unit_dropin_dirs(env=None) -> list[Path]:
    e = os.environ if env is None else env
    override = str(e.get("CRISSA_KREW_UNIT_DIR") or e.get("CRISSA_KREW_UNIT_DIR") or "").strip()
    if override:
        p = Path(override).expanduser()
        return [p] if p.is_dir() else []
    base = Path(e.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "systemd" / "user"
    found = []
    for unit in ("crew.service", "engine-crew.service"):
        d = base / (unit + ".d")
        if d.is_dir():
            found.append(d)
    return found


def write_choice(path: str, home=None, *, roots=None, port_n: int | None = None, run=None) -> dict:
    """Remember the model for the lane's next start. Refuses a path outside the hub, or one that does not fit.
    Does not restart the lane."""
    folder = Path(path)
    roots = hub_roots() if roots is None else roots
    if not _under_hub(folder, roots):
        return {"ok": False, "error": "that folder is not in this computer's Hugging Face hub"}
    row = next((r for r in models_in_hub(roots) if r["path"] == str(folder) or Path(r["path"]) == folder), None)
    if row is None:
        return {"ok": False, "error": "that folder is not a model this box can see"}
    mem = card_memory(run)
    port_n = port() if port_n is None else port_n
    hold, _cmd = hold_on_port(port_n, run) if mem["read"] else (None, "")
    ok, why = _fits(row, mem["free"], hold, port_n)
    if not ok:
        return {"ok": False, "error": why, "swap": swap_of(row["weight"], hold)}
    rec = {"path": row["path"], "repo": row["repo"], "label": row["label"], "at": time.time(),
           "swap": swap_of(row["weight"], hold), "port": port_n}
    wrote = []
    for d in unit_dropin_dirs():
        dest = d / "zz-krew-model.conf"
        text = ("# Chosen from the Control Panel. The krew lane reads it the next time it starts.\n"
                "# Undo: delete this file. Nothing was restarted.\n"
                "[Service]\nEnvironment=CREW_UNSLOTH_MODEL=%s\n" % row["path"])
        dest.write_text(text, encoding="utf-8")
        wrote.append(str(dest))
    rec["dropins"] = wrote
    rec["note"] = ("Saved for the next start of the krew lane. Reload the user units once so this file is read. "
                   "Nothing was restarted." if wrote
                   else "Saved. No krew unit is installed on this computer yet, so the choice is only recorded.")
    write_json(_choice_file(home), rec)
    return {"ok": True, "choice": rec}


def script_path() -> Path | None:
    root = Path(__file__).resolve().parents[1] / "scripts"
    for name in ("crissa-krew-model-pull.py", "crissa-krew-model-pull.py"):
        p = root / name
        if p.is_file():
            return p
    return None


def hub_lib_present() -> bool:
    try:
        import huggingface_hub  # noqa: F401, PLC0415
        return True
    except Exception:  # noqa: BLE001
        return False


def start_pull(repo: str, home=None, *, spawn=None) -> dict:
    """Start the pull script. The first run installs huggingface_hub when it is missing. Does not download here."""
    repo = str(repo or "").strip()
    if not REPO_OK.match(repo):
        return {"ok": False, "error": "a model id looks like Org/Name"}
    cur = pull_state(home)
    if cur.get("phase") in ("install", "pulling"):
        return {"ok": False, "error": "a pull is already running"}
    script = script_path()
    if script is None:
        return {"ok": False, "error": "the pull script is not in this install"}
    status = _pull_file(home)
    write_json(status, {"phase": "pulling", "repo": repo, "at": time.time(), "note": "starting"})
    argv = [os.environ.get("CRISSA_KREW_PYTHON") or os.environ.get("CRISSA_KREW_PYTHON") or sys.executable,
            str(script), "--repo", repo, "--status", str(status)]
    spawn = subprocess.Popen if spawn is None else spawn
    try:
        proc = spawn(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, subprocess.SubprocessError) as e:
        write_json(status, {"phase": "failed", "repo": repo, "at": time.time(), "note": str(e)[:200]})
        return {"ok": False, "error": "the pull did not start: %s" % e}
    pid = getattr(proc, "pid", None)
    write_json(status, {"phase": "pulling", "repo": repo, "pid": pid, "at": time.time(), "note": "pulling"})
    return {"ok": True, "pull": pull_state(home)}


def panel_get(home=None) -> tuple[int, dict]:
    try:
        return 200, view(home)
    except Exception as e:  # noqa: BLE001
        return 200, {"ok": False, "error": "the model box could not be read: %s" % type(e).__name__}


def panel_post(body: dict, home=None) -> tuple[int, dict]:
    body = body or {}
    if body.get("pull"):
        return 200, start_pull(str(body.get("pull") or ""), home)
    if body.get("use"):
        return 200, write_choice(str(body.get("use") or ""), home)
    return 400, {"ok": False, "error": "say which model to use, or which one to pull"}
