"""Build 26, row 26-3, the owed parts (house-rails-28, 12-05): a NAMED BRAIN CHOICE that writes side_ask_prefix and
think_cap into the agent file, and the server start flag --enable-custom-logit-processor where the house starts that
brain (scripts/inkling-lane.sh through scripts/start-ops.sh). Both dark: the choice is refused unless
CRISSA_REASONING_FIRST_CHOICE=1; the flag is passed only with INKLING_CUSTOM_LOGIT=1 (OPS_INKLING_CUSTOM_LOGIT=1 on ops)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_agent as A  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "path", lambda home=None: tmp_path / "agent.json")
    for k in ("CRISSA_REASONING_FIRST_CHOICE", "EAR_BRIDGE_SIDE_ASK_PREFIX", "EAR_BRIDGE_THINK_CAP"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def _stored(home):
    return json.loads((home / "agent.json").read_text())


# ---- the kit's named choice -------------------------------------------------------------------------------------

def test_the_choice_is_named_and_carries_the_two_keys():
    assert A.BRAIN_CHOICES["reasoning-first"] == {"side_ask_prefix": "auto", "think_cap": "64"}


def test_the_choice_is_dark_by_default(home, monkeypatch):
    assert A.brain_choices({}) == {}
    with pytest.raises(ValueError):
        A.save({"url": "http://127.0.0.1:8000/v1", "preset": "local", "brain": "reasoning-first"})
    assert not (home / "agent.json").exists()
    assert A.brain_choices({"CRISSA_REASONING_FIRST_CHOICE": "1"}) == {"reasoning-first": A.BRAIN_CHOICES["reasoning-first"]}


def test_picking_it_writes_both_keys_and_clearing_removes_them(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REASONING_FIRST_CHOICE", "1")
    A.save({"url": "http://127.0.0.1:8000/v1", "preset": "local", "model": "ops", "brain": "reasoning-first"})
    s = _stored(home)
    assert (s["brain"], s["side_ask_prefix"], s["think_cap"]) == ("reasoning-first", "auto", "64")
    A.save({"model": "ops"})                                  # an unrelated change keeps the choice
    assert _stored(home)["think_cap"] == "64"
    A.save({"brain": ""})                                     # cleared
    s = _stored(home)
    assert "brain" not in s and "side_ask_prefix" not in s and "think_cap" not in s
    assert s["url"] == "http://127.0.0.1:8000/v1"


def test_an_unknown_choice_is_refused(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REASONING_FIRST_CHOICE", "1")
    assert A.validate({"brain": "nope"})
    with pytest.raises(ValueError):
        A.save({"brain": "nope"})


def test_a_new_host_drops_the_choice_unless_it_names_one(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REASONING_FIRST_CHOICE", "1")
    A.save({"url": "http://127.0.0.1:8000/v1", "preset": "local", "brain": "reasoning-first"})
    A.save({"url": "https://api.x.ai/v1", "preset": "xai"})  # her own reasoning brain's settings stay with it
    s = _stored(home)
    assert "brain" not in s and "think_cap" not in s and "side_ask_prefix" not in s
    A.save({"url": "http://127.0.0.1:8000/v1", "preset": "local", "brain": "reasoning-first"})
    assert _stored(home)["think_cap"] == "64"


def test_load_hands_the_keys_to_the_bridge(home, monkeypatch):
    """The bridge reads them through connect.config() = crissa_agent.load(): load must not drop them."""
    monkeypatch.setenv("CRISSA_REASONING_FIRST_CHOICE", "1")
    A.save({"url": "http://127.0.0.1:8000/v1", "preset": "local", "brain": "reasoning-first"})
    cfg = A.load()
    assert (cfg.get("side_ask_prefix"), cfg.get("think_cap"), cfg.get("brain")) == ("auto", "64", "reasoning-first")
    from crissa_bridge import connect
    from crissa_bridge import reasoning_first as RF
    monkeypatch.setattr(connect.A, "path", lambda h=None: home / "agent.json")
    assert RF.side_mode() == "auto" and RF.think_cap() == 64
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "0")         # the environment still wins
    assert RF.think_cap() == 0


# ---- the server start flag --------------------------------------------------------------------------------------

def _stub(tmp_path):
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    s = d / "docker"
    s.write_text('#!/bin/sh\n[ "$1" = rm ] && exit 0\necho "ARGS $*"\n')
    s.chmod(0o755)
    w = tmp_path / "inkling-2-mini-test"
    w.mkdir(exist_ok=True)
    (w / "config.json").write_text("{}")
    return s, w


def _lane(tmp_path, **env):
    docker, w = _stub(tmp_path)
    e = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "INKLING_WEIGHTS": str(w), "INKLING_PORT": "8000",
         "INKLING_NAME": "ops", "INKLING_CONTEXT": "131072", "INKLING_DOCKER": str(docker)}
    e.update(env)
    r = subprocess.run(["bash", str(ROOT / "scripts" / "inkling-lane.sh")], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return next(ln for ln in r.stdout.splitlines() if ln.startswith("ARGS "))


def test_the_lane_passes_no_flag_by_default(tmp_path):
    assert "--enable-custom-logit-processor" not in _lane(tmp_path)


def test_the_lane_passes_the_flag_when_asked(tmp_path):
    assert "--enable-custom-logit-processor" in _lane(tmp_path, INKLING_CUSTOM_LOGIT="1")
    with pytest.raises(AssertionError):
        _lane(tmp_path, INKLING_CUSTOM_LOGIT="yes please")   # a typo is a refusal, not a silent default


def test_start_ops_hands_the_switch_to_the_lane(tmp_path):
    # SAFETY (12-05: run on a start-ops.sh without the Inkling dispatch, this fell through to a REAL vLLM start that tried
    # to bind :8000, her live brain's port, and died on "address in use"): never run it unless the dispatch is in the text,
    # and run it with no card visible and a dead port, so a fall-through can reach neither
    text = (ROOT / "scripts" / "start-ops.sh").read_text()
    assert 'exec "$_OPS_ROOT/scripts/inkling-lane.sh"' in text, "no Inkling dispatch in start-ops.sh: not run"
    docker, w = _stub(tmp_path)
    e = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "OPS_MODEL": str(w), "INKLING_DOCKER": str(docker),
         "HOUSE_GPU_MODE_FILE": str(tmp_path / "no-mode"), "HOUSE_TRAIN_HOLD": str(tmp_path / "no-hold"),
         "CUDA_VISIBLE_DEVICES": "", "OPS_PORT": "9", "OPS_INKLING_CUSTOM_LOGIT": "1"}
    r = subprocess.run(["bash", str(ROOT / "scripts" / "start-ops.sh")], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "--enable-custom-logit-processor" in r.stdout
    e.pop("OPS_INKLING_CUSTOM_LOGIT")
    r = subprocess.run(["bash", str(ROOT / "scripts" / "start-ops.sh")], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "ARGS " in r.stdout and "--enable-custom-logit-processor" not in r.stdout
