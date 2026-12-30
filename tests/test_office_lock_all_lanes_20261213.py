"""Build 29 part Q, the Office lock in EVERY lane (foreman 12-13, from share RESULT-20261213-b29-office-lock-all-lanes-layer-staged.md).
lib/crissa_egress.killed() asks lib/crissa_privacy_mode in its own folder. A pack whose egress copy has no privacy module beside
it got NO LOCK, SILENTLY (the import error was swallowed: fail OPEN). So (1) every pack that vendors the egress module vendors
the privacy module too, and (2) every process that loads an egress copy gets CRISSA_PRIVACY_MODE from the launcher's own plan.
Build 31 (12-24): (3) a copy with no module beside it reads the state file itself and holds the lock when Office is on record
(tests/test_office_lock_fail_closed_20261224.py); CRISSA_OFFICE_FAIL_CLOSED=0 gives the old answer.
Model-free, no ports, no launch."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
EGRESS, PRIV = "lib/crissa_egress.py", "lib/crissa_privacy_mode.py"


def test_every_pack_that_vendors_the_egress_module_vendors_the_privacy_module_beside_it():
    packs = json.loads((ROOT / "config" / "crissa-packages.json").read_text())["packages"]
    seen = 0
    for name, p in packs.items():
        v = p.get("vendor") or {}
        if EGRESS in v:
            seen += 1
            assert PRIV in v, "%s ships an egress copy with no privacy module: the Office lock is silently off there" % name
            assert Path(v[PRIV]).parent == Path(v[EGRESS]).parent, name      # beside it: that is where the copy looks
            assert Path(v[PRIV]).name == "crissa_privacy_mode.py", name
    assert seen >= 5, seen                                                  # voice, oracle, id, ear, knowledge


def _lane(tmp: Path, with_privacy: bool) -> Path:
    d = tmp / ("with" if with_privacy else "without")
    d.mkdir()
    for f in ("crissa_egress.py", "crissa_net.py", "crissa_home.py") + (("crissa_privacy_mode.py",) if with_privacy else ()):
        shutil.copy(ROOT / "lib" / f, d / f)
    return d


def _killed(d: Path, home: Path, **env) -> str:
    code = "import sys; sys.path.insert(0, %r); import crissa_egress as e; print(e.killed(home=__import__('pathlib').Path(%r)))" % (str(d), str(home))
    e = {k: v for k, v in os.environ.items() if not k.startswith(("CRISSA_", "CRISSA_"))}
    e.update(env)
    return subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, env=e, timeout=60, cwd=str(d.parent)).stdout.strip()


def test_a_lane_copy_locks_in_office_with_the_module_and_since_build_31_without_it(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "office", "docs": ["/x/deal.pdf"]}))
    on = {"CRISSA_PRIVACY_MODE": "1", "CRISSA_SEARCH_KILL": "0"}
    w, wo = _lane(tmp_path, True), _lane(tmp_path, False)
    assert _killed(w, home, **on) == "True"
    assert _killed(w, home) == "False"                                       # switch off: today
    assert _killed(w, home, CRISSA_PRIVACY_MODE="1") == "True"
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "home", "docs": ["/x/deal.pdf"]}))
    assert _killed(w, home, **on) == "False"                                 # Home changes nothing
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "office", "docs": ["/x/deal.pdf"]}))
    assert _killed(wo, home, **on) == "True"                                 # build 31: no module = the state file is read; Office on record = locked
    assert _killed(wo, home, CRISSA_OFFICE_FAIL_CLOSED="0", **on) == "False"  # the 12-13 finding, kept behind the kill switch: no module = no lock
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "home", "docs": ["/x/deal.pdf"]}))
    assert _killed(wo, home, **on) == "False"                                # Home on record: a person in Home keeps the network


def test_every_process_that_loads_an_egress_copy_gets_the_switch_from_the_launchers_plan(tmp_path, monkeypatch):
    import crissa_mouth_tiers
    import crissa_service
    import crissa_tuning as T
    import test_wall_defaults_20261128 as W
    z, a = W._launcher(monkeypatch)
    le = {"PATH": os.environ.get("PATH", ""), "CRISSA_TUNING_PATH": str(tmp_path / "tuning.local.json")}
    T.apply(le)
    monkeypatch.setattr(z, "ear_module", lambda a, env_in=None: ROOT / "modules" / "ear")
    monkeypatch.setattr(crissa_mouth_tiers, "drawn_launch", lambda *x, **k: W._drawn_lane())
    monkeypatch.setattr(z, "knowledge_module_on", lambda *x, **k: True)       # the knowledge lane, as if installed
    kids = {k["name"]: k for k in z.plan(a, env_in=le)["children"]}
    assert {"stt", "knowledge", "oracle", "asr", "pocket", "faceshell", "bridge", "player", "panel"} <= set(kids), sorted(kids)
    for n, k in kids.items():
        held = crissa_service.child_launch(k["argv"], k["env"], base=le, session={})["env"]
        assert held.get("CRISSA_PRIVACY_MODE") == "1", n
        inline, secret = crissa_service.unit_env_split(held)                  # and the unit file says it as an Environment= line
        assert inline.get("CRISSA_PRIVACY_MODE") == "1" and "CRISSA_PRIVACY_MODE" not in secret, n
    killed = dict(le, CRISSA_PRIVACY_MODE="0")                                # the kill value, set by the person, reaches them too
    for n, k in {x["name"]: x for x in z.plan(a, env_in=killed)["children"]}.items():
        assert crissa_service.child_launch(k["argv"], k["env"], base=killed, session={})["env"].get("CRISSA_PRIVACY_MODE") == "0", n
