"""12-07 job 13: the stack cell never lit on his Wall because no gender is stamped (sex_ok None -> stack = camera x 0.5, and the sex cell served 0.0 = a
red 0). Now: voice and camera agree, sex unread -> stack 1.0; the sex cell is served as not read (None). A read-and-disagreeing sex still fails.
Kill CRISSA_STACK_UNREAD_SEX=0 = today. Display only: nothing grants or refuses on stack / sex."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "presence"))
from crissa_presence import speaker_stack as SS  # noqa: E402


def stack(**kw):
    base = dict(beam_hour=12, voice_sim=0.9, face_sim=0.9, camera=1.0, sex_live=None, sex_user=None)
    base.update(kw)
    return SS.stack_speaker(**base)


def test_voice_and_camera_agree_sex_unread_is_green():
    r = stack()
    assert r["sex_ok"] is None and r["sex"] is None and r["embeds_ok"] and r["stack"] == 1.0


def test_voice_fails_stays_half():
    r = stack(voice_sim=0.05)
    assert r["stack"] == 0.5


def test_camera_not_full_stays_half_of_it():
    assert stack(camera=0.6)["stack"] == 0.3


def test_a_read_sex_that_disagrees_is_not_green():
    r = stack(sex_live="F", sex_user="M")
    assert r["sex_ok"] is False and r["stack"] == 0.5


def test_a_read_sex_that_agrees_is_green():
    assert stack(sex_live="M", sex_user="M")["stack"] == 1.0


def test_the_kill(monkeypatch):
    monkeypatch.setenv("CRISSA_STACK_UNREAD_SEX", "0")
    assert stack()["stack"] == 0.5
