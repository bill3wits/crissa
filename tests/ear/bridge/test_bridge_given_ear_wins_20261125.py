"""The given ear wins (2026-11-25, house-rails-09; found by house-rails-1d: a scratch bridge started with --stt of its own
ear polled her LIVE ear for 13 minutes, read-only). settings.apply derived the turns, health, voice-lock, house-command
and /stt URLs from the PORT TABLE, never from the ear it was given (--stt sets RAIL_STT_URL). Now every derived URL
comes from the given ear; with none given, each is today's value byte for byte."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from crissa_bridge import settings as S

ROOT = Path(__file__).resolve().parents[3]
DERIVED = {
    "EAR_BRIDGE_TURNS": "/v1/turns?n=30&via=ear,stt",
    "EAR_BRIDGE_STT_HEALTH": "/health",
    "EAR_BRIDGE_VOICE_LOCK": "/v1/house/voice",
    "HOUSE_CMD_VOICE": "/panel/voice",
    "HOUSE_CMD_SURFACE": "/panel/surface-mode",
    "RAIL_VOICE_STT": "/stt",
}
OTHER_EAR = "http://127.0.0.1:18390"


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items()
            if k not in DERIVED and k != "RAIL_STT_URL" and not k.startswith("CRISSA_PORT_")}


def test_a_given_ear_reaches_every_derived_url(tmp_path):
    env = _clean_env()
    env["RAIL_STT_URL"] = OTHER_EAR + "/"
    S.apply(env=env, path=tmp_path / "no-ear.json")
    for var, tail in DERIVED.items():
        assert env[var] == OTHER_EAR + tail, var
    assert env["RAIL_STT_URL"] == OTHER_EAR + "/"          # the given value itself is never rewritten


def test_with_no_ear_given_every_url_is_the_port_tables_as_before(tmp_path):
    env = _clean_env()
    S.apply(env=env, path=tmp_path / "no-ear.json")
    base = S.url("stt", env).rstrip("/")
    assert env["RAIL_STT_URL"] == S.url("stt", env)
    for var, tail in DERIVED.items():
        assert env[var] == base + tail, var


def test_ear_json_still_names_the_ear_when_nothing_is_given(tmp_path):
    p = tmp_path / "ear.json"
    p.write_text('{"bridge": {"stt_url": "http://127.0.0.1:18391"}}')
    env = _clean_env()
    S.apply(env=env, path=p)
    assert env["EAR_BRIDGE_TURNS"] == "http://127.0.0.1:18391/v1/turns?n=30&via=ear,stt"


def test_the_environment_wins_over_ear_json_as_for_every_key(tmp_path):
    p = tmp_path / "ear.json"
    p.write_text('{"bridge": {"stt_url": "http://127.0.0.1:18391"}}')
    env = _clean_env()
    env["RAIL_STT_URL"] = OTHER_EAR
    S.apply(env=env, path=p)
    assert env["EAR_BRIDGE_STT_HEALTH"] == OTHER_EAR + "/health"


def test_a_url_pinned_by_hand_still_wins(tmp_path):
    env = _clean_env()
    env["RAIL_STT_URL"] = OTHER_EAR
    env["EAR_BRIDGE_TURNS"] = "http://127.0.0.1:1/x"
    S.apply(env=env, path=tmp_path / "no-ear.json")
    assert env["EAR_BRIDGE_TURNS"] == "http://127.0.0.1:1/x"


def test_the_bridge_script_hands_its_stt_flag_to_every_derived_url(tmp_path):
    """the real entry point: --stt, then the module constants the bridge polls"""
    code = (
        "import os, sys, runpy;"
        "sys.argv = ['crissa-bridge.py', '--stt', %r, '--status'];"
        "runpy.run_path(%r, run_name='not_main')['main'](sys.argv[1:]);"
        "from crissa_bridge import ear_bridge as B, speculate as P;"
        "print(B.STT_TURNS); print(B.STT_HEALTH); print(B.STT_VOICE); print(P._status_url())"
    ) % (OTHER_EAR, str(ROOT / "modules" / "ear" / "scripts" / "crissa-bridge.py"))
    env = _clean_env()
    env["CRISSA_HOME"] = str(tmp_path)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "modules" / "ear"), str(ROOT / "lib"), env.get("PYTHONPATH", "")])
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    lines = out.stdout.strip().splitlines()[-4:]
    assert lines == [OTHER_EAR + "/v1/turns?n=30&via=ear,stt", OTHER_EAR + "/health", OTHER_EAR + "/v1/house/voice",
                     OTHER_EAR + "/v1/ear/status"]
