"""Static-graph WanVAE full decoder/encoder, shape-guarded fallback wrapper, pixel-exact GPU BGR export,
and NumPy float32 audio ring buffer for scripts/flashhead-service.py.

Apache-2.0. Pure helper module with no service or external-path dependencies.
"""
from __future__ import annotations

from typing import Callable

import numpy as np


class AudioRingBuffer:
    """Fixed-capacity float32 NumPy ring buffer matching deque([0.0] * cap, maxlen=cap) bit-for-bit."""

    def __init__(self, capacity: int) -> None:
        self.capacity = int(capacity)
        self._buf = np.zeros(self.capacity, dtype=np.float32)

    def extend(self, samples: np.ndarray) -> None:
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        n = int(arr.size)
        if n <= 0:
            return
        if n >= self.capacity:
            self._buf[:] = arr[-self.capacity :]
            return
        self._buf[:-n] = self._buf[n:]
        self._buf[-n:] = arr

    def array(self) -> np.ndarray:
        return self._buf

    def reset(self) -> None:
        self._buf.fill(0.0)

    def snapshot(self) -> np.ndarray:
        return self._buf.copy()

    def restore(self, state: np.ndarray) -> None:
        arr = np.asarray(state, dtype=np.float32).reshape(-1)
        if arr.size == self.capacity:
            self._buf[:] = arr
        else:
            self.reset()
            self.extend(arr)


def export_u8_bgr(sample_m1_1, slice_len: int):
    """Convert [C, T, H, W] in [-1, 1] (T >= slice_len, e.g. 33 or 28) to contiguous [slice_len, H, W, 3] uint8 BGR.

    Pixel-exact to (((sample.float() + 1.0) / 2.0).permute(1, 2, 3, 0).clip(0.0, 1.0) * 255.0)[-slice_len:]
    followed by .astype(uint8) and RGB->BGR flip, while transferring 4x less data over PCIe and avoiding
    NumPy's slow negative-stride copy on CPU.
    """
    import torch  # noqa: PLC0415

    s = sample_m1_1[:, -int(slice_len) :, :, :]
    u8_rgb = (((s.to(torch.float32) + 1.0) / 2.0).permute(1, 2, 3, 0).clamp(0.0, 1.0) * 255.0).to(torch.uint8)
    return u8_rgb.flip(-1).contiguous()


def _conv3d_native_spatial(conv, x, pad_t: int = 0):
    import torch.nn.functional as F  # noqa: PLC0415

    p = conv._padding
    pw, ph = p[0], p[2]
    if pad_t > 0:
        x = F.pad(x, (0, 0, 0, 0, pad_t, 0))
    return F.conv3d(x, conv.weight, conv.bias, conv.stride, (0, ph, pw), conv.dilation, conv.groups)


def _causal_conv3d_full(conv, x, native_spatial: bool = True):
    import torch.nn.functional as F  # noqa: PLC0415

    p = conv._padding
    pad_t = p[4]
    if native_spatial:
        return _conv3d_native_spatial(conv, x, pad_t=pad_t)
    if any(p):
        x = F.pad(x, p)
    return F.conv3d(x, conv.weight, conv.bias, conv.stride, (0, 0, 0), conv.dilation, conv.groups)


def _causal_conv3d_cached(conv, x, cache_x, native_spatial: bool = True):
    import torch  # noqa: PLC0415
    import torch.nn.functional as F  # noqa: PLC0415

    p = conv._padding
    pad_t = p[4]
    next_cache = x[:, :, -2:, :, :]
    if cache_x is not None and pad_t > 0:
        x_in = torch.cat([cache_x, x], dim=2)
        rem_pad = pad_t - cache_x.shape[2]
    else:
        x_in = x
        rem_pad = pad_t
    if native_spatial:
        out = _conv3d_native_spatial(conv, x_in, pad_t=rem_pad)
    else:
        padding = [p[0], p[1], p[2], p[3], rem_pad, 0]
        if any(padding):
            x_in = F.pad(x_in, padding)
        out = F.conv3d(x_in, conv.weight, conv.bias, conv.stride, (0, 0, 0), conv.dilation, conv.groups)
    return out, next_cache


