"""Echo cancellation the house's way, in a pack (round 14, the User 2026-10-12: "is .100 reinventing this here? We
travelled these roads in the house version").

THE HOUSE (read 2026-10-12 on the house itself):
  - ~/.config/pipewire/pipewire-pulse.conf.d/50-echo-cancel.conf loads `module-echo-cancel aec_method=webrtc
    source_master=<the room mic> sink_master=<the speaker dongle> source_name=echocancel_source
    sink_name=echocancel_sink`;
  - her voice plays on echocancel_sink: lib/audio_sink.speak_sink plays to AEC_SINK (config/house-machine.json
    `aec_sink`), which is what house-speak's paplay is given;
  - its ear listens on the raw Seeed XVF3800 array (RAIL_STT_MIC), a beam that keeps the speaker out; rail-stt never
    picks echocancel_source by itself (rail_stt/audio.py: "sink != source").
A pack has no beam: .101 is a Shure MV6 and Razer speakers, and her own lines came back as turns.

HERE: the same module and method, loaded at runtime (`pactl load-module`, never a file in the person's home) between
the microphone the ear uses and the speaker her voice already plays on. Her playback goes to its sink (lib/audio_sink
reads <home>/aec.json); the ear listens on its source when the microphone does not cancel echo itself.
  - Never a device the person did not choose: the masters are the ear's microphone (Init's pick, else the sound
    server's default input) and her speaker (VOICE_SINK when named, else the default output). The module adds two
    nodes of its own (NODE_SOURCE, NODE_SINK). If the sound server then makes either of them the default, the
    person's default is put back. Our nodes are never taken for a microphone or a speaker the person chose.
  - A microphone that cancels echo itself (MIC_AEC_MARKS: arrays and speakerphones) is listened to raw, like the
    house's array.
  - No echo-cancel module, or no webrtc in it: the load fails, the ear listens on the microphone as before, and
    <home>/aec.json and the ear's log say why.
  - The setting is the ear's own (ear.json "aec", the Control Panel's Ears and mouth): auto (default) | on | off.
    "on" also cancels for a microphone that has its own; "off" unloads ours.
Kill: CRISSA_EAR_AEC=off.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .home import HOME

NODE_SOURCE = "crissa_aec_source"
NODE_SINK = "crissa_aec_sink"
MIC_AEC_MARKS = ("respeaker", "xvf3", "echo-cancel", "echocancel", "speakerphone", "jabra_speak", "speak_410",
                 "speak_510", "speak_710", "speak2", "poly_sync", "powerconf", "emeet")
WATCH_S = float(os.environ.get("CRISSA_EAR_AEC_WATCH_S", "30"))
_LOCK = threading.Lock()


_FORCE: dict[str, str | None] = {"mode": None}


def force(mode: str | None) -> str | None:
    """Setup's echo check (lib/crissa_echo_check): hold the canceller on/off for a measured line, then None to let the
    person's setting rule again. Never written to disk; an ear restart forgets it. Kill CRISSA_EAR_AEC_FORCE=0."""
    if os.environ.get("CRISSA_EAR_AEC_FORCE", "1").strip().lower() in ("0", "off", "false", "no"):
        return None
    _FORCE["mode"] = mode if mode in ("on", "off") else None
    return _FORCE["mode"]


def setting(env=None) -> str:
    if _FORCE["mode"]:
        return str(_FORCE["mode"])
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_EAR_AEC", "auto") or "auto").strip().lower()
    return v if v in ("auto", "on", "off") else "auto"


def state_path() -> Path:
    return HOME / "aec.json"


