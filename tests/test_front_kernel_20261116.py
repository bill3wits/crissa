"""HOUSE_MOUTH_FRONT_KERNEL (house-rails-opus 2026-11-16; his "teeth are not as sharp" on the FORWARD videos): the front landings' one resample of the tile
picture (lib/front3d.render's per-triangle warp, house-conductor _paste_head's remap / affine / perspective) with linear (today, default) | cubic | lanczos."""
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F  # noqa: E402


def test_default_is_today(monkeypatch):
    monkeypatch.delenv("HOUSE_MOUTH_FRONT_KERNEL", raising=False)
    assert F.front_kernel() == cv2.INTER_LINEAR


def test_kernels(monkeypatch):
    for v, k in (("cubic", cv2.INTER_CUBIC), ("lanczos", cv2.INTER_LANCZOS4), ("LINEAR", cv2.INTER_LINEAR), ("junk", cv2.INTER_LINEAR)):
        monkeypatch.setenv("HOUSE_MOUTH_FRONT_KERNEL", v)
        assert F.front_kernel() == k


def test_wired_into_both_front_landings():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("    def _paste_head(")
    body = src[i:src.index("\n    def ", i + 10)]
    assert body.count("_F3K.front_kernel()") == 4      # + the jaw fill's one resample (lib/jaw_fill.apply_affine, 2026-11-16) on the same kernel
    assert "flags=front_kernel()" in (ROOT / "lib" / "front3d.py").read_text()


def test_kernel_switches_key_the_patch_only_when_set(monkeypatch):
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("def resample_key_part():")
    ns = {"os": __import__("os")}
    exec(src[i:src.index("\n\n\n", i)], ns)
    for k in ("HOUSE_MOUTH_FRONT_KERNEL", "HOUSE_MOUTH_ONE_RESAMPLE", "HOUSE_MOUTH_RESAMPLE_KERNEL"):
        monkeypatch.delenv(k, raising=False)
    assert ns["resample_key_part"]() == ()
    monkeypatch.setenv("HOUSE_MOUTH_FRONT_KERNEL", "cubic")
    assert ns["resample_key_part"]() == ("resample", "cubic", False, "")
    monkeypatch.setenv("HOUSE_MOUTH_ONE_RESAMPLE", "1")
    assert ns["resample_key_part"]() == ("resample", "cubic", True, "cubic")
    assert "parts = parts + (_rk,)" in src