def _apply_2d_over_time(mod, x):
    """Apply a 2D spatial module over (B, C, T, H, W) with a zero-copy view when B == 1 & channels_last_3d."""
    b, c, t, h, w = x.shape
    if b == 1:
        x2d = x.transpose(1, 2).squeeze(0)
        y2d = mod(x2d)
        return y2d.unsqueeze(0).transpose(1, 2)
    x2d = x.transpose(1, 2).reshape(b * t, c, h, w)
    y2d = mod(x2d)
    _, co, ho, wo = y2d.shape
    return y2d.reshape(b, t, co, ho, wo).transpose(1, 2)


def _attention_block_fast(attn, x):
    import torch.nn.functional as F  # noqa: PLC0415

    b, c, t, h, w = x.shape
    x2d = x.transpose(1, 2).squeeze(0) if b == 1 else x.transpose(1, 2).reshape(b * t, c, h, w)
    y = attn.norm(x2d)
    qkv = attn.to_qkv(y).reshape(b * t, 1, c * 3, h * w).permute(0, 1, 3, 2).contiguous()
    q, k, v = qkv.chunk(3, dim=-1)
    y = F.scaled_dot_product_attention(q, k, v)
    y = y.squeeze(1).permute(0, 2, 1).reshape(b * t, c, h, w)
    y = attn.proj(y)
    y5d = y.unsqueeze(0).transpose(1, 2) if b == 1 else y.reshape(b, t, c, h, w).transpose(1, 2)
    return y5d + x


def _resblock_full(blk, x, native_spatial: bool = True):
    import torch.nn as nn  # noqa: PLC0415

    h = blk.shortcut(x) if isinstance(blk.shortcut, nn.Identity) else _causal_conv3d_full(blk.shortcut, x, native_spatial)
    r = blk.residual
    y = r[1](r[0](x))
    y = _causal_conv3d_full(r[2], y, native_spatial)
    y = r[5](r[4](r[3](y)))
    y = _causal_conv3d_full(r[6], y, native_spatial)
    return y + h


def _resblock_cached(blk, x, c0, c1, native_spatial: bool = True):
    import torch.nn as nn  # noqa: PLC0415

    h = blk.shortcut(x) if isinstance(blk.shortcut, nn.Identity) else _causal_conv3d_full(blk.shortcut, x, native_spatial)
    r = blk.residual
    y = r[1](r[0](x))
    y, nc0 = _causal_conv3d_cached(r[2], y, c0, native_spatial)
    y = r[5](r[4](r[3](y)))
    y, nc1 = _causal_conv3d_cached(r[6], y, c1, native_spatial)
    return y + h, nc0, nc1


def _resample_full(res, x, native_spatial: bool = True):
    import torch  # noqa: PLC0415

    b, c, t, h, w = x.shape
    if res.mode == "upsample3d":
        x0 = x[:, :, :1, :, :]
        if t > 1:
            xr = _causal_conv3d_full(res.time_conv, x[:, :, 1:, :, :], native_spatial)
            tr = xr.shape[2]
            xr = xr.reshape(b, 2, c, tr, h, w).permute(0, 2, 3, 1, 4, 5).reshape(b, c, tr * 2, h, w)
            x = torch.cat([x0, xr], dim=2)
        else:
            x = x0
    x = _apply_2d_over_time(res.resample, x)
    if res.mode == "downsample3d":
        x0 = x[:, :, :1, :, :]
        if x.shape[2] > 1:
            xr = _causal_conv3d_full(res.time_conv, x, native_spatial)
            x = torch.cat([x0, xr], dim=2)
        else:
            x = x0
    return x


