"""cb's parity rulings 12-06 (share WALL-PARITY-20261206-RULINGS-cb.md): the rows ruled DEFAULT ON are ON in the shipped
wall defaults, A6 / A10 / A12 / A22 are NOT, and a reading from a source works with the relief valve off (A10b)."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
ENV = json.loads((Path(__file__).resolve().parents[1] / "config" / "crissa-wall-defaults.json").read_text())["env"]

ON = ["CRISSA_PANEL_BRAIN", "EAR_BRIDGE_WAKE_ACK_BY_STATE", "EAR_BRIDGE_TOOL_WORKING_LINE", "EAR_BRIDGE_STOP_BY_NAME",
      "EAR_BRIDGE_CLOSE_SHEET_ON_THANKS", "CRISSA_SPEAKABLE_TEXT_FIX", "EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS",
      "EAR_BRIDGE_PUBLIC_FOR_NON_USER", "HOUSE_SPEAK_INREPLY_SILENT_FILL", "EAR_BRIDGE_AGREED_STOP_SHEET_DOWN",
      "EAR_BRIDGE_READ_SOURCE", "EAR_BRIDGE_READ_SOURCE_GUEST_NO_SEARCH", "EAR_BRIDGE_PRESPEAK_RECOVER",
      "HOUSE_STALL_WARM_PAUSE_SHORT", "HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN", "HOUSE_FLASHHEAD_OPEN_TICK",
      "HOUSE_FLASHHEAD_LATE_JOIN", "HOUSE_FLASHHEAD_TTL_AFTER_SOUND", "HOUSE_FLASHHEAD_LEFT_LET_GO",
      "HOUSE_FLASHHEAD_SIZED_HOLD_QUIET", "HOUSE_FLASHHEAD_PRIME_IDLE_ONLY", "HOUSE_FLASHHEAD_REPLY_LIGHT_HEARD",
      "HOUSE_FLASHHEAD_TAIL_SHOWN", "HOUSE_WORK_RETURN_FLOOR", "HOUSE_STALL_START_FOLLOWS_GLASS",
      "HOUSE_TOOL_WORK_HOLD", "CRISSA_EAR_ONE_RECORDER", "CRISSA_LOG_OPEN_GROWS"]
OFF = ["HOUSE_FLASHHEAD_BUSY_URL", "HOUSE_RELIEF_VALVE_BREATH_NEAREST",
       "HOUSE_RELIEF_VALVE_BREATH_SLACK_S", "EAR_BRIDGE_LOG_PIECE_ENDS"]
# (fold4, cb 12-06) A10 / A12 land ON (the redesign = trigger + one breath, his live verdict 'working wonderfully'); the brain's busy URL still
# comes from Setup (VALVE_BRAIN is inert without it); the steered tail, NEAREST, the slack margin and the piece-ends log are not shipped on
ON += ["HOUSE_RELIEF_VALVE", "HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "HOUSE_STALL_FOLLOW_GLASS_HOLD", "HOUSE_FLASHHEAD_VALVE_BRAIN",
       "HOUSE_RELIEF_VALVE_TRIGGER", "HOUSE_RELIEF_VALVE_TRIGGER_OPEN", "HOUSE_RELIEF_VALVE_MARK_PAUSE", "HOUSE_RELIEF_VALVE_BREATH_CLIPS",
       "HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "HOUSE_CONVERSATION_HOLD_ON_LOAD", "HOUSE_FLASHHEAD_VALVE_NO_TAIL",
       "HOUSE_FLASHHEAD_KEEP_DONE_PICTURES", "HOUSE_FLASHHEAD_VALVE_BREATH_TAIL", "HOUSE_FACE_FIRST", "HOUSE_RELIEF_VALVE_SENTENCE_ENDS"]


@pytest.mark.parametrize("k", ON)
def test_ruled_on_is_on(k):
    assert ENV.get(k) == "1", k


@pytest.mark.parametrize("k", OFF)
def test_ruled_off_is_not_set_on(k):
    assert ENV.get(k, "0") in ("0", ""), k


def test_prefill_is_not_turned_off_for_a_stranger():
    assert ENV.get("HOUSE_MOUTH_PATCH_PREFILL", "1") != "0"


def test_every_new_key_has_its_why():
    why = json.loads((Path(__file__).resolve().parents[1] / "config" / "crissa-wall-defaults.json").read_text())["why"]
    assert all(k in why for k in ON)


def test_a_reading_from_a_source_works_with_the_valve_off(monkeypatch, tmp_path):
    for p in (ROOT / "modules" / "ear", ROOT / "lib"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    from crissa_bridge import own_tools, reading_source as rs, ear_bridge
    for k in ON:
        monkeypatch.setenv(k, "1")
    monkeypatch.delenv("HOUSE_RELIEF_VALVE", raising=False)
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", raising=False)
    assert rs.on() and rs.guest_no_search() and not ear_bridge.relief_valve_on()
    gen = "Genesis 1\n\n1 In the beginning, God created the heavens and the earth."
    monkeypatch.setattr(own_tools, "_lane_get", lambda *a, **k: None)
    monkeypatch.setattr(own_tools, "DOCS", Path("/nonexistent-docs"))
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "_fetch", lambda url: "NOT DONE: 404")
    monkeypatch.setattr(own_tools, "web_read_doc", lambda url, find="", title="":
                        ("", {"title": "Genesis 1", "text": gen}) if "bible-api.com/genesis" in url else ("NOT DONE", None))
    doc, rec = rs.resolve("Could you read from Genesis?", private=True)
    assert doc and "In the beginning" in doc["text"]
    wrote = tmp_path / "known.json"
    assert ear_bridge.valve_known_note(doc["text"], "Genesis", path=wrote) is False and not wrote.exists()
