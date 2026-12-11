"""Build 28 (lander 3, item 1): LOOKS HELD TO THE KIT'S LANGUAGE. A quick listen (0.6 to 1.2 s) that catches only a scrap of
the person's voice came back as Chinese characters on the older ear (measured 12-10, three times). The older ear's
runtime has a fixed prompt and takes no language; the new ear's prompt is chosen by language. So: (1) the new ear's
language is CRISSA_ASR_LANGUAGE, else the kit's language from Init, else English; (2) the ear's look lane drops a text in a
script the kit's language does not use (empty text, dropped=script). Kill: CRISSA_BARGE_LOOK_SCRIPT=0. Stubs only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "voice"))
from crissa_voice import cohere_asr as C  # noqa: E402
from crissa_ear import barge  # noqa: E402


def _tier(home: Path, code: str) -> None:
    (home / "voice-tier.json").write_text(json.dumps({"facts": {"language": {"code": code}}}), encoding="utf-8")


def test_engine_language_follows_the_kit(tmp_path):
    assert C._env_language({"CRISSA_HOME": str(tmp_path)}) == "en"          # nothing recorded: English
    _tier(tmp_path, "de")
    assert C._env_language({"CRISSA_HOME": str(tmp_path)}) == "de"
    assert C._env_language({"CRISSA_HOME": str(tmp_path), "CRISSA_ASR_LANGUAGE": "fr"}) == "fr"   # the setting wins


@pytest.mark.parametrize("text,lang,ok", [
    ("你猜猜。", "en", False), ("喵喵喵。", "en", False), ("Stop!", "en", True),
    ("hold on 你好", "en", True),                 # mostly Latin: kept, the judge strips the stray characters
    ("你好", "zh", True), ("こんにちは", "ja", True), ("你猜猜。", "", True), ("你猜猜。", "de", False)])
def test_look_script_ok(text, lang, ok):
    assert barge.look_script_ok(text, lang) is ok


def test_switch_off_keeps_the_text(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_LOOK_SCRIPT", "0")
    assert barge.look_script_ok("你猜猜。", "en") is True


class _Resp:
    def __init__(self, body): self._b = json.dumps(body).encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def test_asr_look_drops_a_foreign_script_text(monkeypatch, tmp_path):
    _tier(tmp_path, "en")
    monkeypatch.setattr(barge, "HOME", tmp_path)
    barge._LANG_CACHE.update(at=0.0, code="")
    monkeypatch.setattr(barge.urllib.request, "urlopen", lambda *a, **k: _Resp({"text": "你猜猜。", "probe": True}))
    got = barge.asr_look("http://x", b"\0\0" * 100, 16000)
    assert got["text"] == "" and got["dropped"] == "script"
    monkeypatch.setattr(barge.urllib.request, "urlopen", lambda *a, **k: _Resp({"text": "Stop", "probe": True}))
    got = barge.asr_look("http://x", b"\0\0" * 100, 16000)
    assert got["text"] == "Stop" and "dropped" not in got


def test_unknown_language_drops_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(barge, "HOME", tmp_path)          # no voice-tier.json
    barge._LANG_CACHE.update(at=0.0, code="")
    monkeypatch.setattr(barge.urllib.request, "urlopen", lambda *a, **k: _Resp({"text": "你猜猜。"}))
    assert barge.asr_look("http://x", b"\0\0" * 100, 16000)["text"] == "你猜猜。"
