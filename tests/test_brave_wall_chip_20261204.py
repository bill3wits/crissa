"""The Brave page carries the WALL chip (his 12-02 word 'same for Brave instance'): ftWall after ftBlur, wireWall,
and no wall_close in the chip's handler (it hides the wallpaper only, it never closes the window)."""
import pathlib

PAGE = pathlib.Path(__file__).resolve().parent.parent / "display" / "voiceonly-home.html"


def _t():
    return PAGE.read_text(encoding="utf-8")


def test_wall_chip_after_blur():
    t = _t()
    assert "ftBlur" in t and "ftWall" in t
    assert t.find('id="ftWall"') > t.find('id="ftBlur"')


def test_wire_wall_present_and_does_not_close():
    t = _t()
    i = t.find("function wireWall")
    assert i > 0
    body = t[i:i + 800]
    assert "wallpaper-off" in body
    assert "wall_close" not in body
    assert "body.wallpaper-off #ascii" in t
