"""Knowledge packs: what she can look up about this computer, its operating system and her renderers (2026-12-03,
build 25; plan share PLAN-20261203-super-agent-integration.md section 6 'New knowledge, as packs'). DARK:
CRISSA_KNOWLEDGE_PACKS=1 (unset = nothing is built, read or fetched; the index as before).

The lists ship (modules/knowledge/config/knowledge-packs.json); the text never does. Three kinds:
    generated  this-computer: one markdown sheet made here from the system's own files and tools (processor, memory,
               card, drives and how full, displays, sound devices, network interfaces, this install's units and ports,
               the model files under the state home, the dates of the last two crash dumps). No serial numbers, no
               hardware addresses (anything shaped like one is hidden), nothing that needs root; every probe is optional
               and a missing tool is one line saying so.
    local      os-manual: manual pages rendered by this computer's own `man`, and the plain-text package docs on disk.
    fetch      renderers: public pages fetched through the egress switch (fetch.page), never bundled: ComfyUI's
               documentation is GPL-3.0.
A pack is built into <state home>/knowledge/packs/<name>/ and named to the index by <state home>/knowledge.d/pack-<name>.json
(the add-on slot sources.friends / collect_krew already read), which also records when it was built, how many documents
it holds and what it names that does not exist (the freshness rows, refresh.freshness).

Built: at the knowledge lane's start (this-computer always: 'at boot') and whenever a pack is older than its every_s (the
lane's tick); by hand: scripts/crissa-knowledge.py packs [--name N] [--force]."""
from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import paths
from ._shared import shared, switch

ON_ENV = "CRISSA_KNOWLEDGE_PACKS"
LIST = paths.CONFIG / "knowledge-packs.json"
MODEL_EXT = (".safetensors", ".gguf", ".onnx", ".bin", ".pt", ".pth", ".ckpt")
MODEL_MIN = 1024 * 1024
MODELS_MAX = 40
DOC_FILE_MAX = 256 * 1024
DOCS_PER_FOLDER = 20
REAL_FS = ("ext2", "ext3", "ext4", "btrfs", "xfs", "vfat", "exfat", "ntfs", "ntfs3", "f2fs", "zfs", "apfs", "hfsplus")
HW_ADDR = re.compile(r"\b[0-9A-Fa-f]{2}(?:[:_-][0-9A-Fa-f]{2}){5}\b")
NAMED_BY_ADDR = re.compile(r"\b(enx|wlx)[0-9A-Fa-f]{12}\b")   # interface names that carry the hardware address


def on(env=None) -> bool:
    return switch(ON_ENV, env, default=False)


def lists() -> dict:
    try:
        d = json.loads(LIST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if not str(k).startswith("_") and isinstance(v, dict)}


def pack_dir(home: Path, name: str) -> Path:
    return Path(home) / "knowledge" / "packs" / name


def manifest_path(home: Path, name: str) -> Path:
    return Path(home) / "knowledge.d" / ("pack-%s.json" % name)


def manifest(home: Path, name: str) -> dict:
    try:
        d = json.loads(manifest_path(home, name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ---- probes --------------------------------------------------------------------------------------------------------------
def run_cmd(cmd: list, timeout: float = 8.0):
    """(rc, stdout) of a command, or None when the tool is not installed here. Never raises."""
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, LC_ALL="C.UTF-8", MANPAGER="cat", PAGER="cat", MANWIDTH="100"))
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _read(root: str, p: str) -> str:
    try:
        return (Path(root) / p.lstrip("/")).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _gb(n: float) -> str:
    return ("%.1f GB" % (n / 1e9)) if n >= 1e9 else ("%.0f MB" % (n / 1e6))


