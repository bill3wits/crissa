"""Public landing pages describe the 2.0.1 release, not a later one."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = {
    "home": SITE / "index.html",
    "labs": SITE / "labs" / "index.html",
    "community": SITE / "community" / "index.html",
    "box": SITE / "box" / "index.html",
}
SKOOL = "https://www.skool.com/rocks-cry-out-labs-4621/about"
FORBIDDEN = (
    "2.0.2",
    "66/66",
    "50/50",
    "NET FENCE",
    "17764",
    "17,764",
    "ba1f2e893",
    "b32-20261230",
    "No account, no telemetry",
    "the weather or a reading for anyone",
    "public things only (the weather",
    "A fresh install starts at Off on a laptop",
    "her brain today",
)


def _text(name):
    return PAGES[name].read_text(encoding="utf-8")


def test_landing_pages_exist():
    for path in PAGES.values():
        assert path.is_file(), path
    assert (SITE / "site.css").is_file()


def test_pages_name_public_201_and_skip_unverified_scores():
    for name, path in PAGES.items():
        text = path.read_text(encoding="utf-8")
        assert "2.0.1" in text, name
        for phrase in FORBIDDEN:
            assert phrase not in text, (name, phrase)


def test_home_carries_201_privacy_and_brain_limits():
    text = _text("home")
    assert "polite talk and no tools" in text
    assert "ID-only is the default on every computer" in text
    assert "CRISSA_LIBRARY_TELEMETRY" in text
    assert "ships no brain" in text
    assert "Qwen4 as the default in the kit's lists" in text
    assert "https://github.com/bill3wits/crissa/releases/tag/v2.0.1" in text
    assert SKOOL in text


def test_labs_leads_with_technical_notes():
    text = _text("labs")
    technical = text.index("What Crissa is")
    ports = text.index("Where each part listens")
    consulting = text.index(">Consulting<")
    retain = text.index("What you can retain us to do")
    assert technical < consulting
    assert ports < consulting
    assert consulting < retain
    assert "polite talk and no tools" in text
    assert "ID-only is the default on every computer" in text
    assert "Nothing on this page is for sale" in text
    assert "coming soon" in text


def test_community_links_the_existing_skool_group():
    text = _text("community")
    assert SKOOL in text
    assert "Rocks Cry Out Labs on Skool" in text


def test_box_keeps_the_dated_hardware_reading():
    text = _text("box")
    assert "2026-10-07" in text
    assert "ships no brain" in text
    assert "Qwen4 as the default in the kit's lists" in text
    assert "polite talk and no tools" in text
