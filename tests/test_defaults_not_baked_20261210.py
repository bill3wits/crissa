"""(b28 E5, ultra scan G2) The launcher's unit must carry what the PERSON gave, not what the kit's defaults / tuning file filled, or a later
default change never reaches an installed kit. Source pins on scripts/crissa.py, plus the behaviour of the filter."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "crissa.py").read_text(encoding="utf-8")


def test_person_env_leaves_out_what_the_files_filled():
    assert '_FILLED = set(TUNING.get("applied") or ()) | set(TUNING.get("defaults_applied") or ())' in SRC
    assert "PERSON_ENV = {k: v for k, v in os.environ.items() if k not in _FILLED}" in SRC
    assert SRC.index("_FILLED =") < SRC.index("PERSON_ENV =")


def test_the_init_install_names_leave_them_out_too():
    assert "sorted(k for k in crissa_service.carried_env(os.environ) if k not in _FILLED)" in SRC


def test_the_filter_keeps_a_name_the_person_set():
    tuning = {"applied": ["A"], "defaults_applied": ["B"]}
    filled = set(tuning.get("applied") or ()) | set(tuning.get("defaults_applied") or ())
    env = {"A": "1", "B": "2", "C": "3"}
    assert {k: v for k, v in env.items() if k not in filled} == {"C": "3"}