def _section_cpu_memory(root: str) -> list:
    out = ["## Processor and memory", ""]
    cpu = _read(root, "/proc/cpuinfo")
    if cpu:
        model = next((ln.split(":", 1)[1].strip() for ln in cpu.splitlines() if ln.lower().startswith("model name")), "")
        n = sum(1 for ln in cpu.splitlines() if ln.startswith("processor"))
        out.append("- Processor: %s, %d logical cores" % (model or "not named", n))
    else:
        out.append("- Processor: /proc/cpuinfo is not readable here")
    mem = {}
    for ln in _read(root, "/proc/meminfo").splitlines():
        k, _, v = ln.partition(":")
        if v.strip().endswith("kB"):
            mem[k] = int(v.split()[0]) * 1024
    if mem:
        out.append("- Memory: %s, %s available; swap %s" % (_gb(mem.get("MemTotal", 0)), _gb(mem.get("MemAvailable", 0)),
                                                           _gb(mem.get("SwapTotal", 0))))
    else:
        out.append("- Memory: /proc/meminfo is not readable here")
    osr = dict(re.findall(r'^([A-Z_]+)="?([^"\n]*)"?$', _read(root, "/etc/os-release"), re.M))
    kern = _read(root, "/proc/sys/kernel/osrelease").strip()
    out.append("- System: %s; kernel %s" % (osr.get("PRETTY_NAME") or "not named", kern or "not read"))
    return out


def _section_card(run) -> list:
    out = ["", "## Graphics card", ""]
    got = run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version,power.limit,temperature.gpu",
               "--format=csv,noheader"])
    if got is None:
        out.append("- nvidia-smi is not installed here: no NVIDIA card was read")
    elif got[0] != 0 or not got[1].strip():
        out.append("- nvidia-smi answered nothing (no NVIDIA card, or its driver is not loaded)")
    else:
        for ln in got[1].strip().splitlines():
            f = [x.strip() for x in ln.split(",")]
            f += [""] * (6 - len(f))
            out.append("- %s: memory %s, %s in use; driver %s; power limit %s; %s C" % tuple(f[:6]))
    got = run(["lspci"])
    if got is None:
        out.append("- lspci is not installed here: other display adapters were not listed")
    elif got[0] == 0:
        for ln in got[1].splitlines():
            if re.search(r"VGA|3D controller|Display controller", ln):
                out.append("- Adapter: %s" % ln.split(": ", 1)[-1].strip())
    return out


def _section_drives(root: str, run) -> list:
    out = ["", "## Drives", ""]
    seen = set()
    for ln in _read(root, "/proc/mounts").splitlines():
        f = ln.split()
        if len(f) < 3 or f[2] not in REAL_FS or f[0] in seen or f[1].startswith(("/snap", "/var/snap")):
            continue
        seen.add(f[0])
        mp = f[1].replace("\\040", " ")
        try:
            s = os.statvfs(str(Path(root) / mp.lstrip("/")) if root != "/" else mp)
            total, free = s.f_blocks * s.f_frsize, s.f_bavail * s.f_frsize
            used = (100.0 * (total - free) / total) if total else 0.0
            out.append("- %s (%s, %s): %s, %s free, %.0f%% full" % (mp, f[2], f[0], _gb(total), _gb(free), used))
        except OSError:
            out.append("- %s (%s): size not readable" % (mp, f[2]))
    if len(out) == 3:
        out.append("- no mounted drive was read")
    got = run(["lsblk", "-d", "-n", "-o", "NAME,SIZE,ROTA,TRAN,MODEL"])
    if got is None:
        out.append("- lsblk is not installed here: the disks themselves were not listed")
    elif got[0] == 0:
        for ln in got[1].splitlines():
            f = ln.split(None, 4)
            if len(f) >= 3 and not f[0].startswith(("loop", "zram", "ram")):
                kind = "spinning disk" if f[2] == "1" else "solid state"
                out.append("- Disk %s: %s, %s%s%s" % (f[0], f[1], kind, (", " + f[3]) if len(f) > 3 else "",
                                                     (", " + f[4].strip()) if len(f) > 4 else ""))
    return out


