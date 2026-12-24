"""b29 (12-15, after the first card window: 'The expanded size of the tensor (56) must match the existing size (48)'): the drawer's size VIEWS, no card. A fake
pipeline whose tensors carry the REAL shapes (picture size / 8) and a drawer walked 512 -> 448 -> 384 -> 448 -> 512 through warm_views and through two pieces
each: any size-shaped thing left over from another size fails here. A view that cannot be warmed is dropped from the ladder and the top stays.

Size-shaped, PER VIEW (swapped, or put back at the view's own start by _apply_view): target_h / target_w, lat_h / lat_w, cond_image_dict,
cond_image_tensor_dict, ref_img_latent_dict (the anchors' reference latents), the rope tables (FM.rope_apply, a closure over cos / sin of the grid),
and the carried state built from them by reset_person_name: latent_motion_frames, ref_img_latent, original_color_reference; the Hub's quiet leads, primed
state, warm starts and snapshots are the top's only (the Hub never restores them onto another size).
SIZE-FREE: the generator, the timesteps, the sound window (dq), the decoders (full / small / mixed), the model weights, the noise (drawn fresh each chunk at
the current lat), JPEG making."""
from __future__ import annotations

import importlib.util
import sys
import types
from collections import deque
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_service_views", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

SIZES = (384, 448, 512)


@pytest.fixture
def FM(monkeypatch):
    mod = types.ModuleType("flash_head.src.modules.flash_head_model")
    mod.rope_apply = ("rope", 512 // 8)
    for name in ("flash_head", "flash_head.src", "flash_head.src.modules"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "flash_head.src.modules.flash_head_model", mod)
    return mod


class FakeP:
    def __init__(self):
        self.person_name = "base"
        self.calls = 0
        self.fail_lat = None

    def reset_person_name(self, name):
        if name is not None:
            self.person_name = name
        self.ref_img_latent = self.ref_img_latent_dict[self.person_name]
        self.original_color_reference = self.cond_image_tensor_dict[self.person_name]
        self.latent_motion_frames = self.ref_img_latent[:, :1].copy()

    def generate(self, FM):
        self.calls += 1
        if self.fail_lat == self.lat_h:
            raise RuntimeError("compile blew up at %d" % self.lat_h)
        noise = np.zeros((16, 13, self.lat_h, self.lat_w))
        noise[:, :1] = self.latent_motion_frames              # THE LINE THAT FAILED LIVE: (16,1,56,56) into (16,1,48,48)
        assert self.ref_img_latent.shape[-2:] == (self.lat_h, self.lat_w)
        assert self.original_color_reference.shape[-2:] == (self.target_h, self.target_w)
        assert FM.rope_apply == ("rope", self.lat_h), "the position tables of another size"
        self.latent_motion_frames = np.zeros((16, 1, self.lat_h, self.lat_w))     # what the encode of the shown frames gives


def _drawer(FM):
    d = object.__new__(S.FlashHeadDrawer)
    p = FakeP()
    d.p, d.anchors, d.rope_real = p, ["base", "a001"], True
    d.torch = types.SimpleNamespace(cuda=types.SimpleNamespace(reset_peak_memory_stats=lambda i: None))
    d.deque, d.cached, d.dq = deque, 8, deque([0.0] * 8, maxlen=8)
    d.decoder, d._decoders = "full", None
    d.use = lambda route: True
    d.views, d.top_size, d.cur_size = {}, 512, None

    def warm():
        p.generate(FM)
        d.reset()
        return 0.0
    d.warm = warm
    for sz in SIZES:                                           # what add_views captures per size
        lat = sz // 8
        p.target_h = p.target_w = sz
        p.lat_h = p.lat_w = lat
        p.cond_image_dict = {"base": sz}
        p.cond_image_tensor_dict = {n: np.zeros((3, 1, sz, sz)) for n in d.anchors}
        p.ref_img_latent_dict = {n: np.zeros((16, 9, lat, lat)) for n in d.anchors}
        FM.rope_apply = ("rope", lat)
        d.views[sz] = d._capture_view()
    d._apply_view(d.views[512])
    d.cur_size = 512
    return d, p


def _piece(d, p, FM, size):
    assert d.use_size(size)
    d.reset("a001")
    for _ in range(2):                                         # two chunks of a piece
        p.generate(FM)


def test_walking_the_sizes_both_ways_never_meets_a_shape_of_another_size(FM):
    d, p = _drawer(FM)
    for size in (512, 448, 384, 448, 512, 384, 512):
        _piece(d, p, FM, size)
        _piece(d, p, FM, size)
        nxt = SIZES[(SIZES.index(size) + 1) % 3]
        assert d.use_size(nxt)
        p.generate(FM)                       # a chunk straight after the swap, with no reset of ours: the view's own start is already in place


def test_warm_views_warms_every_size_and_ends_on_the_top(FM):
    d, p = _drawer(FM)
    d.warm_views({})
    assert sorted(d.views) == [384, 448, 512], 'a size was dropped'
    assert d.cur_size == 512 and p.lat_h == 64 and p.calls == 2          # 448 and 384 (the top is warmed by the service's own warm)
    _piece(d, p, FM, 512)


def test_a_view_that_fails_to_warm_is_dropped_and_the_top_stays(FM):
    d, p = _drawer(FM)
    p.fail_lat = 56                                                       # 448 cannot warm
    d.warm_views({})
    assert sorted(d.views) == [384, 512] and d.cur_size == 512
    _piece(d, p, FM, 512)
    _piece(d, p, FM, 384)
    assert d.use_size(448) is False                                       # no such view: the piece is drawn where the drawer is


def test_the_top_is_never_dropped(FM):
    d, p = _drawer(FM)
    d.drop_view(512, "x")
    assert 512 in d.views