def _make_fast_wan_classes():
    import torch  # noqa: PLC0415
    import torch.nn as nn  # noqa: PLC0415
    import torch.nn.functional as F  # noqa: PLC0415

    class _FastWanDecoder(nn.Module):
        """Static-graph hybrid_4chunk WanVAE decoder with native spatial padding, channels_last_3d,
        and bit-exact head slicing (skipping discarded lead-in frames 0..4 in decoder.head).
        """

        def __init__(
            self,
            wan_vae,
            mode: str = "hybrid_4chunk",
            native_spatial: bool = True,
            skip_head_frames: int = 5,
            channels_last_3d: bool = True,
        ) -> None:
            super().__init__()
            assert mode in ("full", "hybrid_2chunk", "hybrid_4chunk")
            self.mode = mode
            self.native_spatial = native_spatial
            self.skip_head_frames = int(skip_head_frames)
            self.channels_last_3d = bool(channels_last_3d)

            m = wan_vae.model
            self.z_dim = m.z_dim
            self.conv2 = m.conv2
            self.decoder = m.decoder
            self.register_buffer("scale_mean", wan_vae.scale[0].view(1, m.z_dim, 1, 1, 1))
            self.register_buffer("scale_std", (1.0 / wan_vae.scale[1]).view(1, m.z_dim, 1, 1, 1))

            ups = list(self.decoder.upsamples)
            if len(ups) != 15:
                raise ValueError(f"Expected 15 modules in WanVAE Decoder3d.upsamples, got {len(ups)}")
            self.stage0 = nn.ModuleList(ups[0:4])
            self.stage1 = nn.ModuleList(ups[4:8])
            self.stage2 = nn.ModuleList(ups[8:12])
            self.stage3 = nn.ModuleList(ups[12:15])

            if self.channels_last_3d:
                for mod in self.modules():
                    if isinstance(mod, nn.Conv3d):
                        mod.weight.data = mod.weight.data.to(memory_format=torch.channels_last_3d)
                    elif isinstance(mod, nn.Conv2d):
                        mod.weight.data = mod.weight.data.to(memory_format=torch.channels_last)

        def _run_stage2_3_head_chunk(self, x, caches, is_first: bool):
            ns = self.native_spatial
            new_caches = []
            ci = 0
            for blk in self.stage2[:3]:
                x, nc0, nc1 = _resblock_cached(blk, x, caches[ci], caches[ci + 1], ns)
                new_caches.append(nc0)
                new_caches.append(nc1)
                ci += 2
            x = _apply_2d_over_time(self.stage2[3].resample, x)
            for blk in self.stage3:
                x, nc0, nc1 = _resblock_cached(blk, x, caches[ci], caches[ci + 1], ns)
                new_caches.append(nc0)
                new_caches.append(nc1)
                ci += 2
            h = self.decoder.head
            skip = self.skip_head_frames
            y = h[1](h[0](x))
            if is_first and skip >= 2:
                new_caches.append(y[:, :, -2:, :, :])
                y_slice = y[:, :, skip - 2 :, :, :]
                if ns:
                    out = _conv3d_native_spatial(h[2], y_slice, pad_t=0)
                else:
                    p = h[2]._padding
                    out = F.conv3d(
                        F.pad(y_slice, (p[0], p[1], p[2], p[3], 0, 0)),
                        h[2].weight, h[2].bias, h[2].stride, (0, 0, 0), h[2].dilation, h[2].groups,
                    )
            else:
                out, nc_h = _causal_conv3d_cached(h[2], y, caches[ci], ns)
                new_caches.append(nc_h)
                if is_first and skip > 0:
                    out = out[:, :, skip:, :, :]
            return out, new_caches

        def _run_head_full(self, x):
            h = self.decoder.head
            skip = self.skip_head_frames
            if skip >= 2:
                x = x[:, :, skip - 2 :, :, :]
                x = h[1](h[0](x))
                if self.native_spatial:
                    return _conv3d_native_spatial(h[2], x, pad_t=0)
                p = h[2]._padding
                return F.conv3d(
                    F.pad(x, (p[0], p[1], p[2], p[3], 0, 0)),
                    h[2].weight, h[2].bias, h[2].stride, (0, 0, 0), h[2].dilation, h[2].groups,
                )
            x = h[1](h[0](x))
            out = _causal_conv3d_full(h[2], x, self.native_spatial)
            return out[:, :, skip:, :, :] if skip > 0 else out

        def forward(self, zs):
            ns = self.native_spatial
            z = zs.unsqueeze(0) * self.scale_std + self.scale_mean
            if self.channels_last_3d:
                z = z.to(memory_format=torch.channels_last_3d)
            x = _causal_conv3d_full(self.conv2, z, ns)
            x = _causal_conv3d_full(self.decoder.conv1, x, ns)

            x = _resblock_full(self.decoder.middle[0], x, ns)
            x = _attention_block_fast(self.decoder.middle[1], x)
            x = _resblock_full(self.decoder.middle[2], x, ns)

            for layer in self.stage0[:3]:
                x = _resblock_full(layer, x, ns)
            x = _resample_full(self.stage0[3], x, ns)

            for layer in self.stage1[:3]:
                x = _resblock_full(layer, x, ns)
            x = _resample_full(self.stage1[3], x, ns)

            t_tot = x.shape[2]
            if self.mode == "hybrid_4chunk" and t_tot == 33:
                o1, c = self._run_stage2_3_head_chunk(x[:, :, 0:9, :, :], [None] * 13, is_first=True)
                o2, c = self._run_stage2_3_head_chunk(x[:, :, 9:17, :, :], c, is_first=False)
                o3, c = self._run_stage2_3_head_chunk(x[:, :, 17:25, :, :], c, is_first=False)
                o4, _ = self._run_stage2_3_head_chunk(x[:, :, 25:33, :, :], c, is_first=False)
                return torch.cat([o1, o2, o3, o4], dim=2).clamp(-1.0, 1.0)

            if self.mode == "hybrid_2chunk" and t_tot > 17:
                o1, c = self._run_stage2_3_head_chunk(x[:, :, :17, :, :], [None] * 13, is_first=True)
                o2, _ = self._run_stage2_3_head_chunk(x[:, :, 17:, :, :], c, is_first=False)
                return torch.cat([o1, o2], dim=2).clamp(-1.0, 1.0)

            for layer in self.stage2[:3]:
                x = _resblock_full(layer, x, ns)
            x = _apply_2d_over_time(self.stage2[3].resample, x)
            for layer in self.stage3:
                x = _resblock_full(layer, x, ns)
            return self._run_head_full(x).clamp(-1.0, 1.0)

    class _FastWanEncoder(nn.Module):
        """Static-graph full-tensor WanVAE encoder for motion frames (T = 5)."""

        def __init__(self, wan_vae, native_spatial: bool = True, channels_last_3d: bool = True) -> None:
            super().__init__()
            self.native_spatial = bool(native_spatial)
            self.channels_last_3d = bool(channels_last_3d)
            m = wan_vae.model
            self.z_dim = m.z_dim
            self.encoder = m.encoder
            self.conv1 = m.conv1
            self.register_buffer("scale_mean", wan_vae.scale[0].view(1, m.z_dim, 1, 1, 1))
            self.register_buffer("scale_inv_std", wan_vae.scale[1].view(1, m.z_dim, 1, 1, 1))
            if self.channels_last_3d:
                for mod in self.modules():
                    if isinstance(mod, nn.Conv3d):
                        mod.weight.data = mod.weight.data.to(memory_format=torch.channels_last_3d)
                    elif isinstance(mod, nn.Conv2d):
                        mod.weight.data = mod.weight.data.to(memory_format=torch.channels_last)

        def forward(self, video):
            ns = self.native_spatial
            x = video.to(memory_format=torch.channels_last_3d) if self.channels_last_3d else video
            x = _causal_conv3d_full(self.encoder.conv1, x, ns)
            for layer in self.encoder.downsamples:
                if hasattr(layer, "residual"):
                    x = _resblock_full(layer, x, ns)
                elif hasattr(layer, "mode"):
                    x = _resample_full(layer, x, ns)
                else:
                    x = _attention_block_fast(layer, x)
            x = _resblock_full(self.encoder.middle[0], x, ns)
            x = _attention_block_fast(self.encoder.middle[1], x)
            x = _resblock_full(self.encoder.middle[2], x, ns)
            h = self.encoder.head
            x = h[1](h[0](x))
            x = _causal_conv3d_full(h[2], x, ns)
            mu, _ = _causal_conv3d_full(self.conv1, x, ns).chunk(2, dim=1)
            mu = (mu - self.scale_mean) * self.scale_inv_std
            return mu.squeeze(0)

    return _FastWanDecoder, _FastWanEncoder


