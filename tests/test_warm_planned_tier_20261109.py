"""The keep-warm is planned at a first start from the PLANNED tier (the User 2026-11-09: "after init on a high end build all
these services are running to include the chatterbox and keep warm Turbo")."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import crissa_voice_warm as W  # noqa: E402


def test_the_planned_tier_names_the_voice_to_warm_before_setup_writes_one(tmp_path):
    assert W.target(tmp_path)[0] == "", "no written tier: nothing to warm (the old first-start answer)"
    assert W.target(tmp_path, rec={"main": "turbo"})[0] == "turbo"
    assert W.target(tmp_path, rec={"main": "multilingual"})[0] == "multilingual"
    assert W.target(tmp_path, rec={"main": "kokoro"})[0] == ""


def test_the_launcher_plans_the_warm_from_the_planned_tier_with_a_kill(monkeypatch):
    src = (ROOT / "scripts" / "crissa.py").read_text(encoding="utf-8")
    assert "and warm_wanted(a.tier)" in src and "CRISSA_WARM_PLANNED_TIER" in src
    import importlib.util
    spec = importlib.util.spec_from_file_location("crissa_launcher_x", ROOT / "scripts" / "crissa.py")
    fn = src.split("def warm_wanted(tier: dict | None = None) -> bool:", 1)[1].split("\ndef ", 1)[0]
    ns = {"os": __import__("os")}
    ns["__builtins__"] = __builtins__
    exec("def warm_wanted(tier=None):" + fn, ns)
    monkeypatch.delenv("CRISSA_WARM_PLANNED_TIER", raising=False)
    monkeypatch.setattr(W, "target", lambda home=None, rec=None: ("turbo", "") if rec else ("", "not picked yet"))
    assert ns["warm_wanted"]({"main": "turbo"}) is True
    monkeypatch.setenv("CRISSA_WARM_PLANNED_TIER", "0")
    assert ns["warm_wanted"]({"main": "turbo"}) is False, "the kill: the written record only"
