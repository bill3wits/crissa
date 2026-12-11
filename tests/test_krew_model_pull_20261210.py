"""b28 A3 item 3: the Krew model pull works in an env made by `uv venv` (no pip), refuses at the disk gate, and names
the model's licence before it fetches. Every outside call is an injected stand-in: no network, no install."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

_spec = importlib.util.spec_from_file_location("krew_pull", ROOT / "scripts" / "crissa-krew-model-pull.py")
pull = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pull)

PY = "/env/bin/python"


class Runner:
    """Stands in for subprocess.run: `fail` names the command words that exit 1."""

    def __init__(self, fail=()):
        self.fail, self.calls = fail, []

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        bad = any(w in " ".join(argv) for w in self.fail)
        return SimpleNamespace(returncode=1 if bad else 0, stdout="", stderr="No module named pip" if bad else "")


def test_venv_without_pip_uses_uv_when_uv_is_there():
    run = Runner()
    ok, why = pull.ensure_hub_lib(run=run, which=lambda n: "/bin/uv" if n == "uv" else None, exe=PY, in_venv=True)
    assert ok and why == ""
    assert run.calls == [["/bin/uv", "pip", "install", "--python", PY, "huggingface_hub"]]


def test_venv_without_pip_and_without_uv_takes_ensurepip_then_pip():
    run = Runner(fail=("-m pip install",))
    seq = []

    def run2(argv, **kw):
        r = run(argv, **kw)
        seq.append(" ".join(argv))
        if "ensurepip" in " ".join(argv):
            run.fail = ()                       # after ensurepip, pip exists
        return r

    ok, _why = pull.ensure_hub_lib(run=run2, which=lambda n: None, exe=PY, in_venv=True)
    assert ok
    assert any("ensurepip" in s for s in seq) and "-m pip install" in seq[-1] and "--user" not in seq[-1]


def test_system_python_installs_for_this_user():
    run = Runner()
    ok, _ = pull.ensure_hub_lib(run=run, which=lambda n: None, exe=PY, in_venv=False)
    assert ok and run.calls[0] == [PY, "-m", "pip", "install", "--user", "huggingface_hub"]


def test_every_road_failing_gives_one_plain_sentence():
    ok, why = pull.ensure_hub_lib(run=Runner(fail=("pip", "ensurepip", "uv")), which=lambda n: "/bin/uv", exe=PY,
                                  in_venv=True)
    assert ok is False
    assert "\n" not in why and "Traceback" not in why and "huggingface_hub" in why and why.endswith(".")


def test_the_disk_gate_refuses_at_the_kits_limit_and_for_a_model_too_big_for_the_room():
    limit = pull.DISK_LIMIT_PCT
    assert limit == 89
    full = lambda p: SimpleNamespace(used=90, total=100)               # noqa: E731
    ok, why = pull.disk_gate(Path("."), None, disk=full)
    assert not ok and "89%" in why
    roomy = lambda p: SimpleNamespace(used=10, total=1000)             # noqa: E731
    assert pull.disk_gate(Path("."), 100, disk=roomy)[0] is True
    ok, why = pull.disk_gate(Path("."), 900, disk=roomy)               # room under the gate is 880
    assert not ok and "room" in why


def test_main_names_the_licence_before_fetching_and_stops_at_a_full_disk(tmp_path, monkeypatch):
    status = tmp_path / "pull.json"
    events = []
    fake_mod = SimpleNamespace(REPO_OK=__import__("re").compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$"),
                               hub_lib_present=lambda: True, card_memory=lambda: {"free": None},
                               weight_bytes=lambda p: None, gb_word=str, GB=1e9)
    monkeypatch.setattr(pull, "_mod", lambda: fake_mod)
    monkeypatch.setattr(pull, "model_facts", lambda repo: {"license": "apache-2.0", "bytes": 1000})
    monkeypatch.setattr(pull, "disk_gate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(pull, "fetch", lambda repo, cache: events.append(("fetch", _read(status))) or str(tmp_path))
    assert pull.main(["--repo", "Org/Tiny", "--status", str(status)]) == 0
    seen = events[0][1]
    assert seen["phase"] == "pulling" and "apache-2.0" in seen["note"]        # said before the fetch began
    # full disk: nothing fetched, a plain failure
    events.clear()
    monkeypatch.setattr(pull, "disk_gate", lambda *a, **k: (False, "the disk is at 91%. A pull waits until it is under 89%."))
    assert pull.main(["--repo", "Org/Tiny", "--status", str(status)]) == 1
    assert events == [] and _read(status)["phase"] == "failed"


def _read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))