def _section_displays(root: str) -> list:
    out = ["", "## Displays", ""]
    drm = Path(root) / "sys/class/drm"
    try:
        conns = sorted(p for p in drm.iterdir() if re.match(r"card\d+-", p.name))
    except OSError:
        conns = []
    for p in conns:
        try:
            if (p / "status").read_text().strip() != "connected":
                continue
            modes = (p / "modes").read_text().split()
        except OSError:
            continue
        out.append("- %s: connected%s" % (p.name.split("-", 1)[1], (", %s" % modes[0]) if modes else ""))
    if len(out) == 3:
        out.append("- no connected display was read (%s)" % ("no display ports listed" if not conns else "none connected"))
    return out


def _devices(text: str) -> list:
    """[(name, description)] from `pactl list sinks|sources`."""
    out, name = [], ""
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("Name:"):
            name = s.split(":", 1)[1].strip()
        elif s.startswith("Description:"):
            out.append((name, s.split(":", 1)[1].strip()))
    return out


def _section_sound(run) -> list:
    out = ["", "## Sound devices", ""]
    if run(["pactl", "info"]) is None:
        return out + ["- pactl is not installed here: sound devices were not read"]
    for kind, label in (("sinks", "Output"), ("sources", "Input")):
        got = run(["pactl", "list", kind])
        dflt = run(["pactl", "get-default-" + kind[:-1]])
        dname = dflt[1].strip() if dflt and dflt[0] == 0 else ""
        devs = [(n, d) for n, d in _devices(got[1] if got and got[0] == 0 else "") if not d.startswith("Monitor of")]
        for n, d in devs:
            out.append("- %s: %s%s" % (label, d, " (the default)" if n and n == dname else ""))
        if not devs:
            out.append("- %s: none read" % label)
    return out


def _section_network(root: str, run) -> list:
    out = ["", "## Network", ""]
    net = Path(root) / "sys/class/net"
    try:
        names = sorted(p.name for p in net.iterdir() if p.name != "lo" and not p.name.startswith("veth"))
    except OSError:
        names = []
    for n in names:
        state = _read(root, "/sys/class/net/%s/operstate" % n).strip() or "unknown"
        speed = _read(root, "/sys/class/net/%s/speed" % n).strip()
        wifi = (net / n / "wireless").exists()
        virt = (net / n / "device").exists() is False
        out.append("- %s: %s%s%s%s" % (n, state, ", wireless" if wifi else "", (", %s Mb/s" % speed)
                                       if speed.isdigit() and int(speed) > 0 else "", ", virtual" if virt and not wifi else ""))
    if not names:
        out.append("- no interface was read")
    got = run(["ip", "-brief", "-4", "addr"])
    if got is None:
        out.append("- ip is not installed here: addresses were not read")
    elif got[0] == 0:
        for ln in got[1].splitlines():
            f = ln.split()
            if len(f) >= 3 and f[0] != "lo":
                out.append("- %s address: %s" % (f[0], " ".join(f[2:])))
    return out


def _section_kit(run) -> list:
    out = ["", "## This install's services and ports", ""]
    got = run(["systemctl", "--user", "list-units", "crissa-*", "--all", "--no-legend", "--plain"])
    if got is None:
        out.append("- systemctl is not installed here: the services were not read")
    else:
        rows = [ln.split(None, 4) for ln in got[1].splitlines() if ln.strip()]
        for f in rows:
            if len(f) >= 4:
                out.append("- %s: %s (%s)" % (f[0], f[2], f[3]))
        if not rows:
            out.append("- no service of this install is loaded")
    try:
        zp = shared("crissa_ports")
        out.append("- Ports (loopback only): " + ", ".join("%s %d" % (n, zp.port(n)) for n in sorted(zp.DEFAULTS)))
    except Exception:  # noqa: BLE001
        out.append("- the port table is not in this install")
    return out


