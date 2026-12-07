"""A32 (cb 12-06): the kit never starts SGLang itself (scripts/sglang-lane.sh is the house's and no package ships it), so
the --sleep-on-idle advice is one line on Setup's Connect screen."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_setup_connect_screen_says_sleep_on_idle():
    h = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")
    assert "--sleep-on-idle" in h and "SGLang" in h and 'id: "c-sleep-note"' in h


def test_the_kit_ships_no_sglang_launcher():
    pk = json.dumps(json.loads((ROOT / "config" / "crissa-packages.json").read_text()))
    assert "sglang-lane" not in pk and "start-ops.sh" not in pk and "launch_server" not in pk
