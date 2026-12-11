"""FlashHead cold-start caches (2026-12-10, Build 28):
1. Persistent TorchInductor + bundled AOTAutograd cache dir beside service.json + MXTensor stable hash.
2. prepare_anchors() skip-if-unchanged via anchors-meta.json.
3. Anchor-latent disk cache (anchor-latents.pt) keyed by model, size, torch version, and exact still SHAs.
4. HOUSE_FLASHHEAD_COLD_CACHE=0 cleanly disables all caches (default ON).
Model-free unit tests (no GPU, no live ports)."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "flashhead_service_cc", os.environ.get("FH_SERVICE_PATH") or (ROOT / "scripts" / "flashhead-service.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


def _make_lib(tmp_path: Path):
    lib = tmp_path / "lib"
    lib.mkdir()
    for name, val in (("anchor.png", 60), ("smile.png", 200)):
        cv2.imwrite(str(lib / name), np.full((90, 160, 3), val, np.uint8))
    (lib / "flashhead.json").write_text(
        json.dumps({"head_box": [40, 10, 64, 64], "frame_wh": [160, 90], "still": "anchor.png",
                    "anchors": {"smile": "smile.png"}}),
        encoding="utf-8",
    )
    return lib, S.library_box(str(lib))


def test_cold_cache_switch_defaults_on_and_kills_with_zero():
    assert S.cold_cache_on({}) is True
    assert S.cold_cache_on({"HOUSE_FLASHHEAD_COLD_CACHE": "1"}) is True
    for off in ("0", "false", "no", "off", "OFF"):
        assert S.cold_cache_on({"HOUSE_FLASHHEAD_COLD_CACHE": off}) is False


def test_prepare_compile_cache_sets_persistent_dir_and_respects_kill(tmp_path):
    cfg_dir = tmp_path / "flashhead"
    cfg_dir.mkdir()
    cfg = {"config_file": str(cfg_dir / "service.json"), "work_dir": str(tmp_path / "work")}
    env = {}
    out = S.prepare_compile_cache(cfg, env)
    assert out["enabled"] is True
    want_dir = str(S.compile_cache_dir(cfg))
    assert Path(want_dir).name.startswith("inductor-cache-torch")
    assert env["TORCHINDUCTOR_CACHE_DIR"] == want_dir
    assert Path(want_dir).is_dir()
    assert env["TORCHINDUCTOR_FX_GRAPH_CACHE"] == "1"
    assert env["TORCHINDUCTOR_AUTOGRAD_CACHE"] == "1"
    # Existing caller override is preserved
    env2 = {"TORCHINDUCTOR_CACHE_DIR": str(tmp_path / "custom")}
    S.prepare_compile_cache(cfg, env2)
    assert env2["TORCHINDUCTOR_CACHE_DIR"] == str(tmp_path / "custom")
    # Kill switch leaves env untouched
    env3 = {"HOUSE_FLASHHEAD_COLD_CACHE": "0"}
    assert S.prepare_compile_cache(cfg, env3) == {"enabled": False}
    assert "TORCHINDUCTOR_CACHE_DIR" not in env3


def test_mx_tensor_stable_hash_is_deterministic_and_sensitive():
    class FakeInner:
        def __init__(self, shape, dtype):
            self.shape, self.dtype = shape, dtype
            self.device = SimpleNamespace(type="cuda")

        def stride(self):
            return (shape_s := (self.shape[-1], 1)) if len(self.shape) == 2 else (1,)

    class FakeMX:
        def __init__(self, shape, block_size=32, dtype="bfloat16"):
            self.shape, self.dtype, self.block_size = shape, dtype, block_size
            self.elem_dtype = "float8_e4m3fn"
            self._data = FakeInner(shape, "uint8")
            self._scale = FakeInner((shape[0], shape[1] // block_size), "uint8")

        def stride(self):
            return (self.shape[1], 1)

    a = FakeMX((1536, 6144), 32)
    b = FakeMX((1536, 6144), 32)
    c = FakeMX((6144, 1536), 32)
    d = FakeMX((1536, 6144), 16)
    assert S._mx_tensor_stable_hash(a) == S._mx_tensor_stable_hash(b)
    assert S._mx_tensor_stable_hash(a) != S._mx_tensor_stable_hash(c)
    assert S._mx_tensor_stable_hash(a) != S._mx_tensor_stable_hash(d)


def test_prepare_anchors_skips_recrop_when_unchanged_and_rebuilds_on_change(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_COLD_CACHE", raising=False)
    lib, box = _make_lib(tmp_path)
    cfg = {"size": 32, "work_dir": str(tmp_path / "work")}
    folder, names = S.prepare_anchors(cfg, box)
    assert names == ["base", "smile"]
    p_smile = Path(folder) / "smile.png"
    # Pin an older mtime to prove second call skips rewriting
    os.utime(p_smile, (1_700_000_000, 1_700_000_000))
    m0 = p_smile.stat().st_mtime_ns
    folder2, names2 = S.prepare_anchors(cfg, box)
    assert folder2 == folder and names2 == names
    assert p_smile.stat().st_mtime_ns == m0  # untouched (skipped!)

    # Changing size forces rebuild
    folder3, names3 = S.prepare_anchors({"size": 48, "work_dir": str(tmp_path / "work")}, box)
    assert names3 == ["base", "smile"]
    assert cv2.imread(str(Path(folder3) / "smile.png")).shape[:2] == (48, 48)
    assert p_smile.stat().st_mtime_ns != m0

    # Changing source file content forces rebuild
    cv2.imwrite(str(lib / "smile.png"), np.full((90, 160, 3), 123, np.uint8))
    S.prepare_anchors({"size": 48, "work_dir": str(tmp_path / "work")}, box)
    assert int(cv2.imread(str(p_smile))[0, 0, 0]) == 123


class _FakeTensor:
    def __init__(self, arr: np.ndarray, device: str = "cpu", dtype: str = "bf16"):
        self.arr, self.device, self.dtype = np.array(arr, dtype=np.float32), device, dtype

    def detach(self):
        return self

    def cpu(self):
        return _FakeTensor(self.arr, "cpu", self.dtype)

    def to(self, device, dtype=None):
        return _FakeTensor(self.arr, str(device), str(dtype or self.dtype))

    def clone(self):
        return _FakeTensor(self.arr, self.device, self.dtype)

    def __getitem__(self, idx):
        return _FakeTensor(self.arr[idx], self.device, self.dtype)


class _FakeTorch:
    __version__ = "2.14.1+fake"

    class Generator:
        def __init__(self, device="cpu"):
            self.device, self.seed = device, None

        def manual_seed(self, s):
            self.seed = s
            return self

    @staticmethod
    def tensor(vals, device="cpu"):
        return _FakeTensor(np.array(vals, dtype=np.float32), device=str(device))

    loads: list = []

    @staticmethod
    def save(obj, path):
        # a flat dict of plain tensors only (the service keeps its key and names in a json side file)
        assert all(isinstance(k, str) and isinstance(v, _FakeTensor) for k, v in obj.items()), "plain tensors only"
        enc = {k: {"a": v.arr.tolist(), "dtype": v.dtype} for k, v in obj.items()}
        Path(path).write_text(json.dumps(enc), encoding="utf-8")

    @staticmethod
    def load(path, map_location="cpu", weights_only=False):
        _FakeTorch.loads.append(weights_only)
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return {k: _FakeTensor(np.array(v["a"]), "cpu", v["dtype"]) for k, v in raw.items()}


class _FakePipeline:
    def __init__(self):
        self.device = "cuda"
        self.param_dtype = "bf16"
        self.config = SimpleNamespace(vae_stride=(4, 8, 8))
        self.num_timesteps = 1000
        self.use_timestep_transform = False
        self.person_name = None
        self.cond_image_dict = {}
        self.cond_image_tensor_dict = {}
        self.ref_img_latent_dict = {}

    def reset_person_name(self, name=None):
        if name is not None and name in self.cond_image_dict:
            self.person_name = name
        self.original_color_reference = self.cond_image_tensor_dict[self.person_name]
        self.ref_img_latent = self.ref_img_latent_dict[self.person_name]
        self.latent_motion_frames = self.ref_img_latent[:, :1].clone()


def test_anchor_latents_cache_roundtrip_invalidation_and_corrupt_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_COLD_CACHE", raising=False)
    lib, box = _make_lib(tmp_path)
    cfg_dir = tmp_path / "fh"
    cfg_dir.mkdir()
    cfg = {
        "config_file": str(cfg_dir / "service.json"),
        "work_dir": str(tmp_path / "work"),
        "library": str(lib),
        "ckpt_dir": "/fake/ckpt",
        "model_type": "pro",
        "size": 32,
        "seed": 42,
    }
    ip = {"height": 32, "width": 32, "frame_num": 33, "motion_frames_num": 5, "sample_steps": 4,
          "sample_shift": 5.0, "color_correction_strength": 0.0}
    folder, anchors = S.prepare_anchors(cfg, box)

    calls = []

    def fake_get_base(p, cond_image_path_or_dir, base_seed, use_face_crop):
        calls.append(cond_image_path_or_dir)
        p.cond_image_dict = {n: object() for n in anchors}
        p.cond_image_tensor_dict = {n: _FakeTensor(np.full((2, 2), idx + 1.0), "cuda") for idx, n in enumerate(anchors)}
        p.ref_img_latent_dict = {n: _FakeTensor(np.full((2, 2), idx + 10.0), "cuda", "fp32") for idx, n in enumerate(anchors)}
        p.reset_person_name(anchors[0])

    # 1. Cold call: miss -> encodes & saves
    p1 = _FakePipeline()
    assert S.load_or_encode_anchors(p1, cfg, ip, folder, anchors, _FakeTorch, fake_get_base) is False
    assert len(calls) == 1
    assert S.anchor_latents_path(cfg).is_file()

    # 2. Warm call: hit -> zero get_base_data calls, tensors loaded on cuda
    p2 = _FakePipeline()
    assert S.load_or_encode_anchors(p2, cfg, ip, folder, anchors, _FakeTorch, fake_get_base) is True
    assert len(calls) == 1
    assert p2.person_name == "base"
    assert _FakeTorch.loads and all(w is True for w in _FakeTorch.loads)   # weights_only=True always
    assert p2.ref_img_latent_dict["smile"].dtype == "fp32"                 # the dtype it was computed in, not recast
    assert p2.ref_img_latent_dict["smile"].device == "cuda"
    assert float(p2.ref_img_latent_dict["smile"].arr[0, 0]) == 11.0

    # 3. Changing an anchor PNG invalidates the cache
    cv2.imwrite(str(Path(folder) / "smile.png"), np.full((32, 32, 3), 77, np.uint8))
    p3 = _FakePipeline()
    assert S.load_or_encode_anchors(p3, cfg, ip, folder, anchors, _FakeTorch, fake_get_base) is False
    assert len(calls) == 2

    # 4. Corrupt cache file falls back cleanly without crashing
    S.anchor_latents_path(cfg).write_text("not valid json {{{", encoding="utf-8")
    p4 = _FakePipeline()
    assert S.load_or_encode_anchors(p4, cfg, ip, folder, anchors, _FakeTorch, fake_get_base) is False
    assert len(calls) == 3

    # 5. Kill switch bypasses cache
    monkeypatch.setenv("HOUSE_FLASHHEAD_COLD_CACHE", "0")
    p5 = _FakePipeline()
    assert S.load_or_encode_anchors(p5, cfg, ip, folder, anchors, _FakeTorch, fake_get_base) is False
    assert len(calls) == 4


def _cfg_for_latents(tmp_path):
    lib, box = _make_lib(tmp_path)
    cfg_dir = tmp_path / "fh"
    cfg_dir.mkdir()
    ck = tmp_path / "ckpt"
    ck.mkdir()
    (ck / "Wan2.1_VAE.pth").write_bytes(b"vae-one")
    cfg = {"config_file": str(cfg_dir / "service.json"), "work_dir": str(tmp_path / "work"), "library": str(lib),
           "ckpt_dir": str(ck), "model_type": "pro", "size": 32, "seed": 42}
    ip = {"height": 32, "width": 32, "frame_num": 33, "motion_frames_num": 5, "sample_steps": 4,
          "sample_shift": 5.0, "color_correction_strength": 0.0}
    folder, anchors = S.prepare_anchors(cfg, box)
    return cfg, ip, folder, anchors, box


def _fake_base(calls, anchors):
    def f(p, cond_image_path_or_dir, base_seed, use_face_crop):
        calls.append(use_face_crop)
        p.cond_image_dict = {n: object() for n in anchors}
        p.cond_image_tensor_dict = {n: _FakeTensor(np.full((2, 2), 1.0), "cuda") for n in anchors}
        p.ref_img_latent_dict = {n: _FakeTensor(np.full((2, 2), 2.0), "cuda") for n in anchors}
        p.reset_person_name(anchors[0])
    return f


def test_two_switches_and_the_old_one_kills_both():
    assert S.cold_cache_latents_on({}) is True and S.cold_cache_compile_on({}) is True
    assert S.cold_cache_latents_on({"HOUSE_FLASHHEAD_COLD_CACHE_LATENTS": "0"}) is False
    assert S.cold_cache_compile_on({"HOUSE_FLASHHEAD_COLD_CACHE_LATENTS": "0"}) is True
    assert S.cold_cache_compile_on({"HOUSE_FLASHHEAD_COLD_CACHE_COMPILE": "0"}) is False
    assert S.cold_cache_latents_on({"HOUSE_FLASHHEAD_COLD_CACHE_COMPILE": "0"}) is True
    off = {"HOUSE_FLASHHEAD_COLD_CACHE": "0"}
    assert S.cold_cache_latents_on(off) is False and S.cold_cache_compile_on(off) is False


def test_compile_switch_off_leaves_env_alone_but_latents_still_cached(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_COLD_CACHE", raising=False)
    cfg, ip, folder, anchors, _box = _cfg_for_latents(tmp_path)
    env = {"HOUSE_FLASHHEAD_COLD_CACHE_COMPILE": "0"}
    assert S.prepare_compile_cache(cfg, env) == {"enabled": False}
    assert "TORCHINDUCTOR_CACHE_DIR" not in env
    monkeypatch.setenv("HOUSE_FLASHHEAD_COLD_CACHE_COMPILE", "0")
    calls = []
    fb = _fake_base(calls, anchors)
    assert S.load_or_encode_anchors(_FakePipeline(), cfg, ip, folder, anchors, _FakeTorch, fb) is False
    assert S.load_or_encode_anchors(_FakePipeline(), cfg, ip, folder, anchors, _FakeTorch, fb) is True
    assert len(calls) == 1


def test_latents_switch_off_never_reads_or_writes_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_COLD_CACHE_LATENTS", "0")
    cfg, ip, folder, anchors, _box = _cfg_for_latents(tmp_path)
    calls = []
    fb = _fake_base(calls, anchors)
    assert S.load_or_encode_anchors(_FakePipeline(), cfg, ip, folder, anchors, _FakeTorch, fb) is False
    assert S.load_or_encode_anchors(_FakePipeline(), cfg, ip, folder, anchors, _FakeTorch, fb) is False
    assert len(calls) == 2 and not S.anchor_latents_path(cfg).exists()


def test_latents_file_is_plain_tensors_with_a_json_side_file(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_COLD_CACHE", raising=False)
    monkeypatch.delenv("HOUSE_FLASHHEAD_COLD_CACHE_LATENTS", raising=False)
    cfg, ip, folder, anchors, _box = _cfg_for_latents(tmp_path)
    S.load_or_encode_anchors(_FakePipeline(), cfg, ip, folder, anchors, _FakeTorch, _fake_base([], anchors))
    side = json.loads(S.anchor_latents_meta_path(cfg).read_text(encoding="utf-8"))
    assert side["names"] == anchors and len(side["key"]) == 64


def test_key_covers_the_vae_file_the_face_crop_flag_and_torchao(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_COLD_CACHE", raising=False)
    cfg, ip, folder, anchors, _box = _cfg_for_latents(tmp_path)
    k0 = S.anchor_latents_key(cfg, ip, folder, anchors, "t")
    assert k0 == S.anchor_latents_key(cfg, ip, folder, anchors, "t")
    (Path(cfg["ckpt_dir"]) / "Wan2.1_VAE.pth").write_bytes(b"vae-two-longer")      # a swapped VAE file
    k1 = S.anchor_latents_key(cfg, ip, folder, anchors, "t")
    assert k1 != k0
    monkeypatch.setattr(S, "USE_FACE_CROP", True)
    assert S.anchor_latents_key(cfg, ip, folder, anchors, "t") != k1
    monkeypatch.setattr(S, "USE_FACE_CROP", False)
    monkeypatch.setattr(S, "_pkg_version", lambda n: "9.9" if n == "torchao" else "1")
    assert S.anchor_latents_key(cfg, ip, folder, anchors, "t") != k1


def test_compile_cache_folder_names_the_versions_and_older_ones_are_pruned(tmp_path, monkeypatch):
    base = tmp_path / "fh"
    base.mkdir()
    cfg = {"config_file": str(base / "service.json")}
    monkeypatch.setattr(S, "_pkg_version", lambda n: {"torch": "2.14", "torchao": "0.20"}[n])
    a = S.compile_cache_dir(cfg)
    monkeypatch.setattr(S, "_pkg_version", lambda n: {"torch": "2.15", "torchao": "0.20"}[n])
    b = S.compile_cache_dir(cfg)
    assert a != b and "2.14" in a.name and "torchao" not in a.name and "ao0.20" in a.name
    a.mkdir()
    (a / "old.bin").write_bytes(b"x" * 10)
    b.mkdir()
    env = {}
    S.prepare_compile_cache(cfg, env)
    assert env["TORCHINDUCTOR_CACHE_DIR"] == str(b) and not a.exists()


def test_compile_cache_is_trimmed_to_its_bound_oldest_first(tmp_path):
    d = tmp_path / "inductor-cache-x"
    d.mkdir()
    for i in range(5):
        f = d / ("f%d" % i)
        f.write_bytes(b"x" * 100)
        os.utime(f, (1_700_000_000 + i, 1_700_000_000 + i))
    out = S.prune_compile_cache(d, max_bytes=250)
    left = sorted(p.name for p in d.iterdir())
    assert left == ["f3", "f4"] and out["removed_files"] == 3
