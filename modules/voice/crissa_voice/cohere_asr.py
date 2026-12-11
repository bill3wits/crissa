"""The ear's engine: Cohere Transcribe 2.0 nano, as ONNX, on the CPU (build 28, plan A12).

The model is Cohere Labs' (Apache-2.0); this folder's files are a third party's ONNX conversion of it (see
asr_setup.py for the pinned list, the licence and the author). Everything here is the kit's own code: a NumPy front end
(no torch), three ONNX sessions (encoder, cache_init, decoder), greedy decoding, a cut of long audio at quiet places.
Nothing that came with the model is run or imported: its files are data, checked by size and sha256 before use.

    eng = CohereAsr(folder, threads=4)
    text = eng.transcribe_pcm(int16_mono_bytes, sample_rate, probe=False)

The model text is returned as the model wrote it: no casing or punctuation is edited here.
Needs onnxruntime (MatMulNBits, in 1.18), numpy and tokenizers, all in the ASR env's lock; scipy and soxr are used for
resampling when present (they are in the lock too), else a plain fallback.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np

ENGINE_NAME = "cohere-transcribe-2.0-nano"
SR = 16000
PROBE_TOKENS = 24                  # a barge look's token cap (the service reads CRISSA_ASR_PROBE_TOKENS)
MAX_AUDIO_S = 30.0                 # the service's existing cap on what one request may hear (kept as it was)
GRAPHS = ("encoder/model.onnx", "cache_init/model.onnx", "decoder/model.onnx")


def _env_mode(env=None) -> str:
    e = os.environ if env is None else env
    m = str(e.get("CRISSA_ASR_MODE", "clean") or "clean").strip().lower()
    return m if m in ("clean", "verbatim") else "clean"


def kit_language_code(home=None) -> str:
    """The language Init found for this kit (voice-tier.json facts.language.code), "" when none is recorded."""
    try:
        base = Path(home) if home else Path(os.environ.get("CRISSA_HOME") or (Path.home() / ".crissa"))
        rec = json.loads((base / "voice-tier.json").read_text(encoding="utf-8"))
        return str((((rec.get("facts") or {}).get("language") or {}).get("code")) or "").strip().lower()
    except (OSError, ValueError, AttributeError):
        return ""


def _env_language(env=None) -> str:
    """CRISSA_ASR_LANGUAGE if set, else the kit's language from Init, else English. A language the model has no prompt
    for reads as English in the engine, so a quick listen never comes back in another script."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_ASR_LANGUAGE", "") or "").strip().lower()
    return v or kit_language_code(e.get("CRISSA_HOME") or None) or "en"


def choose_engine(setting, cohere_ok: bool, ark_ok: bool):
    """(engine, why). `setting` is CRISSA_ASR_ENGINE: auto | cohere | ark (anything else reads as auto).
    auto = the new model when its verified files are present, else the old one where its files exist, else None.
    An explicit choice is never swapped for the other."""
    s = str(setting or "auto").strip().lower()
    if s not in ("auto", "cohere", "ark"):
        s = "auto"
    if s == "cohere":
        return ("cohere", "") if cohere_ok else (None, "the new ear's files are not there or did not verify. " + SETUP_HINT)
    if s == "ark":
        return ("ark", "") if ark_ok else (None, "the older ear's files are not on this machine. " + SETUP_HINT)
    if cohere_ok:
        return "cohere", ""
    if ark_ok:
        return "ark", ""
    return None, "speech in is not set up yet. " + SETUP_HINT


SETUP_HINT = "Open Setup and use the speech-in step (it fetches about 284 MB), or run this with --install."


# ---------------------------------------------------------------- audio

def pcm_to_float(pcm: bytes) -> np.ndarray:
    n = len(pcm) // 2
    return np.frombuffer(pcm[: n * 2], dtype="<i2").astype(np.float32) / 32768.0


