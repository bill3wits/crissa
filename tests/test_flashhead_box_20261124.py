"""The head-box writer (scripts/flashhead-box.py, 2026-11-24, FlashHead wall mode slice 2, piece B).

Made-up libraries in a temporary folder: small head tracks, a still, a manifest. Pinned: one square holding her head
with margin on every frame of the loops she speaks in, kept inside the frame; the loops come from --loop, else
library.json, else the ready playlists; a head that moves too much is refused with the numbers; a missing or
wrong-size still, mixed picture sizes or no face at all are refused; --dry-run writes nothing; an existing file is
kept unless --replace, and then kept beside the new one; nothing is written outside the library."""
from __future__ import annotations

import importlib.util
import json
import struct
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_box", ROOT / "scripts" / "flashhead-box.py")
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

W, H = 1280, 720


def _png(path: Path, w: int, h: int) -> None:
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _track(lib: Path, stem: str, nose_xs, chin_y=430.0, s=200.0, wh=(W, H), nulls=0):
    frames = [{"nose": [x, chin_y - 80], "chin": [x + 4, chin_y], "s": s, "cheek_l": [x - 70, 360],
               "cheek_r": [x + 70, 360], "mouth": [x - 38, 365, 77, 28], "src_wh": list(wh)} for x in nose_xs]
    frames += [None] * nulls
    (lib / ("clip-%s.head.json" % stem)).write_text(json.dumps({"schema": "head_frame/v2", "src_wh": list(wh),
                                                                "frames": frames}))


@pytest.fixture(autouse=True)
def _no_fit(monkeypatch):
    """These libraries are made up (a still with no face): the still's fit to its film (11-25) is tested on its own in
    test_flashhead_fit_still_20261125; here the box is placed as given."""
    monkeypatch.setenv("HOUSE_FLASHHEAD_FIT_STILL", "0")


def _lib(tmp_path, listen=True, still=True) -> Path:
    lib = tmp_path / "lib"
    lib.mkdir()
    if still:
        _png(lib / "anchor.png", W, H)
    if listen:
        (lib / "library.json").write_text(json.dumps({"listen_loop": "v2-listen", "rest_loop": "v2-listen",
                                                      "boot_loop": "v2-rest"}))
    _track(lib, "v2-listen", [640, 650, 660, 655], nulls=2)
    _track(lib, "v2-rest", [645, 648])
    _track(lib, "v2-walk", list(range(100, 1200, 100)))      # walks across the frame: never one square
    return lib


def _files(p: Path) -> set:
    return {x.name for x in p.iterdir()}


def test_one_square_holds_her_head_on_every_frame(tmp_path):
    lib = _lib(tmp_path)
    rec = B.build(lib)
    assert rec["loops"] == ["clip-v2-listen", "clip-v2-rest"] and "library.json" in rec["loops_from"]
    x, y, w, h = rec["head_box"]
    assert w == h and rec["frame_wh"] == [W, H] and rec["still"] == "anchor.png"
    assert x >= 0 and y >= 0 and x + w <= W and y + h <= H
    # every frame's head (2.5 s across, centred on the nose, 0.35 s under the chin) is inside, with margin
    for nx in (640, 650, 660, 655, 645, 648):
        assert x < nx - 250 and nx + 250 < x + w
    assert y + h >= 430 + 70
    cov = rec["coverage"]["clip-v2-listen"]
    assert cov["frames"] == 6 and cov["no_face"] == 2 and cov["whole_head_in_square"] == 4 and cov["least_held"] == 1.0
    assert rec["move_pct"] == pytest.approx(4.0, abs=0.1)     # 20 px of travel on a 500 px head


def test_the_square_is_kept_inside_the_frame(tmp_path):
    lib = _lib(tmp_path)
    _track(lib, "v2-listen", [270, 275], chin_y=300.0)        # near the top left corner
    rec = B.build(lib, ["v2-listen"])
    x, y, w, h = rec["head_box"]
    assert x == 0 and y == 0 and w == h
    assert rec["coverage"]["clip-v2-listen"]["least_held"] == 1.0     # all of her head that is in the frame


def test_a_head_that_moves_too_much_is_refused_with_the_numbers(tmp_path):
    lib = _lib(tmp_path)
    with pytest.raises(B.Refused) as e:
        B.build(lib, ["v2-listen", "v2-walk"])
    msg = str(e.value)
    assert msg.startswith("her head moves too much for one square")
    assert "1000 px across" in msg and "bigger (the limit is 25 %" in msg and "clip-v2-walk" in msg
    # a looser limit is the person's to set
    assert B.build(lib, ["v2-listen", "v2-walk"], max_move=5.0)["head_box"][2] == H


def test_loops_from_ready_playlists_when_there_is_no_manifest(tmp_path):
    lib = _lib(tmp_path, listen=False)
    (lib / "clip-v2-rest.playlist.json").write_text(json.dumps({"coverage": {"ready": True}}))
    (lib / "clip-v2-walk.playlist.json").write_text(json.dumps({"coverage": {"ready": False}}))
    rec = B.build(lib)
    assert rec["loops"] == ["clip-v2-rest"] and "playlist" in rec["loops_from"]


