"""Build 30, the parity fold (12-23, the foreman's table): eight values that ran on the User's Wall from his own tuning file are now the
shipped file's (config/crissa-wall-defaults.json, same mechanism as 004b8a0ba). The two settings tables (the ear's, the bridge's) already
carry his listening and patience dials: pinned here, not moved. Model-free, no ports, no state home."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "lib", ROOT / "modules" / "ear"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

SHIPPED = ROOT / "config" / "crissa-wall-defaults.json"
REGISTRY = ROOT / "config" / "crissa-switches.json"
EAR_TABLE = ROOT / "modules" / "ear" / "crissa_ear" / "settings.py"
BRIDGE_TABLE = ROOT / "modules" / "ear" / "crissa_bridge" / "settings.py"

FOLDED = {"EAR_BRIDGE_MIC_HOLD_REPORT_ONLY": "1", "HOUSE_SPEAK_MIC_HOLD": "1", "EAR_BRIDGE_HISTORY_TOOL_MARK": "1",
          "EAR_BRIDGE_WIND_DOWN": "1", "EAR_BRIDGE_WIND_DOWN_FACING": "0", "HOUSE_FLASHHEAD_BRAIN_SIGNAL": "1",
          "HOUSE_FLASHHEAD_LIGHT_STAY": "0", "CRISSA_FILL_REMARK_BLANK": "1"}
# kept OUT of the shipped file on purpose: his data (measured at his microphone), the wake lines (his tuned words), the greeting
# (ships on by the code's own default). EAR_OWN_VERDICT came OFF this list 12-24: his ruling after his own trial, see EAR_ACTING.
OUT_OF_THE_FILE = ("RAIL_VOICE_MATCH_SIM", "EAR_BRIDGE_BARE_WAKE_TEXT", "HOUSE_GOOD_MORNING_DRY")
# 12-24, his rulings at the screen ("1y 2n- ship it works great 3y"): the three ear steps ship ACTING, at his Wall's values; his
# voice bar stays his only (RAIL_VOICE_MATCH_SIM, above). The steps still report-first stay out of the file.
EAR_ACTING = {"EAR_OWN_VERDICT": "1", "EAR_BRIDGE_OVER_LINE_FACTS": "1", "EAR_BRIDGE_OVER_LINE_ASK_WORDS": "0"}
EAR_ACTING_20261229 = {"EAR_BRIDGE_SENTENCE_YIELD": "1"}
STILL_REPORT_FIRST = ("EAR_BRIDGE_OWN_TO_JUDGE", "EAR_BRIDGE_PRIORITY_LINE")

# names the file sets that the scanner (scripts/crissa-switches.py) cannot see: read through a table (flashhead-service.py ENV_KEYS and
# the like). The list may only SHRINK: a name that the registry learns to see comes OUT of it.
UNSEEN = (
    "EAR_BRIDGE_CARRY_TODO",
    "EAR_BRIDGE_DONE_LINE_LAST",
    "EAR_BRIDGE_HELD_EVAL",
    "EAR_BRIDGE_HELD_RESEND_WAIT_S",
    "EAR_BRIDGE_INTRO_BEFORE_READ",
    "EAR_BRIDGE_JOB_FILL_PUSH",
    "EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY",
    "EAR_BRIDGE_JOB_NO_BOARD",
    "EAR_BRIDGE_LEAD_IN_REST",
    "EAR_BRIDGE_OWN_CLAUSE_ANSWER",
    "EAR_BRIDGE_READ_FROM_SHOWN",
    "EAR_BRIDGE_SAVE_CLAIM",
    "EAR_BRIDGE_SERVING_NAME",
    "EAR_BRIDGE_SHOWN_READ_ASKED",
    "EAR_BRIDGE_TOOL_WORKING_LINE",
    "HOUSE_FLASHHEAD_AHEAD_GUARD",
    "HOUSE_FLASHHEAD_DECODER_SYNC",
    "HOUSE_FLASHHEAD_FIRST_PIECE_HOLD",
    "HOUSE_FLASHHEAD_FULL_FIRST",
    "HOUSE_FLASHHEAD_KEEP_DONE_PICTURES",
    "HOUSE_FLASHHEAD_LIGHT_LOSING",
    "HOUSE_FLASHHEAD_LIGHT_STAY",
    "HOUSE_FLASHHEAD_PRIME_IDLE_ONLY",
    "HOUSE_FLASHHEAD_QUEUED_AHEAD",
    "HOUSE_FLASHHEAD_REPLY_LIGHT",
    "HOUSE_FLASHHEAD_REPLY_LIGHT_HEARD",
    "HOUSE_FLASHHEAD_SIZED_HOLD_QUIET",
    "HOUSE_FLASHHEAD_TTL_AFTER_SOUND",
    "HOUSE_FLASHHEAD_VALVE_BRAIN",
    "HOUSE_FLASHHEAD_VALVE_BREATH_TAIL",
    "HOUSE_FLASHHEAD_VALVE_CATCHUP",
    "HOUSE_FLASHHEAD_VALVE_HELD",
    "HOUSE_FLASHHEAD_VALVE_HONEST",
    "HOUSE_FLASHHEAD_VALVE_MARGIN",
    "HOUSE_FLASHHEAD_VALVE_NO_TAIL",
    "HOUSE_FLASHHEAD_VALVE_OWN",
    "HOUSE_RELIEF_VALVE_BREATH_CLIPS",
    "HOUSE_RELIEF_VALVE_BREATH_ROUND_UP",
    "HOUSE_RELIEF_VALVE_LOAD_GAP_S",
    "HOUSE_RELIEF_VALVE_TRIGGER",
    "HOUSE_RELIEF_VALVE_TRIGGER_OPEN",
    "HOUSE_STALL_ANY_LISTEN",
    "HOUSE_STALL_LAND",
    "HOUSE_STALL_PLAN",
    "HOUSE_WALL_QT_BLACK_MODES",
    "HOUSE_WALL_QT_CLOSE_FADE_MS",
    "HOUSE_WALL_QT_FLOAT",
    "HOUSE_WALL_QT_MENU_V2",
    "HOUSE_WALL_QT_ROUND_WINDOW",
    "HOUSE_WALL_QT_UNIFORM",
    "CRISSA_CLEAN_HOUSE_TIMER",
    "CRISSA_DAY_END_BACK_BY",
    "CRISSA_FLASHHEAD_FILM_NOT_SILENT_TILES",
    "CRISSA_FLASHHEAD_POSE_PREROLL_S",
    "CRISSA_FLASHHEAD_POSE_SEAM",
    "CRISSA_FLASHHEAD_POSE_SEAM_HOLD_S",
    "CRISSA_HELD_LOG_LINE",
    "CRISSA_KNEES_ARMED_MOVE_UNDER_VOICE",
    "CRISSA_KNEES_LOOP_HOLD_ON_AIR",
    "CRISSA_LIGHT_ID_EVERY_S",
    "CRISSA_LIGHT_ID_WIDTH",
    "CRISSA_LIPSYNC_GLASS_FOLLOW",
    "CRISSA_LOG_OPEN_GROWS",
    "CRISSA_MENU_V2",
    "CRISSA_RENDER_COMFY",
    "CRISSA_RENDER_FACE_HOLD",
    "CRISSA_RENDER_PULL",
    "CRISSA_SKILL_READ_IN_JOB",
    "CRISSA_SPOKEN_ACRONYMS",
    "CRISSA_WALL_PAGE_V2",
    "CRISSA_WORK_PAGE_RESHOW",
)


def _env():
    return json.loads(SHIPPED.read_text(encoding="utf-8"))


def _table(path: Path) -> dict:
    """{env name: default} of a settings TABLE, read without importing (a value that is not a literal is skipped)."""
    out = {}
    for n in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TABLE" and isinstance(n.value, ast.Dict):
            for v in n.value.values:
                try:
                    name, default = ast.literal_eval(v)
                except (ValueError, TypeError):
                    continue
                out[name] = default
    return out


def disagreements(defaults: dict, registry: dict, tables: list, unseen) -> list:
    """Rows that say a shipped default disagrees with something: (kind, name, detail).
    a) the registry knows the name and its kit_defaults_file is not the file's value (a secret-like name carries none on purpose);
    b) no shipped file reads the name (not in the registry) and it is not in the named list `unseen`;
    c) the name has two different defaults across the defaults file and the tables."""
    rows = []
    for k, v in defaults.items():
        r = registry.get(k)
        if r is None:
            if k not in unseen:
                rows.append(("unread", k, v))
            continue
        if r.get("kind") != "secret-like" and r.get("kit_defaults_file") != v:
            rows.append(("registry", k, (r.get("kit_defaults_file"), v)))
    seen = {}
    for src in [("defaults", defaults)] + list(tables):
        for k, v in src[1].items():
            if k in defaults or any(k in t[1] for t in tables if t is not src):
                seen.setdefault(k, {})[src[0]] = str(v)
    for k, by in seen.items():
        if len(set(by.values())) > 1 and len(by) > 1:
            rows.append(("two defaults", k, by))
    return rows


def _real():
    d = _env()["env"]
    reg = {x["name"]: x for x in json.loads(REGISTRY.read_text(encoding="utf-8"))["switches"]}
    tables = [("ear table", _table(EAR_TABLE)), ("bridge table", _table(BRIDGE_TABLE))]
    return d, reg, tables


def test_the_eight_folded_values_and_their_why():
    f = _env()
    for k, v in FOLDED.items():
        assert f["env"].get(k) == v, (k, f["env"].get(k))
        assert "12-23" in f["why"].get(k, ""), k
    assert "now the shipped default" not in f["why"]["EAR_BRIDGE_MIC_HOLD_REPORT_ONLY"]
    assert set(f["why"]) == set(f["env"])


def test_each_folded_value_is_one_its_code_understands():
    import mic_in_use
    from crissa_bridge import job_chain, mic_hold, wind_down
    import size_rungs
    env = dict(_env()["env"])
    assert mic_in_use.speak_mode(env) == "1"
    assert wind_down.mode(env) == "1"
    assert wind_down.facing_on(env) is False
    assert size_rungs.signal_mode(env) == "on"
    assert job_chain.remark_mode(env) == "1"
    assert mic_hold.report_only_forced(env) is True
    # the tool mark is read once at import by ear_bridge.py: its own truthy words include the file's "1"
    assert env["EAR_BRIDGE_HISTORY_TOOL_MARK"].lower() in ("1", "true", "yes", "on")
    # the light stay: "0" is a value the drawing service's own flag reader takes as off
    assert env["HOUSE_FLASHHEAD_LIGHT_STAY"] in ("0", "off", "false", "no")


def test_held_and_his_data_stay_out_of_the_file():
    env = _env()["env"]
    assert [k for k in OUT_OF_THE_FILE if k in env] == []
    assert [k for k in env if k.startswith("RAIL_")] == []


def test_the_three_ear_steps_ship_acting_and_the_report_first_ones_do_not():
    from crissa_bridge import own_verdict
    f = _env()
    env = dict(f["env"])
    for k, v in EAR_ACTING.items():
        assert env.get(k) == v, (k, env.get(k))
        assert "12-24" in f["why"].get(k, ""), k
    for k, v in EAR_ACTING_20261229.items():
        assert env.get(k) == v, (k, env.get(k))
        assert "2026-12-29" in f["why"].get(k, ""), k
    assert own_verdict.mode(env) == "1"
    assert [k for k in STILL_REPORT_FIRST if k in env] == []


def test_the_disagreement_helper_finds_what_it_should():
    d, reg, tables = _real()
    # doctored copies: a misspelt key, a changed registry line, a table value changed (each must be found)
    assert ("unread", "EAR_BRIDGE_WIND_DOWM", "1") in disagreements(dict(d, EAR_BRIDGE_WIND_DOWM="1"), reg, tables, UNSEEN)
    bad_reg = {k: dict(v) for k, v in reg.items()}
    bad_reg["EAR_BRIDGE_WIND_DOWN"]["kit_defaults_file"] = "report"
    assert any(r[:2] == ("registry", "EAR_BRIDGE_WIND_DOWN") for r in disagreements(d, bad_reg, tables, UNSEEN))
    shared = [k for k in tables[0][1] if k in d] + [k for k in tables[1][1] if k in d]
    assert shared, "no name is shared between the file and a table: the c) check has nothing to compare"
    t2 = [(n, dict(t)) for n, t in tables]
    k = shared[0]
    for n, t in t2:
        if k in t:
            t[k] = t[k] + "x"
    assert any(r[:2] == ("two defaults", k) for r in disagreements(d, reg, t2, UNSEEN))


def test_no_shipped_default_disagrees_with_the_registry_or_a_table():
    d, reg, tables = _real()
    assert disagreements(d, reg, tables, UNSEEN) == []
    assert len(UNSEEN) <= 71          # the list may only shrink
    # and every name on the list is still unseen: a name the scanner learned to see comes OFF the list
    assert [k for k in UNSEEN if k in reg] == [], [k for k in UNSEEN if k in reg]


def test_the_two_tables_carry_his_listening_values():
    bt = _table(BRIDGE_TABLE)
    assert (bt["EAR_BRIDGE_GATHER_SEC"], bt["EAR_BRIDGE_GATHER_MAX"], bt["EAR_BRIDGE_TAIL_SILENCE"], bt["EAR_BRIDGE_FLUSH_FAST"]) \
        == ("5.0", "45.0", "0.35", "0.3")
    assert bt["HOUSE_ORACLE_FACE_WINS"] == "1"
    et = _table(EAR_TABLE)
    assert (et["RAIL_STT_EAR_OPEN_FRAMES"], et["RAIL_STT_SILERO_THR"], et["RAIL_STT_HANGOVER_SEC"], et["RAIL_STT_MAX_UTTER_SEC"],
            et["RAIL_STT_WAKE_HANGOVER_SEC"]) == ("2", "0.35", "2.0", "30", "0.6")
    assert et["RAIL_VOICE_MATCH_SIM"] == "0.50"


def test_the_ear_vad_default_is_silero():
    assert _table(EAR_TABLE)["RAIL_STT_VAD"] == "silero"
