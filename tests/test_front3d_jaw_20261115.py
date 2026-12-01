"""MF paste jaw (house-rails-20, 2026-11-15): the chin cut's taper follows the posed tile's own jaw; dark, off = unchanged."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_jaw_switch_is_dark_and_wired():
    s = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert '_front3d_lib_line("HOUSE_MOUTH_FRONT3D_JAW", "0")' in s
    assert "self._f3_jaw = {" in s and "_jw = getattr(self, \"_f3_jaw\", None) if FRONT3D_JAW else None" in s
    # the taper change is only inside the switch: tc / wc stay the library's numbers otherwise
    i = s.index("_jw = getattr(self, \"_f3_jaw\", None) if FRONT3D_JAW else None")
    assert "if _jw and _jw.get(\"frame\") == int(self.i):" in s[i:i + 200]