def read_state() -> dict[str, Any]:
    try:
        d = json.loads(state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(d: dict) -> dict:
    d = {**d, "at": round(time.time(), 3), "source": NODE_SOURCE, "sink": NODE_SINK}
    try:
        p = state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass
    return d


def _pactl(*args: str, timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        p = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "", str(e)


def _names(kind: str, pactl=_pactl) -> list[str]:
    rc, out, _ = pactl("list", "short", kind)
    if rc != 0:
        return []
    return [ln.split("\t")[1] for ln in out.splitlines() if len(ln.split("\t")) > 1]


def ours(name: str) -> bool:
    return bool(name) and (name == NODE_SOURCE or name == NODE_SINK or name.startswith(NODE_SINK + "."))


# A VOICE-PLAYING-ELSEWHERE ARRAY HAS NO REFERENCE (the User's H night 2026-11-09, a reSpeaker XVF3800 array with her voice
# on a Razer Nommo: the kit chose "off: the microphone cancels echo itself" and her voice came back into the mic). An
# array or speakerphone cancels its OWN speaker only: its echo reference is the audio played through that same device.
# So a name in MIC_AEC_MARKS is trusted only when her voice plays on the same device (`same_device`); a virtual canceller
# (VIRTUAL_AEC_MARKS) always is, it is fed its reference by the sound server. A speaker not known is not a reason to
# distrust (the old answer). CRISSA_EAR_MIC_HAS_AEC=1 is the person's own word and wins. Kill CRISSA_EAR_AEC_REFERENCE=0
# (the old name-only answer, byte for byte).
VIRTUAL_AEC_MARKS = ("echo-cancel", "echocancel")


def device_id(name: str) -> str:
    """The physical device a PipeWire source or sink name belongs to: alsa_input.usb-X-00.analog-stereo and
    alsa_output.usb-X-01.analog-stereo are both `usb-X`; bluez_input.AA_BB.0 and bluez_output.AA_BB.1 are `AA_BB`."""
    n = str(name or "").strip().lower()
    if "." not in n:
        return n
    n = n.split(".", 1)[1]
    if "." in n:
        n = n.rsplit(".", 1)[0]
    return re.sub(r"-\d{2}$", "", n)


def same_device(mic: str, spk: str) -> bool:
    a, b = device_id(mic), device_id(spk)
    return bool(a) and a == b


def reference_on(env=None) -> bool:
    return (os.environ if env is None else env).get("CRISSA_EAR_AEC_REFERENCE", "1").strip().lower() not in ("0", "off", "false", "no")


def mic_cancels_itself(mic: str, env=None, spk: str = "") -> bool:
    e = os.environ if env is None else env
    if str(e.get("CRISSA_EAR_MIC_HAS_AEC", "") or "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    m = (mic or "").lower()
    if any(k in m for k in VIRTUAL_AEC_MARKS):
        return True
    if not any(k in m for k in MIC_AEC_MARKS):
        return False
    spk = str(spk or "").strip()
    if not spk or not reference_on(e):
        return True
    return same_device(mic, spk)


def speaker(pactl=_pactl, env=None) -> str:
    """The output her voice plays on: VOICE_SINK when named (lib/audio_sink's order), else the default output. Our own
    sink is never the answer: the speaker recorded under it is."""
    e = os.environ if env is None else env
    named = str(e.get("VOICE_SINK") or "").strip()
    if named and named not in ("auto",) and not ours(named):
        return named
    rc, out, _ = pactl("get-default-sink")
    got = out.strip() if rc == 0 else ""
    if ours(got):
        got = str(read_state().get("speaker") or "")
    return got


def _loaded(pactl=_pactl) -> list[tuple[str, str]]:
    """[(module index, its arguments)] for every echo canceller whose sink is ours."""
    rc, out, _ = pactl("list", "short", "modules")
    if rc != 0:
        return []
    got = []
    for ln in out.splitlines():
        parts = ln.split("\t")
        if len(parts) >= 3 and parts[1] == "module-echo-cancel" and ("sink_name=" + NODE_SINK) in parts[2]:
            got.append((parts[0], parts[2]))
    return got


# AN EAR UNLOADS ONLY THE CANCELLER IT LOADED (incident 2026-11-28 06:20-06:23, "now voice not working at all"): a
# scratch test kit's ear on the same machine released EVERY module-echo-cancel whose sink was named crissa_aec_sink -
# the owner's live one, which his voice plays into - at every 30 s watch and at its exit, and his live ear's watch
# loaded it again: his sink flapped every 10-30 s while the scratch kit was up. The name is shared by every ear on the
# machine; the module index is not. So this process remembers the index of each canceller IT loaded (_OWNED) and
# unloads only those. A canceller already there (another ear's, or one a crashed ear left) is used when it sits
# between the same microphone and speaker ("kept (adopted)") and is never unloaded by this process; when it sits
# between others it is left alone and this ear listens on the microphone, saying why in aec.json. Kill
# CRISSA_EAR_AEC_OWN_ONLY=0 (the old rule: every canceller named crissa_aec_sink is ours to unload).
_OWNED: set[str] = set()


def own_only(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_EAR_AEC_OWN_ONLY", "1") or "1").strip().lower() not in ("0", "off", "false", "no")


def owned() -> list[str]:
    """The module indices this process loaded and has not unloaded (for a log or a test)."""
    return sorted(_OWNED)


def _unload(pactl, idx: str) -> None:
    pactl("unload-module", idx)
    _OWNED.discard(str(idx))


def release(pactl=_pactl, why: str = "off", env=None) -> dict:
    """Unload ours (only the cancellers this process loaded), and say so in aec.json."""
    with _LOCK:
        left = []
        for idx, _ in _loaded(pactl):
            if own_only(env) and idx not in _OWNED:
                left.append(idx)                 # another process's canceller: never ours to unload
                continue
            _unload(pactl, idx)
        d = {"on": False, "why": why}
        if left:
            d["left_alone"] = left
        return _write_state(d)


def _unity(pactl, env=None, module: str | None = None) -> None:
    """THE CANCELLER IS NOT A VOLUME KNOB (the User 2026-10-29, the first-time walk: "now i can hardly hear her" - her
    sound passed crissa_aec_sink at 54% and then the speakers at 58%, about -30 dB together): its sink is held at 100%
    whenever it is loaded or kept, so the speakers are the one knob. Kill CRISSA_AEC_UNITY=0."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_AEC_UNITY", "1")).strip().lower() in ("0", "false", "off", "no"):
        return
    try:
        pactl("set-sink-volume", NODE_SINK, "100%")
    except Exception:  # noqa: BLE001 - a sound server that refuses keeps the canceller as it is
        pass
    _unity_playback(pactl, module)


def _unity_playback(pactl, module: str | None) -> None:
    """THE SECOND KNOB (the User 2026-11-09: "I have to turn wall way up to hear"): the canceller's own PLAYBACK stream
    ("Echo-Cancel Playback", the one that feeds the speakers) was restored by the sound server's saved stream table to 50% (-18 dB)
    on every load - one entry keyed by that name, written once by an old duck - so the sink at 100% still played at half. The
    stream of THIS module is set to 100% after every load or keep (measured: a set on it holds). Another module's stream is
    never touched. Kill CRISSA_AEC_UNITY=0 (the same switch)."""
    if not module:
        return
    for _ in range(10):                        # a fresh module's stream appears a moment after the load
        try:
            rc, out, _e = pactl("list", "sink-inputs")
        except Exception:  # noqa: BLE001
            return
        if rc != 0:
            return
        found = False
        for block in (out or "").split("Sink Input #")[1:]:
            sid = block.split("\n", 1)[0].strip()
            if 'media.name = "Echo-Cancel Playback"' in block and ('pulse.module.id = "%s"' % module) in block and sid.isdigit():
                found = True
                try:
                    pactl("set-sink-input-volume", sid, "100%")
                except Exception:  # noqa: BLE001
                    pass
        if found:
            return
        time.sleep(0.1)


def ensure(mic: str, spk: str | None = None, *, pactl=_pactl, env=None, sleep=time.sleep) -> dict:
    """Make the canceller match the microphone and speaker in use (load, keep, reload or unload). Returns aec.json."""
    e = os.environ if env is None else env
    mode = setting(e)
    st = read_state()
    mic = (mic or "").strip()
    if ours(mic):
        mic = str(st.get("mic") or "")
    if mode == "off":
        return release(pactl, "off: the Ears and mouth setting", env=e)
    if not mic or mic == "page" or mic.endswith(".monitor"):
        return release(pactl, "no microphone of this machine's to cancel for", env=e)
    spk = (spk if spk is not None else speaker(pactl, e)).strip()
    if mode == "auto" and mic_cancels_itself(mic, e, hardware_sink(spk, pactl) if spk and not ours(spk) else spk):
        return release(pactl, "the microphone cancels echo itself", env=e)
    if not spk or ours(spk):
        return release(pactl, "no speaker to cancel against", env=e)
    spk = hardware_sink(spk, pactl)      # 2026-10-26: another canceller's sink is not a speaker; its master is
    with _LOCK:
        loaded = _loaded(pactl)
        want = "source_master=%s sink_master=%s" % (mic, spk)
        if own_only(e):
            st_own = _own_only_pick(loaded, want, mic, spk, pactl, e)
            if st_own is not None:
                return st_own
            loaded = [x for x in loaded if x[0] in _OWNED]
        elif len(loaded) == 1 and want in loaded[0][1]:
            if NODE_SOURCE in _names("sources", pactl):
                _unity(pactl, e, loaded[0][0])
                return _write_state({"on": True, "mic": mic, "speaker": spk, "module": loaded[0][0],
                                     "why": "kept"})
        for idx, _ in loaded:
            _unload(pactl, idx)
        rc0, d_sink, _ = pactl("get-default-sink")
        rc1, d_src, _ = pactl("get-default-source")
        rc, out, err = pactl("load-module", "module-echo-cancel", "aec_method=webrtc", "source_master=" + mic,
                             "sink_master=" + spk, "source_name=" + NODE_SOURCE, "sink_name=" + NODE_SINK)
        if rc != 0 or not out.strip():
            return _write_state({"on": False, "mic": mic, "speaker": spk,
                                 "why": "the sound server could not load its echo canceller: %s"
                                        % (err.strip() or out.strip() or "rc %s" % rc)[:200]})
        idx = out.strip().splitlines()[0].strip()
        _OWNED.add(idx)
        for _ in range(20):
            if NODE_SOURCE in _names("sources", pactl):
                break
            sleep(0.1)
        else:
            _unload(pactl, idx)
            return _write_state({"on": False, "mic": mic, "speaker": spk,
                                 "why": "the echo canceller loaded but its microphone never appeared"})
        # the person's defaults stay theirs: a server that made our nodes the default is put back
        restored = []
        sleep(0.3)
        for kind, before, rc_b in (("sink", d_sink.strip(), rc0), ("source", d_src.strip(), rc1)):
            rc_n, now, _ = pactl("get-default-" + kind)
            if rc_b == 0 and before and not ours(before) and rc_n == 0 and ours(now.strip()):
                pactl("set-default-" + kind, before)
                restored.append(kind)
        _LAST.clear()
        dead = dead_output(mic, pactl=pactl, env=e, spk=spk)
        if dead:
            _unload(pactl, idx)
            return _write_state({"on": False, "mic": mic, "speaker": spk, "why": "released: " + dead,
                                 "defaults_put_back": restored})
        _unity(pactl, e, idx)
        why = "loaded"
        if _LAST.get("verdict"):
            _note_proof(idx, _LAST)
            if _LAST["verdict"] == "unproven":
                why = "loaded; " + _LAST["why"]
        return _stamp(_write_state({"on": True, "mic": mic, "speaker": spk, "module": idx, "why": why,
                                    "defaults_put_back": restored}))


def _own_only_pick(loaded, want: str, mic: str, spk: str, pactl, e) -> dict | None:
    """The own-only rule's keep / adopt / leave-alone answer (called under _LOCK), or None to go on and (re)load ours.
    A canceller between the wanted microphone and speaker is kept - ours, or another process's (adopted for use, never
    unloaded here); any other canceller of ours is unloaded. A canceller of another process between OTHER devices is
    left alone and nothing is loaded (a second module would fight it for the crissa_aec_sink name)."""
    if not loaded:
        return None
    sources_ok = NODE_SOURCE in _names("sources", pactl)
    match = [x for x in loaded if want in x[1]]
    keep = None
    if sources_ok and match:
        mine = [x for x in match if x[0] in _OWNED]
        keep = (mine or match)[0]
    if keep is not None:
        for idx, _ in loaded:
            if idx != keep[0] and idx in _OWNED:
                _unload(pactl, idx)
        _unity(pactl, e, keep[0])
        adopted = keep[0] not in _OWNED
        return _write_state({"on": True, "mic": mic, "speaker": spk, "module": keep[0],
                             "why": "kept (adopted: another process loaded it; this ear never unloads it)" if adopted
                             else "kept", **({"adopted": True} if adopted else {})})
    foreign = [x for x in loaded if x[0] not in _OWNED]
    if foreign:
        for idx, _ in loaded:
            if idx in _OWNED:
                _unload(pactl, idx)
        return _write_state({"on": False, "mic": mic, "speaker": spk,
                             "left_alone": [x[0] for x in foreign],
                             "why": "another process's echo canceller holds %s (module %s) between other devices: "
                                    "left alone; listening on the microphone" % (NODE_SINK, foreign[0][0])})
    return None


# THE CANCELLER'S OUTPUT IS MEASURED (the User's walk of 1.0.1, 2026-10-26: Setup's "This computer" card never moved
# on a Shure MV6 - the page's meter and the ear read our source, which gave -82 dBFS against -59 on the raw
# microphone, peak 3 against a bar of 1000; the person spoke louder and louder into a dead source). Two causes, both
# closed here: (1) the default output was ANOTHER echo canceller's sink (the house's), so ours was chained on a virtual
# sink and cancelled everything - `hardware_sink` follows a module-echo-cancel sink to its `sink_master`; (2) after the
# load, a second of our source is compared with a second of the microphone: ours DEAD_DB or more below a microphone
# that is not itself silent is a canceller giving nothing, and it is unloaded - the ear and the meter then read the
# microphone raw, as they do when the microphone cancels for itself. Kill CRISSA_EAR_AEC_DEAD_CHECK=0 (no sample);
# CRISSA_EAR_AEC_DEAD_DB sets the gap (20).
DEAD_DB = 20.0
DEAD_SAMPLE_S = 1.0


def hardware_sink(name: str, pactl=_pactl) -> str:
    """`name`, or the `sink_master` of the module-echo-cancel that made it (followed until a sink no canceller made)."""
    seen = set()
    cur = str(name or "")
    while cur and cur not in seen:
        seen.add(cur)
        rc, out, _ = pactl("list", "short", "modules")
        if rc != 0:
            return cur
        master = ""
        for ln in out.splitlines():
            parts = ln.split("\t")
            if len(parts) >= 3 and parts[1] == "module-echo-cancel" and ("sink_name=" + cur) in parts[2].split():
                for tok in parts[2].split():
                    if tok.startswith("sink_master="):
                        master = tok[len("sink_master="):]
        if not master:
            return cur
        cur = master
    return cur


def _rms_db(source: str, seconds: float, run=subprocess.run) -> float | None:
    """The level of `seconds` of one source (16 kHz mono s16 through parec), None when it cannot be read."""
    try:
        r = run(["timeout", "--signal=TERM", "%.2f" % (seconds + 0.5), "parec", "--device=" + source, "--raw",
                 "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=40"],
                capture_output=True, timeout=seconds + 3.0)
    except (OSError, subprocess.SubprocessError):
        return None
    raw = r.stdout or b""
    if len(raw) < 3200:
        return None
    import array
    import math
    a = array.array("h")
    a.frombytes(raw[: len(raw) - (len(raw) % 2)])
    rms = (sum(x * x for x in a) / len(a)) ** 0.5
    return 20.0 * math.log10(max(rms, 1.0) / 32768.0)


# THE DEAD CHECK NEEDS PROOF (12-22, the User's machine, twice in one day: "-78 vs -41" and "-78 vs -56" released a healthy
# canceller and the ear ran on the raw microphone about 30 s). The canceller's noise suppression takes steady room noise
# down about 21 dB (measured: room alone raw -64.9, ours -85.8) and takes a played line down 32-38 dB, so a quiet sample
# one after the other reads "dead" on a canceller that works. "Dead" is now decided only on evidence of a NEAR sound our
# source lacks: the microphone, our source and the monitor of the speaker sink the canceller was loaded against are read AT
# THE SAME TIME over the same second; DEAD = the microphone at or above DEAD_NEAR_DB, the speaker's monitor silent (at or
# under DEAD_PLAY_DB: nothing played that the canceller would rightly remove) and ours `gap` or more under the microphone;
# ALIVE = the same two bars and ours within the gap; anything else, or a monitor that cannot be read = UNPROVEN, kept.
# The watcher goes on sampling only while UNPROVEN; a later DEAD there is REPORT-ONLY (`dead_would` in aec.json) unless
# CRISSA_EAR_AEC_DEAD_LATE=1 (default `report`; 0 = no later sampling). CRISSA_EAR_AEC_DEAD_CHECK: 1 (default) this rule;
# `start` = the old one-after-the-other sample at the start, exactly (the rollback); 0 = no check.
DEAD_NEAR_DB = -50.0
DEAD_PLAY_DB = -70.0
_PROOF: dict[str, Any] = {"module": None, "verdict": None, "levels": None, "dead_would": None}
_LAST: dict[str, Any] = {}        # the last dead_output's answer (read by ensure for aec.json)


def dead_check_mode(env=None) -> str:
    """'0' (no check), 'start' (the old sample) or '1' (the proof rule)."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_EAR_AEC_DEAD_CHECK", "1")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    return "start" if v == "start" else "1"


def dead_late_mode(env=None) -> str:
    """'report' (default), '1' (a later DEAD releases) or '0' (no later sampling)."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_EAR_AEC_DEAD_LATE", "report")).strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    return "0" if v in ("0", "off", "false", "no") else "report"


def _fnum(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _sample_levels(mic: str, spk: str, run=subprocess.run) -> tuple:
    """(raw microphone, our source, the speaker sink's monitor) in dBFS, all read over the SAME second at once; a source
    that cannot be read is None (the monitor too: no spk = None)."""
    names = [mic, NODE_SOURCE, (spk + ".monitor") if spk else ""]
    out: list[float | None] = [None, None, None]

    def one(i: int, name: str) -> None:
        if name:
            out[i] = _rms_db(name, DEAD_SAMPLE_S, run)

    ts = [threading.Thread(target=one, args=(i, n), daemon=True) for i, n in enumerate(names)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(DEAD_SAMPLE_S + 5.0)
    return tuple(out)


def dead_proof(mic: str, spk: str | None = None, *, env=None, run=subprocess.run, levels=None) -> dict:
    """The proof rule: {"verdict": "dead" | "alive" | "unproven", "levels": {raw, ours, play}, "why": str}."""
    e = os.environ if env is None else env
    gap = _fnum(e.get("CRISSA_EAR_AEC_DEAD_DB", DEAD_DB), DEAD_DB)
    near = _fnum(e.get("CRISSA_EAR_AEC_DEAD_NEAR_DB", DEAD_NEAR_DB), DEAD_NEAR_DB)
    play_max = _fnum(e.get("CRISSA_EAR_AEC_DEAD_PLAY_DB", DEAD_PLAY_DB), DEAD_PLAY_DB)
    raw_db, ours_db, play_db = _sample_levels(mic, spk or "", run) if levels is None else tuple(levels)
    lv = {"raw": raw_db, "ours": ours_db, "play": play_db}
    unproven = "kept: not yet proven (quiet room / a line playing)"
    if raw_db is None or ours_db is None or play_db is None or raw_db < near or play_db > play_max:
        return {"verdict": "unproven", "levels": lv, "why": unproven}
    if ours_db <= raw_db - gap:
        return {"verdict": "dead", "levels": lv,
                "why": "the canceller's output is dead against the microphone (%.0f vs %.0f dBFS)" % (ours_db, raw_db)}
    return {"verdict": "alive", "levels": lv, "why": "proven: our source carries a near sound"}


def dead_output(mic: str, *, pactl=_pactl, env=None, run=subprocess.run, levels=None, spk: str | None = None) -> str:
    """'' when our source is not proven dead, else why it is (the words aec.json keeps). The proof's answer is left in
    _LAST for `ensure`. A two-number `levels` is the old sample (no monitor) and keeps the old rule."""
    e = os.environ if env is None else env
    mode = dead_check_mode(e)
    _LAST.clear()
    if mode == "0":
        return ""
    if mode == "start" or (levels is not None and len(levels) == 2):
        return _dead_old(mic, e, run, levels)
    r = dead_proof(mic, spk, env=e, run=run, levels=levels)
    _LAST.update(r)
    return r["why"] if r["verdict"] == "dead" else ""


def _dead_old(mic: str, e, run, levels) -> str:
    """The sample as it was (the rollback `start`): a second of the microphone, then a second of ours."""
    gap = _fnum(e.get("CRISSA_EAR_AEC_DEAD_DB", DEAD_DB), DEAD_DB)
    if levels is None:
        raw_db = _rms_db(mic, DEAD_SAMPLE_S, run)
        ours_db = _rms_db(NODE_SOURCE, DEAD_SAMPLE_S, run)
    else:
        raw_db, ours_db = levels
    if raw_db is None or ours_db is None:
        return ""                                   # unmeasured: kept (the old behaviour)
    if raw_db <= -80.0:
        return ""                                   # a silent microphone proves nothing
    if ours_db <= raw_db - gap:
        return "the canceller's output is dead against the microphone (%.0f vs %.0f dBFS)" % (ours_db, raw_db)
    return ""


def _note_proof(module: str | None, r: dict | None) -> None:
    """Remember (in memory, per loaded module) what the proof said; a new module forgets the old one."""
    if _PROOF.get("module") != module:
        _PROOF.update(module=module, verdict=None, levels=None, dead_would=None)
    if r:
        _PROOF["verdict"] = r["verdict"]
        _PROOF["levels"] = r["levels"]
        if r["verdict"] == "dead":
            _PROOF["dead_would"] = r["levels"]


def _stamp(st: dict) -> dict:
    """Merge the proof's keys (`proven`, `levels`, `dead_would`) into aec.json for the module it names."""
    if not st.get("on") or st.get("module") != _PROOF.get("module") or not _PROOF.get("verdict"):
        return st
    d = {k: v for k, v in st.items() if k not in ("at", "source", "sink")}
    d["proven"] = _PROOF["verdict"] == "alive"
    d["levels"] = _PROOF["levels"]
    if _PROOF.get("dead_would"):
        d["dead_would"] = _PROOF["dead_would"]
    return _write_state(d)


def watch_tick(st: dict, *, env=None, pactl=_pactl, run=subprocess.run, levels=None, log: Callable[[str], None] = print) -> dict:
    """One watcher tick's proof sample: only while the canceller is on and UNPROVEN, only with the proof rule and a later
    mode other than 0. ALIVE = proven, sampling stops. DEAD = `dead_would` only (report), or a release with DEAD_LATE=1;
    sampling stops too. Returns the state to log (the release's, or `st` stamped with the proof)."""
    e = os.environ if env is None else env
    if dead_check_mode(e) != "1" or dead_late_mode(e) == "0" or not st.get("on") or not st.get("module"):
        return st
    mod = str(st.get("module"))
    _note_proof(mod, None)
    if _PROOF.get("verdict") in ("alive", "dead"):
        return _stamp(st)                            # settled: no more samples
    r = dead_proof(st.get("mic") or "", st.get("speaker") or "", env=e, run=run, levels=levels)
    _note_proof(mod, r)
    if r["verdict"] == "dead":
        lv = r["levels"]
        if dead_late_mode(e) == "1":
            log("[aec] later check: %s: released" % r["why"])
            return release(pactl, "released: " + r["why"], env=e)
        log("[aec] later check would release (report only): %s" % r["why"])
    return _stamp(st)


def capture_source(device: str) -> str:
    """The source the ear records from: ours when the canceller is on for this microphone, else the microphone."""
    st = read_state()
    if st.get("on") and device and device == st.get("mic") and NODE_SOURCE in _names("sources"):
        return NODE_SOURCE
    return device


_WATCH = {"t": None}


def start_watch(get_mic: Callable[[], str], log: Callable[[str], None] = print) -> None:
    """Load (or not) now, and follow the microphone and the speaker every WATCH_S (a new default output reloads it)."""
    def once():
        try:
            mic = get_mic()
        except Exception as e:  # noqa: BLE001
            mic = ""
            log("[aec] no microphone: %s" % e)
        st = ensure(mic)
        return st

    st = once()
    log("[aec] %s: %s" % ("on" if st.get("on") else "off", st.get("why")))
    if _WATCH["t"] is not None or WATCH_S <= 0:
        return

    def loop():
        last = (st.get("on"), st.get("mic"), st.get("speaker"))
        while True:
            time.sleep(WATCH_S)
            got = watch_tick(once(), log=log)
            now = (got.get("on"), got.get("mic"), got.get("speaker"))
            if now != last:
                log("[aec] %s: %s" % ("on" if got.get("on") else "off", got.get("why")))
                last = now

    t = threading.Thread(target=loop, name="aec-watch", daemon=True)
    _WATCH["t"] = t
    t.start()