def FastWanDecoder(*args, **kwargs):
    cls, _ = _make_fast_wan_classes()
    return cls(*args, **kwargs)


def FastWanEncoder(*args, **kwargs):
    _, cls = _make_fast_wan_classes()
    return cls(*args, **kwargs)


class GuardedFastVAE:
    """Shape-guarded + error-safe wrapper around compiled FastWanDecoder & FastWanEncoder.

    Guarantees:
      1. Non-fast temporal lengths (e.g. K=3 mixed lead-in, T=33 anchor still encode) route directly to stock
         without ever invoking torch.compile on extra shapes.
      2. After freeze() (called once startup warm finishes, before /health reports ready), ANY unseen shape
         routes directly to the eager stock path and logs one fallback row -> zero mid-line compilation.
      3. Any runtime exception in the fast path falls back to stock for that chunk with one log row and zero
         dropped chunk.
    """

    def __init__(
        self,
        fast_dec_fn: Callable,
        stock_dec_fn: Callable,
        fast_enc_fn: Callable,
        stock_enc_fn: Callable,
        expected_decode_t: int = 9,
        expected_encode_t: int = 5,
        on_fallback: Callable | None = None,
    ) -> None:
        self._fast_dec = fast_dec_fn
        self._stock_dec = stock_dec_fn
        self._fast_enc = fast_enc_fn
        self._stock_enc = stock_enc_fn
        self.expected_decode_t = int(expected_decode_t)
        self.expected_encode_t = int(expected_encode_t)
        self._on_fallback = on_fallback
        self.frozen = False
        self.warm_dec_shapes: set[tuple[int, ...]] = set()
        self.warm_enc_shapes: set[tuple[int, ...]] = set()

    def freeze(self) -> None:
        self.frozen = True

    def _emit_fallback(self, op: str, shape: tuple[int, ...], why: str) -> None:
        if callable(self._on_fallback):
            self._on_fallback(op=op, shape=list(shape), why=why)

    def decode(self, z):
        shape = tuple(int(d) for d in z.shape)
        # Non-full temporal length (e.g. K=3 mixed lead-in): eager stock directly, never compile extra T
        if len(shape) < 2 or shape[1] != self.expected_decode_t:
            return self._stock_dec(z)
        if self.frozen and shape not in self.warm_dec_shapes:
            self._emit_fallback("decode", shape, "shape not warmed at start; using stock decoder")
            return self._stock_dec(z)
        try:
            out = self._fast_dec(z)
            if not self.frozen:
                self.warm_dec_shapes.add(shape)
            return out
        except Exception as e:  # noqa: BLE001 - Ruling 5: any error falls back to stock for this chunk
            self._emit_fallback("decode", shape, "%s: %s" % (type(e).__name__, str(e)[:160]))
            return self._stock_dec(z)

    def encode(self, video):
        shape = tuple(int(d) for d in video.shape)
        # Non-motion temporal length (e.g. T=33 anchor still encode): eager stock directly, never compile extra T
        if len(shape) < 3 or shape[2] != self.expected_encode_t:
            return self._stock_enc(video)
        if self.frozen and shape not in self.warm_enc_shapes:
            self._emit_fallback("encode", shape, "shape not warmed at start; using stock encoder")
            return self._stock_enc(video)
        try:
            out = self._fast_enc(video)
            if not self.frozen:
                self.warm_enc_shapes.add(shape)
            return out
        except Exception as e:  # noqa: BLE001 - Ruling 5: any error falls back to stock for this chunk
            self._emit_fallback("encode", shape, "%s: %s" % (type(e).__name__, str(e)[:160]))
            return self._stock_enc(video)