def test_refusals_in_plain_words(tmp_path):
    lib = _lib(tmp_path, still=False)
    with pytest.raises(B.Refused, match="no still to draw from"):
        B.build(lib)
    _png(lib / "anchor.png", 640, 360)
    with pytest.raises(B.Refused, match="is 640x360 but the loops are 1280x720"):
        B.build(lib)
    _png(lib / "anchor.png", W, H)
    with pytest.raises(B.Refused, match="must be a file inside the library"):
        B.build(lib, still="../elsewhere.png")
    _track(lib, "v2-small", [300], wh=(736, 400))
    with pytest.raises(B.Refused, match="different picture sizes"):
        B.build(lib, ["v2-listen", "v2-small"])
    _track(lib, "v2-empty", [], nulls=5)
    with pytest.raises(B.Refused, match="no frame of these loops has her face"):
        B.build(lib, ["v2-empty", "v2-missing"])
    empty = tmp_path / "bare"
    empty.mkdir()
    with pytest.raises(B.Refused, match="names no loop she speaks in"):
        B.build(empty)
    with pytest.raises(B.Refused, match="no library folder"):
        B.build(tmp_path / "nope")


def test_a_clip_without_a_head_track_is_named_and_left_out(tmp_path):
    rec = B.build(_lib(tmp_path), ["v2-listen", "v2-missing"])
    assert rec["no_head_track"] == ["clip-v2-missing"]
    assert "left out (no head track): clip-v2-missing" in B.report(rec)


def test_dry_run_writes_nothing(tmp_path, capsys):
    lib = _lib(tmp_path)
    before = _files(lib)
    assert B.main([str(lib), "--dry-run"]) == 0
    assert _files(lib) == before and _files(tmp_path) == {"lib"}
    out = capsys.readouterr().out
    assert out.startswith("square: x ") and "dry run: nothing written" in out and "whole head in the square" in out


def test_write_then_refuse_then_replace_keeping_the_old(tmp_path, capsys):
    lib = _lib(tmp_path)
    assert B.main([str(lib)]) == 0
    d = json.loads((lib / "flashhead.json").read_text())
    assert set(("head_box", "frame_wh", "still")) <= set(d)
    assert B.main([str(lib)]) == 2
    assert "is there already" in capsys.readouterr().err
    assert B.main([str(lib), "--replace", "--loop", "v2-rest"]) == 0
    kept = [n for n in _files(lib) if n.startswith("flashhead.json.before-")]
    assert len(kept) == 1 and json.loads((lib / kept[0]).read_text()) == d
    assert json.loads((lib / "flashhead.json").read_text())["loops"] == ["clip-v2-rest"]
    assert _files(tmp_path) == {"lib"} and not (lib / "flashhead.json.tmp").exists()


def test_what_it_writes_is_what_the_slot_and_the_service_read(tmp_path):
    import flashhead_live as FL

    lib = _lib(tmp_path)
    assert B.main([str(lib)]) == 0
    rec = FL.read_box_file(lib)
    box, why = FL.box_for_frame(rec, (736, 400))
    assert why == "" and box is not None
    _sspec = importlib.util.spec_from_file_location("flashhead_service_b", ROOT / "scripts" / "flashhead-service.py")
    S = importlib.util.module_from_spec(_sspec)
    _sspec.loader.exec_module(S)
    got = S.library_box(str(lib))
    assert got["head_box"] == json.loads((lib / "flashhead.json").read_text())["head_box"]
    assert got["still"].endswith("anchor.png")


# ---- a head track made on a scaled copy of its films (an older library: Lila 736x400 tracks, 1296x704 films) ---------------

def test_a_track_on_a_scaled_copy_is_scaled_to_its_film_and_an_uneven_one_refused():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fb_scale", Path(__file__).resolve().parents[1] / "scripts" / "flashhead-box.py")
    B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
    assert B.track_scale((1280, 720), (1280, 720)) == 1.0 and B.track_scale((736, 400), None) == 1.0
    assert abs(B.track_scale((736, 400), (1296, 704)) - 1.7605) < 0.002
    import pytest as _pt
    with _pt.raises(B.Refused):
        B.track_scale((736, 400), (1280, 720))                    # not one scale: refused, never guessed


def test_the_box_record_says_where_her_mouth_sits_in_the_square(tmp_path):
    import importlib.util, json as _j
    spec = importlib.util.spec_from_file_location("fb_mouth", Path(__file__).resolve().parents[1] / "scripts" / "flashhead-box.py")
    B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
    frames = [{"nose": [640, 300], "chin": [640, 400], "s": 196, "mouth": [610, 350, 60, 20]} for _ in range(5)]
    (tmp_path / "clip-loop.head.json").write_text(_j.dumps({"src_wh": [1280, 720], "frames": frames}))
    r = B.choose(tmp_path, ["clip-loop"])
    x, y, w, h = r["head_box"]
    assert r["mouth_in_box"] == [round((640 - x) / w, 3), round((360 - y) / h, 3), round(60 / w, 3)]


def test_the_closer_square_puts_her_face_at_half_its_width_and_refuses_when_it_cannot(tmp_path):
    import importlib.util, json as _j
    import pytest as _pt
    spec = importlib.util.spec_from_file_location("fb_close", Path(__file__).resolve().parents[1] / "scripts" / "flashhead-box.py")
    B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
    frames = [{"nose": [640, 330], "chin": [640, 420], "s": 196, "mouth": [610, 380, 60, 20]} for _ in range(5)]
    (tmp_path / "clip-loop.head.json").write_text(_j.dumps({"src_wh": [1280, 720], "frames": frames}))
    got = B.choose(tmp_path, ["clip-loop"])
    box, mib = B.face_square(got)
    assert abs(196 / box[2] - B.FACE_SHARE) < 0.01 and abs(mib[0] - 0.5) < 0.01 and abs(mib[1] - 0.65) < 0.01
    frames = [dict(f, mouth=[610, 30, 60, 20]) for f in frames]            # her mouth near the top: no room
    (tmp_path / "clip-loop.head.json").write_text(_j.dumps({"src_wh": [1280, 720], "frames": frames}))
    with _pt.raises(B.Refused):
        B.face_square(B.choose(tmp_path, ["clip-loop"]))
