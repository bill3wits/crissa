"""The demo's shipped skill needs only tools that are on in the cut (display, recall, read_source, remember), and a
brief of a file in his files matches it. light-board stays as it was (it files with the dark team tool)."""
from crissa_bridge import skills

STANDING = ["display", "recall", "read_source", "remember", "todo", "skill"]


def test_file_brief_ships_and_needs_no_team(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    got = {s["name"]: s for s in skills._load_dir(skills.SHIPPED)}
    assert set(got["file-brief"]["tools"]) <= set(STANDING)
    assert "team" in got["light-board"]["tools"]


def test_a_brief_of_the_lease_matches_it(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    monkeypatch.setattr(skills, "ROOT", skills.ROOT.parent / "no-such-skills-dir")
    _, hit = skills.turn_text("Give me a brief of the sample lease in my files", STANDING)
    assert hit == "file-brief"