def _section_models(home: Path) -> list:
    out = ["", "## Model files under the state home", ""]
    found = []
    skip = Path(home) / "knowledge" / "packs"
    for dp, dns, fns in os.walk(home, followlinks=False):
        if Path(dp) == skip:
            dns[:] = []
            continue
        for fn in fns:
            if fn.lower().endswith(MODEL_EXT):
                p = Path(dp) / fn
                try:
                    sz = p.stat().st_size
                except OSError:
                    continue
                if sz >= MODEL_MIN:
                    found.append((sz, p.relative_to(home).as_posix()))
    for sz, rel in sorted(found, reverse=True)[:MODELS_MAX]:
        out.append("- <state home>/%s: %s" % (rel, _gb(sz)))
    if not found:
        out.append("- none over 1 MB")
    elif len(found) > MODELS_MAX:
        out.append("- and %d smaller ones" % (len(found) - MODELS_MAX))
    return out


def _section_crashes(root: str) -> list:
    out = ["", "## Crash dumps", ""]
    d = Path(root) / "var/crash"
    try:
        ents = sorted((p.stat().st_mtime for p in d.iterdir()), reverse=True)
    except OSError:
        return out + ["- no crash dump folder is readable here"]
    for t in ents[:2]:
        out.append("- one dated %s" % time.strftime("%Y-%m-%d %H:%M", time.localtime(t)))
    if not ents:
        out.append("- none")
    return out


def this_computer(home: Path, *, run=None, root: str = "/", now: float | None = None) -> str:
    """The sheet, as markdown. run(cmd) -> (rc, stdout) | None (a missing tool); root prefixes /proc, /sys, /etc, /var."""
    run = run_cmd if run is None else run
    now = time.time() if now is None else now
    lines = ["# This computer", "",
             "Made %s on this computer by the knowledge pack this-computer, and made again every day. It holds no "
             "serial numbers and no hardware addresses." % time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), ""]
    for part in (lambda: _section_cpu_memory(root), lambda: _section_card(run), lambda: _section_drives(root, run),
                 lambda: _section_displays(root), lambda: _section_sound(run), lambda: _section_network(root, run),
                 lambda: _section_kit(run), lambda: _section_models(Path(home)), lambda: _section_crashes(root)):
        try:
            lines += part()
        except Exception as e:  # noqa: BLE001 - one probe's fault is one line, never the sheet
            lines += ["", "- a probe failed: %s" % type(e).__name__]
    return NAMED_BY_ADDR.sub(r"\1(address hidden)", HW_ADDR.sub("(address hidden)", "\n".join(lines))) + "\n"


# ---- building ------------------------------------------------------------------------------------------------------------
def _man(spec: list, run) -> tuple:
    docs, missing = [], []
    if run(["man", "-w", "man"]) is None:
        return docs, ["the man command is not installed here: %d manual pages not read" % len(spec)]
    for ent in spec:
        m = re.match(r"^([\w.:+-]+)\((\w+)\)$", str(ent))
        if not m:
            continue
        got = run(["man", m.group(2), m.group(1)], 20.0)
        text = re.sub(r".\x08", "", got[1]) if got and got[0] == 0 else ""
        if text.strip():
            docs.append(("man-%s.%s.txt" % (m.group(1), m.group(2)), text))
        else:
            missing.append("manual page %s" % ent)
    return docs, missing


def _pkg_docs(folders: list, root: str) -> tuple:
    docs, missing = [], []
    for f in folders:
        d = Path(root) / str(f).lstrip("/")
        if not d.is_dir():
            missing.append("package docs %s" % f)
            continue
        n = 0
        for p in sorted(d.iterdir()):
            base = p.name[:-3] if p.name.endswith(".gz") else p.name
            if n >= DOCS_PER_FOLDER or not p.is_file() or p.is_symlink():
                continue
            if not (base.upper().startswith("README") or base.lower().endswith((".md", ".txt"))):
                continue
            try:
                raw = p.read_bytes()[:DOC_FILE_MAX * 4]
                text = (gzip.decompress(raw) if p.name.endswith(".gz") else raw)[:DOC_FILE_MAX].decode("utf-8", "replace")
            except (OSError, EOFError, gzip.BadGzipFile):
                continue
            if text.strip():
                docs.append(("doc-%s-%s.txt" % (d.name, re.sub(r"[^\w.-]+", "-", base)), text))
                n += 1
    return docs, missing


