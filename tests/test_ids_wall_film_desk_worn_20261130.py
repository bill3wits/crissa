"""AN IDs RUN'S WALL PLAYS HER FILM WHATEVER SKIN IS WORN (2026-11-30, the cut at b2ede7f7a: ids-new-person "the Wall did
not show her film vid-facing / vid-left / vid-right ... (the Wall: v2-listen-screen)", 0 of 3). lib/crissa_init
ids_wall_key read the WORN library's inventory for `lila-ids-<film>`, and the desk Crissa's (libraries/crissa-desk-v2)
has none: Setup's rows live in Setup's own library (display/crissa-poses), which the player borrows by key at run time
(house-conductor with_setup_films). So every desk-worn Wall - his own included - held her listen loop through Add/Edit
IDs. A Setup row is now looked up in the worn library first, then in Setup's library; clip_seconds reads the same row."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_init as zi  # noqa: E402


def _desk(tmp: Path) -> Path:
    d = tmp / "libraries" / "crissa-desk-v2"
    d.mkdir(parents=True)
    (d / "inventory.json").write_text(json.dumps({"clips": {
        "v2-listen-screen": {"file": "clip-v2-listen-screen.mp4", "role": "loop", "start": "down", "end": "down"}}}))
    return d


def test_a_desk_worn_wall_finds_setups_film_copies(tmp_path, monkeypatch):
    setup = json.loads((ROOT / "display" / "crissa-poses" / "inventory.json").read_text())["clips"]
    assert {"lila-ids-vid-facing", "lila-ids-vid-left", "lila-ids-vid-right"} <= set(setup)
    monkeypatch.setenv("HOUSE_POSE_DIR", str(_desk(tmp_path)))
    for fid in ("vid-facing", "vid-left", "vid-right"):
        assert zi.ids_wall_key(fid) == "lila-ids-" + fid, fid
    assert zi.ids_wall_key("no-such-film") == ""
    row, base = zi.setup_row("lila-ids-vid-facing")
    assert row.get("file") == setup["lila-ids-vid-facing"]["file"] and base == ROOT / "display" / "crissa-poses"
    # not a Setup key: the worn library only
    assert zi.setup_row("listen-warm") == ({}, Path(str(tmp_path / "libraries" / "crissa-desk-v2")))


def test_the_worn_library_wins_and_the_kill_switch_holds(tmp_path, monkeypatch):
    d = _desk(tmp_path)
    inv = json.loads((d / "inventory.json").read_text())
    inv["clips"]["lila-ids-vid-left"] = {"file": "own.mp4"}
    (d / "inventory.json").write_text(json.dumps(inv))
    monkeypatch.setenv("HOUSE_POSE_DIR", str(d))
    assert zi.setup_row("lila-ids-vid-left") == ({"file": "own.mp4"}, d)
    monkeypatch.setenv("CRISSA_SETUP_FILMS_FROM_KIT", "0")
    assert zi.ids_wall_key("vid-facing") == ""
