"""The GPU mouth tier's install (K5, crissa-1d 2026-11-25; the seam agreed with crissa-09's Init wiring, K4).

Init picks the mouth tier (lib/crissa_mouth_tiers); only when it picks a FlashHead tier does it call:

    install(home, tier_name, settings) -> {"ok", "why", "service", "lane", "config", "timed_chunk_s", "steps"}
        1. the service's environment, built from the lock (scripts/flashhead-env-setup.py; kept when already built)
        2. the weights, pinned and checked by sha256 (scripts/flashhead-weights.py; never the fast variant's files)
        3. the config <home>/flashhead/service.json from config/flashhead-kit.json (setting C), the tier's block on top,
           the paths filled (code: third_party/soulx-flashhead; weights; the library's own flashhead.json)
        4. the timed test (flashhead-service.py --time-chunk on the full route): the fact flashhead_full_chunk_s, kept in
           <home>/flashhead/facts.json, so Init can re-pick (FULL needs it at or under the table's timed_chunk_s_max)
       Never raises; a missing card, lock, weight or library setting = {"ok": False, "why": <plain words>}.
    make_warm(home) -> {"ok", "why", "made", "wanted", "seconds", "skipped"}
        (Init, 2026-11-30) after the tier is settled: flashhead-service.py --make-warm on the FINAL service.json draws and
        saves every warm start (one quiet lead per start still and route) so the service loads them at its first start
        and her first line starts warm. Never raises; a failure is a reason, and the service still makes them while idle.
    timed_chunk(home) -> float | None      the fact the install wrote
    lane(home, port) -> dict | None        the launcher's lane {"name", "argv", "env", "port"}; None = not installed
    launch_env(home) -> {"player", "speak", "bridge"}   setting C's switches per process; {} parts when not installed

Nothing here runs on the house or unless Init calls it (09's CRISSA_MOUTH_TIER_INIT=1). Paths: <home>/flashhead/{env,
weights, work, service.json, facts.json, install.log}.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "config" / "flashhead-kit.json"
TIERS = ("flashhead-full", "flashhead")
TIME_TIER = "flashhead-full"
READY_S = 300.0


def paths(home) -> dict:
    b = Path(home) / "flashhead"
    return {"base": b, "env": b / "env", "py": b / "env" / "bin" / "python", "weights": b / "weights", "work": b / "work",
            "config": b / "service.json", "facts": b / "facts.json", "log": b / "install.log"}


def _run(argv: list, log: Path, timeout: float, env: dict | None = None, runner=subprocess.run) -> "tuple[int, str]":
    try:
        r = runner(argv, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        out = "%s: %s" % (type(e).__name__, e)
        rc = 124
    else:
        out, rc = (r.stdout or "") + (r.stderr or ""), r.returncode
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a") as f:
            f.write("\n$ %s\n%s\n[exit %d]\n" % (" ".join(map(str, argv)), out[-20000:], rc))
    except OSError:
        pass
    return rc, out


def _last_line(out: str, prefix: str = "") -> str:
    lines = [ln for ln in out.strip().splitlines() if ln.strip() and (not prefix or ln.startswith(prefix))]
    return lines[-1].strip() if lines else ""


def service_config(home, tier_name: str, library, kit: dict | None = None) -> dict:
    """The service's config for this install: the kit's common block, the tier's block, the install's paths."""
    kit = kit if kit is not None else json.loads(KIT.read_text())
    p = paths(home)
    cfg = dict(kit["common"])
    cfg.update({k: v for k, v in kit["tiers"][tier_name].items() if k != "note"})
    w = p["weights"]
    cfg.update({"repo": str(ROOT / "third_party" / "soulx-flashhead"), "ckpt_dir": str(w / "SoulX-FlashHead-1_3B"),
                "wav2vec_dir": str(w / "wav2vec2-base-960h"), "tiny_decoder": str(w / "taehv" / "taew2_1.pth"),
                "library": str(library), "work_dir": str(p["work"]), "tier": tier_name})
    return cfg


def install(home, tier_name: str, settings: dict | None = None, *, runner=subprocess.run, weights_from: str = "",
            say=lambda s: None) -> dict:
    out = {"ok": False, "why": "", "lane": "flashhead", "steps": []}
    try:
        return _install(Path(home), tier_name, dict(settings or {}), out, runner, weights_from or
                        os.environ.get("CRISSA_FLASHHEAD_WEIGHTS_FROM", ""), say)
    except Exception as e:  # noqa: BLE001 - Init gets a reason, never a traceback
        out["why"] = "the drawn head could not be installed: %s" % e
        return out


def _install(home: Path, tier_name: str, settings: dict, out: dict, runner, weights_from: str, say) -> dict:
    if tier_name not in TIERS:
        out["why"] = "not a drawn-head tier: %s" % tier_name
        return out
    library = Path(settings.get("library") or "")
    if not (library / "flashhead.json").is_file():
        out["why"] = "her picture library has no drawn-head settings (flashhead.json), so her stored tiles paint"
        return out
    p = paths(home)
    p["base"].mkdir(parents=True, exist_ok=True)
    # 1. the environment, from the lock
    if not p["py"].is_file():
        say("Building the drawn head's environment (a few minutes)")
        if p["env"].exists():
            shutil.rmtree(p["env"], ignore_errors=True)            # a half-built one from an interrupted try
        rc, o = _run([sys.executable, str(ROOT / "scripts" / "flashhead-env-setup.py"), "--dir", str(p["env"])],
                     p["log"], 3600, runner=runner)
        if rc != 0:
            out["why"] = "the drawn head's environment could not be built: %s" % (_last_line(o) or "exit %d" % rc)
            return out
    out["steps"].append("env")
    # 2. the weights, pinned and checked
    say("Fetching and checking the drawn head's model files (about 7 GB)")
    argv = [sys.executable, str(ROOT / "scripts" / "flashhead-weights.py"), "--dest", str(p["weights"])]
    if weights_from:
        argv += ["--source", weights_from]
    rc, o = _run(argv, p["log"], 7200, runner=runner)
    if rc != 0:
        out["why"] = "the drawn head's model files are not in place: %s" % (_last_line(o) or "exit %d" % rc)
        return out
    tdir = p["weights"] / "taehv"
    tdir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "third_party" / "taehv" / "taehv.py", tdir / "taehv.py")    # the small decoder's code beside it
    out["steps"].append("weights")
    # 3. the config
    cfg = service_config(home, tier_name, library)
    p["work"].mkdir(parents=True, exist_ok=True)
    tmp = p["config"].with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=1) + "\n")
    os.replace(tmp, p["config"])
    out["steps"].append("config")
    rc, o = _run([str(p["py"]), str(ROOT / "scripts" / "flashhead-service.py"), "--config", str(p["config"]), "--check"],
                 p["log"], 120, env=service_env(home), runner=runner)
    if rc != 0:
        out["why"] = "the drawn head's settings were refused: %s" % (_last_line(o) or "exit %d" % rc)
        return out
    # 4. the timed test, on the full route
    say("Timing the drawn head on this card")
    tcfg = dict(service_config(home, TIME_TIER, library), port=0)
    tpath = p["base"] / "time-chunk.json"
    tpath.write_text(json.dumps(tcfg, indent=1) + "\n")
    rc, o = _run([str(p["py"]), str(ROOT / "scripts" / "flashhead-service.py"), "--config", str(tpath), "--time-chunk"],
                 p["log"], 1800, env=service_env(home), runner=runner)
    t = None
    try:
        t = float(json.loads(_last_line(o, "{")).get("flashhead_full_chunk_s"))
    except (ValueError, TypeError, AttributeError):
        t = None
    facts = {"flashhead_full_chunk_s": t, "tier": tier_name, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "timed_rc": rc}
    p["facts"].write_text(json.dumps(facts, indent=1) + "\n")
    out["steps"].append("timed")
    out.update(ok=True, why="", service="http://127.0.0.1:%d" % int(cfg["port"]), config=str(p["config"]), timed_chunk_s=t)
    if t is None:
        out["why"] = "installed; the timing on this card did not finish, so the full route is not chosen (%s)" % (
            _last_line(o) or "exit %d" % rc)
    return out


def configure(home, tier_name: str, settings: dict | None = None) -> dict:
    """(D, his live 1.0.18 11-26: Init picked FIT before the timing, install() wrote FIT's config, the timing then let
    FULL win the re-pick, and nothing rewrote the config: his Wall ran the light decoder with no fallback.) After a
    re-pick, Init calls this to rewrite <home>/flashhead/service.json for the tier it settled on (nothing fetched or built;
    the service takes it at its next start). Never raises."""
    try:
        if tier_name not in TIERS:
            return {"ok": False, "why": "not a drawn-head tier: %s" % tier_name}
        p = paths(home)
        if not p["py"].is_file():
            return {"ok": False, "why": "the drawn head is not installed here"}
        try:
            old = json.loads(p["config"].read_text())
        except (OSError, ValueError):
            old = {}
        library = (settings or {}).get("library") or old.get("library") or ""
        if not library or not (Path(library) / "flashhead.json").is_file():
            return {"ok": False, "why": "her picture library has no drawn-head settings (flashhead.json)"}
        cfg = service_config(home, tier_name, library)
        tmp = p["config"].with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=1) + "\n")
        os.replace(tmp, p["config"])
        try:
            facts = json.loads(p["facts"].read_text())
        except (OSError, ValueError):
            facts = {}
        facts["tier"] = tier_name
        p["facts"].write_text(json.dumps(facts, indent=1) + "\n")
        return {"ok": True, "why": "", "tier": tier_name, "config": str(p["config"]),
                "changed": old.get("tier") != tier_name}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": "the drawn head's settings could not be written: %s" % e}


WARM_TIMEOUT_S = 1800.0


def make_warm(home, *, runner=subprocess.run, say=lambda s: None) -> dict:
    """(Init, 2026-11-30; his words "Could this be run at Init for a new user? ... Would be complete at first exchange")
    The warm starts made at Setup, from the service.json the service will read (not the timing's time-chunk.json: that is
    always the FULL tier's config, and the stored leads' manifest fingerprints decoder_start, so a FIT install would throw
    them all away). A separate process: the timing ran before the tier was settled. Never raises."""
    out = {"ok": False, "why": "", "made": 0, "wanted": 0, "seconds": None, "skipped": False}
    try:
        p = paths(home)
        if not installed(home):
            out.update(why="the drawn head is not installed here", skipped=True)
            return out
        try:
            cfg = json.loads(p["config"].read_text())
        except (OSError, ValueError) as e:
            out["why"] = "her drawn head's settings could not be read (%s)" % type(e).__name__
            return out
        if not cfg.get("warm_start") or not int(cfg.get("quiet_lead_chunks") or 0):
            out.update(why="the warm start is off in her drawn head's settings", skipped=True)
            return out
        say("Getting her face ready for her first words (about a minute)")
        rc, o = _run([str(p["py"]), str(ROOT / "scripts" / "flashhead-service.py"), "--config", str(p["config"]),
                      "--make-warm"], p["log"], WARM_TIMEOUT_S, env=service_env(home), runner=runner)
        res = None
        for ln in reversed([x.strip() for x in str(o or "").splitlines()]):
            if ln.startswith("{"):
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(d, dict) and "warm_starts_made" in d:
                    res = d
                    break
        if res is None:
            out["why"] = "the warm-up did not finish (%s)" % (_last_line(o) or "exit %d" % rc)[:200]
            return out
        out.update(made=int(res.get("warm_starts_made") or 0), wanted=int(res.get("wanted") or 0),
                   have=int(res.get("have") or 0), seconds=res.get("seconds"))
        if rc == 0:
            out["ok"] = True
        else:
            out["why"] = str(res.get("why") or "%d of %d made" % (out["have"], out["wanted"]))
        return out
    except Exception as e:  # noqa: BLE001 - Setup gets a reason, never a traceback
        out["why"] = "the warm-up could not run: %s" % e
        return out


def timed_chunk(home) -> "float | None":
    try:
        v = json.loads(paths(home)["facts"].read_text()).get("flashhead_full_chunk_s")
        return float(v) if v is not None else None
    except (OSError, ValueError, TypeError):
        return None


def installed(home) -> bool:
    p = paths(home)
    return p["py"].is_file() and p["config"].is_file()


def service_env(home) -> dict:
    kit = json.loads(KIT.read_text())
    env = dict(os.environ)
    env.update(kit.get("service_env") or {})
    env["TORCHINDUCTOR_CACHE_DIR"] = str(paths(home)["work"] / "inductor-cache")
    env["TRITON_CACHE_DIR"] = str(paths(home)["work"] / "triton-cache")
    return env


def lane(home, port: "int | None" = None) -> "dict | None":
    if not installed(home):
        return None
    p = paths(home)
    argv = [str(p["py"]), str(ROOT / "scripts" / "flashhead-service.py"), "--config", str(p["config"])]
    if port:
        argv += ["--port", str(int(port))]
    kit = json.loads(KIT.read_text())
    env = dict(kit.get("service_env") or {})
    env.update(TORCHINDUCTOR_CACHE_DIR=str(p["work"] / "inductor-cache"), TRITON_CACHE_DIR=str(p["work"] / "triton-cache"))
    return {"name": "flashhead", "argv": argv, "env": env, "port": port, "ready_s": READY_S}


def _table_port() -> "int | None":
    """The kit's port table's 'flashhead' (09 / f9: lib/crissa_ports, 8392 + the offset); None where the table has no row."""
    try:
        import crissa_ports  # noqa: PLC0415
        if "flashhead" not in getattr(crissa_ports, "DEFAULTS", {}):
            return None
        return int(crissa_ports.port("flashhead"))
    except Exception:  # noqa: BLE001
        return None


def launch_env(home, port: "int | None" = None) -> dict:
    if not installed(home):
        return {}
    kit = json.loads(KIT.read_text())
    try:
        cfg = json.loads(paths(home)["config"].read_text())
    except (OSError, ValueError):
        return {}
    url = "http://127.0.0.1:%d" % int(port or _table_port() or cfg.get("port"))
    e = kit.get("env") or {}
    return {"player": dict(e.get("player") or {}, HOUSE_FLASHHEAD_URL=url),
            "speak": dict(e.get("speak") or {}), "bridge": dict(e.get("bridge") or {})}


def main(argv=None) -> int:
    """By hand or from an install script: python3 lib/crissa_flashhead_install.py --install --home H --library L
    [--tier flashhead-full|flashhead] [--weights-from DIR]; prints the result as JSON; exit 0 = installed."""
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(description="install the drawn head (the GPU mouth tier)")
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--home", default=os.environ.get("CRISSA_HOME") or os.path.expanduser("~/.crissa"))
    ap.add_argument("--library", required=True)
    ap.add_argument("--tier", default=TIME_TIER, choices=TIERS)
    ap.add_argument("--weights-from", default="")
    a = ap.parse_args(argv)
    if not a.install:
        ap.print_help()
        return 2
    res = install(a.home, a.tier, {"library": a.library}, weights_from=a.weights_from, say=lambda s: print(s, flush=True))
    print(json.dumps(res))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
