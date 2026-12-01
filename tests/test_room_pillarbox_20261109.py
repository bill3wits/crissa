"""ROOM mode never stretches a portrait library (the User 2026-11-09: "FT is perfect. Just needs not to stretch or fill in 16:9
(Room) mode"). The desk Wall's tile, render_ft in room mode."""
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import house_wall_ascii_render as R  # noqa: E402


def _im(w, h, c=(200, 120, 40, 255)):
    return Image.new("RGBA", (w, h), c)


def test_a_portrait_film_is_fitted_inside_16_9_on_black_bars(monkeypatch):
    monkeypatch.delenv("CRISSA_ROOM_PILLARBOX", raising=False)
    monkeypatch.delenv("CRISSA_ROOM_BAR", raising=False)
    BAR = R.INK3 + (255,)
    out = R.room_fit(_im(720, 1280), 480, 270)
    assert out.size == (480, 270)
    w = round(720 * 270 / 1280)                         # 152 px wide, the film's own aspect
    left = (480 - w) // 2
    assert BAR == (0x4A, 0x51, 0x63, 255) and R.room_bar_colour({}) == BAR, "the house wall's own grey"
    assert out.getpixel((2, 135)) == BAR and out.getpixel((477, 135)) == BAR, "grey bars at the sides"
    assert out.getpixel((240, 135))[:3] == (200, 120, 40), "the picture in the middle, whole"
    assert out.getpixel((left + 2, 135))[:3] == (200, 120, 40) and out.getpixel((left - 3, 135)) == BAR


def test_a_landscape_film_at_the_boxs_aspect_is_resized_exactly_as_before(monkeypatch):
    monkeypatch.delenv("CRISSA_ROOM_PILLARBOX", raising=False)
    im = _im(1280, 720)
    assert R.room_fit(im, 480, 270).tobytes() == im.resize((480, 270), Image.Resampling.LANCZOS).tobytes()
    im2 = _im(1280, 700)                                # inside the 3 % tolerance
    assert R.room_fit(im2, 480, 270).tobytes() == im2.resize((480, 270), Image.Resampling.LANCZOS).tobytes()


def test_the_kill_is_the_stretch_and_the_bar_colour_is_his(monkeypatch):
    monkeypatch.setenv("CRISSA_ROOM_PILLARBOX", "0")
    im = _im(720, 1280)
    assert R.room_fit(im, 480, 270).tobytes() == im.resize((480, 270), Image.Resampling.LANCZOS).tobytes()
    monkeypatch.delenv("CRISSA_ROOM_PILLARBOX")
    monkeypatch.setenv("CRISSA_ROOM_BAR", "#102030")
    assert R.room_fit(im, 480, 270).getpixel((1, 1)) == (16, 32, 48, 255)
    monkeypatch.setenv("CRISSA_ROOM_BAR", "nonsense")
    assert R.room_fit(im, 480, 270).getpixel((1, 1)) == R.INK3 + (255,), "a bad colour falls back to the grey"


def test_render_ft_uses_it_in_room_mode_only(monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "lib" / "house_wall_ascii_render.py").read_text(encoding="utf-8")
    body = src.split("def render_ft(", 1)[1].split("\ndef ", 1)[0]
    assert "crop = room_fit(crissa, ftw, fth)" in body
    assert "crissa.crop(ft_src_box(crissa.width, crissa.height))" in body, "FT mode is still the crop"


def test_the_web_wall_twin_has_the_same_numbers():
    """display/voiceonly-home.html carries roomFitRect; the desk Wall's room_fit_rect gives the same rect for every size."""
    import json
    import re
    import shutil
    import subprocess
    html = (Path(__file__).resolve().parent.parent / "display" / "voiceonly-home.html").read_text(encoding="utf-8")
    assert "roomPillarboxOn()" in html and "CRISSA_ROOM_PILLARBOX=0 on the desk Wall" in html
    m = re.search(r"var ROOM_FIT_TOL = .*?\nfunction roomFitRect.*?\n}\n", html, re.S)
    assert m, "roomFitRect is in the page"
    cases = [(720, 1280, 480, 270), (720, 1280, 569, 320), (1280, 720, 480, 270), (1280, 700, 480, 270), (736, 400, 480, 270),
             (1080, 1920, 1000, 563), (1000, 1000, 300, 169), (720, 1280, 100, 56)]
    want = [R.room_fit_rect(*c) for c in cases]
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("no node here")
    js = m.group(0) + "console.log(JSON.stringify(%s.map(c => roomFitRect(c[0], c[1], c[2], c[3]))));" % json.dumps(cases)
    got = json.loads(subprocess.run([node, "-e", js], capture_output=True, text=True, check=True).stdout)
    assert [tuple(g) if g else None for g in got] == want
