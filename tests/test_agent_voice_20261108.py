"""Landing 3 (voice through the record): the front-desk speak path reads the worn agent's voice per line (no restart of the voice lane),
keeps today's plan byte for byte with none worn, never lets a record name a sink, and Crissa's own her-voice.json choice is untouched."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import crissa_agent_record as ar  # noqa: E402
import crissa_home as zh  # noqa: E402
import crissa_tts as T  # noqa: E402
import crissa_voice_tiers as VT  # noqa: E402

BASH = {"schema": "crissa-agent/1", "id": "bash", "name": "Bash", "pronoun": {"subject": "he", "object": "him", "possessive": "his"},
        "voice": {"sex": "m", "pocket": {"stock": "charles"}, "kokoro": "am_adam", "say": "Daniel"},
        "profile": {"name": "bash-front"}}


def _worn(monkeypatch, rec=None):
    r = None
    if rec is not None:
        r, bad = ar.validate_block(rec, "/nonexistent")
        assert r is not None, bad
    monkeypatch.setattr(zh, "_worn_agent", lambda: r)
    return r


def test_none_worn_every_answer_is_todays(monkeypatch):
    _worn(monkeypatch)
    assert T.she_voice("kokoro", "crissa", "am_adam") == T.SHE_DEFAULT["kokoro"]["crissa"], "a man's voice on her face is still swapped"
    assert T.she_voice("kokoro", "crissa", "af_heart") == "af_heart"
    assert T.face_default("kokoro", "crissa") == T._face_default_plan("kokoro", "crissa")
    assert VT.pocket_face_voice("crissa", None) == VT.HER_VOICE_POCKET[VT.her_voice()]
    assert VT.pocket_face_voice("lila", None) is None


def test_a_worn_man_is_not_swapped_for_her_voice_and_speaks_with_his_own_names(monkeypatch):
    _worn(monkeypatch, BASH)
    assert T.she_voice("kokoro", "crissa", "am_adam") == "am_adam"
    assert T.face_default("kokoro", "crissa") == "am_adam" and T.face_default("say", "crissa") == "Daniel"
    assert T.face_voice("crissa", "kokoro") == "am_adam"
    assert VT.pocket_face_voice("crissa", None) == "charles" and VT.pocket_face_voice("crissa", None) == "charles"


def test_only_the_front_desk_key_is_the_agents_other_faces_keep_their_voices(monkeypatch):
    _worn(monkeypatch, BASH)
    assert T.she_voice("kokoro", "lila", "am_adam") == T.SHE_DEFAULT["kokoro"]["lila"], "Lila is still held to a woman's voice"
    assert T.face_default("kokoro", "lila") == T._face_default_plan("kokoro", "lila")
    assert VT.pocket_face_voice("lila", None) is None


def test_an_agent_without_a_voice_for_an_engine_falls_back_to_the_installs_plan(monkeypatch):
    rec = dict(BASH, voice={"sex": "m"})
    _worn(monkeypatch, rec)
    assert T.face_default("kokoro", "crissa") == T._face_default_plan("kokoro", "crissa")
    assert VT.pocket_face_voice("crissa", None) == VT.HER_VOICE_POCKET[VT.her_voice()]


def test_the_voice_is_read_per_line_so_a_swap_needs_no_restart(monkeypatch):
    _worn(monkeypatch, None)
    first = VT.pocket_face_voice("crissa", None)
    _worn(monkeypatch, BASH)
    second = VT.pocket_face_voice("crissa", None)
    _worn(monkeypatch, None)
    assert (first, second, VT.pocket_face_voice("crissa", None)) == (VT.HER_VOICE_POCKET["her"], "charles", VT.HER_VOICE_POCKET["her"])


def test_a_record_never_carries_a_sink_into_the_speak_path():
    rec, bad = ar.validate_block(dict(BASH, voice={"sex": "m", "kokoro": "am_adam", "sink": "echocancel_sink"}), "/x")
    assert rec is None and any("sink" in b for b in bad)
    assert ar.engine_voice(ar.validate_block(BASH, "/x")[0], "sink") == ""


def test_the_sex_replaces_the_she_faces_test_for_the_worn_agent(monkeypatch):
    rec, _ = ar.validate_block(BASH, "/x")
    assert ar.sex(rec) == "m" and ar.is_front_desk("crissa") and not ar.is_front_desk("lila")