def resample(x: np.ndarray, sr: int, to: int = SR) -> np.ndarray:
    """Mono float audio at `sr` to `to` Hz. scipy's polyphase filter when there; else block-mean then linear."""
    sr, to = int(sr), int(to)
    x = np.asarray(x, dtype=np.float32)
    if sr == to or sr <= 0 or len(x) == 0:
        return x
    g = math.gcd(sr, to)
    try:
        from scipy.signal import resample_poly
        return resample_poly(x, to // g, sr // g).astype(np.float32)
    except Exception:  # noqa: BLE001 - no scipy: a plain resampler, good enough for speech
        if sr > to:
            k = max(1, int(round(sr / to)))
            m = (len(x) // k) * k
            if k > 1 and m:
                x = x[:m].reshape(-1, k).mean(axis=1).astype(np.float32)
                sr = sr / k
        n_out = int(round(len(x) * to / float(sr)))
        if n_out <= 0:
            return np.zeros(0, np.float32)
        pos = np.arange(n_out) * (sr / float(to))
        return np.interp(pos, np.arange(len(x)), x).astype(np.float32)


# ---------------------------------------------------------------- front end

def features(audio: np.ndarray, tables: np.ndarray, cfg: dict) -> dict:
    """Log-mel features from the model's own tables (frontend.f32: window, then the mel matrix). Dither seeded by the
    length, pre-emphasis, a centred 512-point FFT with zero padding, 128 mel bins, per-utterance mean / variance."""
    wav = np.array(audio, dtype=np.float32, copy=True)
    count = int(wav.shape[0])
    hop, fft, win = int(cfg["hop_size"]), int(cfg["fft_size"]), int(cfg["window_size"])
    valid = count // hop
    if valid < 2:
        raise ValueError("audio must hold at least two feature frames (20 ms)")
    wav += np.float32(cfg["dither"]) * np.random.default_rng(count).standard_normal(count).astype(np.float32)
    wav = np.concatenate([wav[:1], wav[1:] - np.float32(cfg["preemphasis"]) * wav[:-1]])
    pad = fft // 2
    padded = np.pad(wav, (pad, pad), mode="constant")
    n_frames = 1 + (len(padded) - fft) // hop
    st = padded.strides[0]
    frames = np.lib.stride_tricks.as_strided(padded, shape=(n_frames, fft), strides=(st * hop, st)).copy()
    window = np.zeros(fft, np.float32)
    left = (fft - win) // 2
    window[left:left + win] = tables[:win]
    frames *= window[None, :]
    spec = np.fft.rfft(frames, n=fft, axis=1)
    power = (spec.real ** 2 + spec.imag ** 2).T.astype(np.float32)
    mel = tables[win:].reshape(int(cfg["feature_bins"]), -1).astype(np.float32)
    vals = np.log(mel @ power + np.float32(2 ** -24)).T[None, :, :]
    mask = np.arange(vals.shape[1])[None, :] < valid
    masked = vals * mask[:, :, None]
    mean = masked.sum(axis=1, keepdims=True) / valid
    var = (((masked - mean) ** 2) * mask[:, :, None]).sum(axis=1, keepdims=True) / (valid - 1)
    out = ((vals - mean) / (np.sqrt(var) + np.float32(1e-5))) * mask[:, :, None]
    return {"input_features": out.astype(np.float32), "attention_mask": mask}


def chunks(audio: np.ndarray, cfg: dict):
    """Pieces of at most max_chunk_samples, each cut at the quietest window of the last boundary_search_samples."""
    start, maximum, win = 0, int(cfg["max_chunk_samples"]), int(cfg["energy_window_samples"])
    while start < len(audio):
        end = min(start + maximum, len(audio))
        if end < len(audio):
            s0 = max(start, end - int(cfg["boundary_search_samples"]))
            cands = range(s0, end - win, win)
            end = min(cands, key=lambda o: float(np.mean(audio[o:o + win] ** 2)), default=(s0 + end) // 2)
        yield audio[start:end]
        start = end


# ---------------------------------------------------------------- the sessions

def _canon(name: str) -> str:
    return name.removeprefix("input.").removeprefix("output.")


def _run(session, values: dict) -> dict:
    outs = session.run(None, {i.name: values[_canon(i.name)] for i in session.get_inputs()})
    return {_canon(o.name): v for o, v in zip(session.get_outputs(), outs)}


def decode_merged(decoder, cache: dict, mask: np.ndarray, prompt, cfg: dict, max_new: int | None = None) -> list:
    """Greedy decoding on the merged key-value-cache decoder. `max_new` caps the new tokens (the barge look's 24)."""
    values = dict(cache, cross_bias=np.where(mask[:, None, None, :], np.float32(0), np.float32(-1e4)))
    for item in decoder.get_inputs():
        if item.name.startswith("past_key_values."):
            values[item.name] = np.empty((1, int(item.shape[1]), 0, int(item.shape[3])), dtype=np.float32)
    limit = int(cfg["max_length"]) - len(prompt)
    if max_new is not None:
        limit = min(limit, int(max_new))
    tokens, position, out = list(prompt), 0, []
    for _ in range(max(0, limit)):
        values["input_ids"] = np.asarray([tokens], dtype=np.int64)
        values["position_ids"] = np.arange(position, position + len(tokens), dtype=np.int64)[None]
        res = _run(decoder, values)
        tok = int(res["logits"][0, -1].argmax())
        if tok == int(cfg["eos_token_id"]):
            break
        out.append(tok)
        position += len(tokens)
        tokens = [tok]
        for name, v in res.items():
            if name.startswith("present."):
                values["past_key_values." + name.removeprefix("present.")] = v
    return out


def session_options(ort, threads: int, arena: bool):
    """The service's rules: no spinning, one inter-op thread, `threads` intra-op (0 = the runtime's own)."""
    o = ort.SessionOptions()
    o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    if threads and threads > 0:
        o.intra_op_num_threads = int(threads)
        o.inter_op_num_threads = 1
        o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        for k in ("session.intra_op.allow_spinning", "session.inter_op.allow_spinning"):
            try:
                o.add_session_config_entry(k, "0")
            except Exception:  # noqa: BLE001 - an older runtime without the key
                pass
    o.enable_cpu_mem_arena = bool(arena)
    return o


class CohereAsr:
    name = ENGINE_NAME

    def __init__(self, folder, threads: int = 4, mode: str | None = None, language: str | None = None,
                 model: str = "", rev: str = ""):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.folder = Path(folder)
        self.model, self.rev = model, rev
        cfg = json.loads((self.folder / "config.json").read_text(encoding="utf-8"))["onnx_bundle"]
        self.cfg = cfg
        self.mode = mode or _env_mode()
        self.language = language or _env_language()
        if self.language not in cfg["prompts"]:
            self.language = "en"
        self.tables = np.fromfile(self.folder / "frontend.f32", dtype="<f4")
        self.tok = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
        try:
            ort.disable_telemetry_events()
        except Exception:  # noqa: BLE001
            pass
        self.encoder, self.init, self.decoder = [
            ort.InferenceSession(str(self.folder / g), session_options(ort, threads, g.startswith("decoder")),
                                 providers=["CPUExecutionProvider"]) for g in GRAPHS]

    def _chunk_text(self, audio: np.ndarray, max_new: int | None) -> str:
        inp = features(audio, self.tables, self.cfg)
        enc = _run(self.encoder, inp)
        mask = enc["attention_mask"]
        cache = _run(self.init, {"encoder_outputs.last_hidden_state": enc["last_hidden_state"],
                                 "encoder_outputs.attention_mask": mask})
        del enc
        prompt = self.cfg["prompts"][self.language][self.mode]
        ids = decode_merged(self.decoder, cache, mask, prompt, self.cfg, max_new)
        return self.tok.decode(ids, skip_special_tokens=True).strip()

    def transcribe_audio(self, audio16k: np.ndarray, probe: bool = False, max_new: int | None = None) -> str:
        if len(audio16k) < 2 * int(self.cfg["hop_size"]) or not np.isfinite(audio16k).all():
            return ""
        cap = (max_new if max_new is not None else PROBE_TOKENS) if probe else None
        texts = [t for t in (self._chunk_text(c, cap) for c in chunks(audio16k, self.cfg)
                             if len(c) >= 2 * int(self.cfg["hop_size"])) if t]
        return " ".join(texts)

    def transcribe_pcm(self, pcm: bytes, sr: int, probe: bool = False, max_new: int | None = None) -> str:
        """int16 mono PCM at any rate (8000 to 48000 and beyond); the audio past MAX_AUDIO_S is not heard."""
        x = resample(pcm_to_float(pcm), sr)
        return self.transcribe_audio(x[: int(MAX_AUDIO_S * SR)], probe=probe, max_new=max_new)