def _fetched(urls: list, page) -> tuple:
    docs, missing = [], []
    for u in urls:
        url = str((u or {}).get("url") or "")
        try:
            got = page(url, "the renderers pack")
            text = str(got.get("text") or "")
        except Exception:  # noqa: BLE001 - fetch.Refused or any failure: listed as missing
            text = ""
        if len(text.strip()) < 200:
            missing.append("page %s" % url)
            continue
        head = "# %s\n\nFetched %s from %s (licence %s); kept on this computer only, never shipped.\n\n" % (
            u.get("title") or url, time.strftime("%Y-%m-%d"), url, u.get("licence") or "not stated")
        docs.append(("page-%s.md" % re.sub(r"[^\w.-]+", "-", url.split("://", 1)[-1])[:100], head + text))
    return docs, missing


def build(name: str, home: Path | None = None, *, run=None, root: str = "/", page=None, now: float | None = None) -> dict:
    """Build one pack and write its manifest. Returns the manifest."""
    home = Path(home) if home else paths.home()
    now = time.time() if now is None else now
    spec = lists().get(name) or {}
    kind = spec.get("kind")
    run = run_cmd if run is None else run
    if kind == "generated":
        docs, missing = [("this-computer.md", this_computer(home, run=run, root=root, now=now))], []
    elif kind == "local":
        docs, missing = _man(spec.get("man") or [], run)
        d2, m2 = _pkg_docs(spec.get("docs") or [], root)
        docs, missing = docs + d2, missing + m2
    elif kind == "fetch":
        if page is None:
            from . import fetch
            page = fetch.page
        docs, missing = _fetched(spec.get("urls") or [], page)
    else:
        return {}
    out = pack_dir(home, name)
    out.mkdir(parents=True, exist_ok=True)
    keep = set()
    for fn, text in docs:
        tmp = out / (fn + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, out / fn)
        keep.add(fn)
    for p in out.iterdir():                          # what this build no longer holds is not left for the index
        if p.is_file() and p.name not in keep:
            p.unlink()
    before = manifest(home, name)
    man = {"id": "pack-%s" % name, "title": spec.get("title") or name, "folders": {name: str(out)}, "pack": name,
           "every_s": float(spec.get("every_s") or 86400), "built_at": now, "docs": len(docs),
           "docs_before": before.get("docs"), "missing": missing}
    mp = manifest_path(home, name)
    mp.parent.mkdir(parents=True, exist_ok=True)
    tmp = mp.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, mp)
    return man


def due(home: Path, name: str, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    m = manifest(home, name)
    every = float((lists().get(name) or {}).get("every_s") or 86400)
    return not m.get("built_at") or (now - float(m["built_at"])) >= every


def build_due(home: Path | None = None, *, at_start: bool = False, log=print, now: float | None = None, **kw) -> list:
    """The packs that are due (this-computer always at the lane's start). Nothing when the switch is off."""
    if not on():
        return []
    home = Path(home) if home else paths.home()
    done = []
    for name in lists():
        if (at_start and name == "this-computer") or due(home, name, now):
            try:
                m = build(name, home, now=now, **kw)
                done.append(name)
                if log:
                    log("knowledge: pack %s: %d document(s)%s" % (name, m.get("docs", 0), (
                        ", %d missing" % len(m.get("missing") or [])) if m.get("missing") else ""))
            except Exception as e:  # noqa: BLE001 - one pack's fault never stops the lane
                if log:
                    log("knowledge: pack %s failed: %s: %s" % (name, type(e).__name__, str(e)[:160]))
    return done
