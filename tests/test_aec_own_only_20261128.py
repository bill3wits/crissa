"""An ear unloads only the echo canceller IT loaded (incident 2026-11-28 06:20-06:23): a scratch test kit's ear on the same
machine released every module-echo-cancel named crissa_aec_sink - the owner's live one, his voice's sink - at its 30 s
watch and at its exit. With a faked pactl: a canceller already there is adopted (same devices) or left alone (other
devices), never unloaded; the ear's own one is still unloaded at release; CRISSA_EAR_AEC_OWN_ONLY=0 is the old rule."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "lib", ROOT / "modules" / "ear"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

SHURE = "alsa_input.usb-Shure_Inc_Shure_MV6-00.mono-fallback"
RAZER = "alsa_output.usb-Razer_Razer_Nommo_V2_X-00.analog-stereo"
OTHER_MIC = "alsa_input.usb-Other_Mic-00.mono-fallback"
HIS = "536870920"          # the owner's live canceller, loaded by HIS ear (another process)


class FakePactl:
    """pactl over a little module table; records every call. `mods` = {index: arguments}."""

    def __init__(self, mods=None):
        self.calls = []
        self.mods = dict(mods or {})
        self.default = {"sink": RAZER, "source": SHURE}
        self.next = 536870950

    def __call__(self, *a, timeout=5.0):
        self.calls.append(a)
        if a[:3] == ("list", "short", "modules"):
            return 0, "".join("%s\tmodule-echo-cancel\t%s\t\n" % (k, v) for k, v in self.mods.items()), ""
        if a[:3] == ("list", "short", "sources"):
            names = [SHURE] + (["crissa_aec_source"] if any("crissa_aec_sink" in v for v in self.mods.values()) else [])
            return 0, "".join("%d\t%s\tPipeWire\n" % (i, n) for i, n in enumerate(names)), ""
        if a[0].startswith("get-default-"):
            return 0, self.default[a[0][len("get-default-"):]] + "\n", ""
        if a[0].startswith("set-default-"):
            return 0, "", ""
        if a[0] == "load-module":
            idx = str(self.next)
            self.next += 1
            self.mods[idx] = " ".join(a[2:])
            return 0, idx + "\n", ""
        if a[0] == "unload-module":
            self.mods.pop(a[1], None)
            return 0, "", ""
        if a[0] in ("set-sink-volume", "set-sink-input-volume"):
            return 0, "", ""
        return 1, "", "?"

    def unloaded(self):
        return [c[1] for c in self.calls if c[0] == "unload-module"]


def _args(mic, spk):
    return ("aec_method=webrtc source_master=%s sink_master=%s source_name=crissa_aec_source sink_name=crissa_aec_sink"
            % (mic, spk))


@pytest.fixture
def aec(tmp_path, monkeypatch):
    A = importlib.import_module("crissa_ear.aec")
    monkeypatch.setattr(A, "HOME", tmp_path)
    monkeypatch.setattr(A, "_OWNED", set())
    for k in ("VOICE_SINK", "CRISSA_EAR_AEC", "CRISSA_EAR_AEC_OWN_ONLY"):
        monkeypatch.delenv(k, raising=False)
    A.force(None)
    return A


def _ensure(aec, p, mic=SHURE, env=None):
    e = {"CRISSA_EAR_AEC_DEAD_CHECK": "0", **(env or {})}            # no parec on the real sound server from a test
    return aec.ensure(mic, RAZER, pactl=p, env=e, sleep=lambda s: None)


def test_release_never_unloads_another_ears_canceller(aec):
    """The incident itself: a second ear set to off (the scratch kit) releases at its watch and at its exit."""
    p = FakePactl({HIS: _args(SHURE, RAZER)})
    st = aec.release(p, why="the ear stopped", env={})
    assert HIS in p.mods and p.unloaded() == []
    assert st["on"] is False and st["left_alone"] == [HIS]
    st = _ensure(aec, p, env={"CRISSA_EAR_AEC": "off"})      # the scratch gate's CRISSA_EAR_AEC=off, every watch
    assert HIS in p.mods and p.unloaded() == []


def test_a_canceller_present_at_start_on_the_same_devices_is_adopted_and_never_unloaded(aec):
    p = FakePactl({HIS: _args(SHURE, RAZER)})
    st = _ensure(aec, p)
    assert st["on"] is True and st["module"] == HIS and st.get("adopted") is True
    assert "adopted" in st["why"]
    assert not [c for c in p.calls if c[0] == "load-module"]          # used, not reloaded
    assert aec.owned() == []
    aec.release(p, why="the ear stopped", env={})
    assert HIS in p.mods and p.unloaded() == []


def test_a_canceller_of_another_process_between_other_devices_is_left_alone(aec):
    p = FakePactl({HIS: _args(OTHER_MIC, RAZER)})
    st = _ensure(aec, p)
    assert st["on"] is False and st["left_alone"] == [HIS] and "left alone" in st["why"]
    assert HIS in p.mods and p.unloaded() == []
    assert not [c for c in p.calls if c[0] == "load-module"]          # no second module fighting for the name


def test_its_own_canceller_is_still_loaded_kept_reloaded_and_released(aec):
    p = FakePactl()
    st = _ensure(aec, p)
    mine = st["module"]
    assert st["why"] == "loaded" and aec.owned() == [mine]
    assert _ensure(aec, p)["why"] == "kept"
    st = _ensure(aec, p, mic=OTHER_MIC)                               # a new microphone: ours is reloaded
    assert st["why"] == "loaded" and p.unloaded() == [mine] and aec.owned() == [st["module"]]
    aec.release(p, why="the ear stopped", env={})
    assert not p.mods and aec.owned() == []


def test_two_cancellers_release_takes_only_its_own(aec):
    p = FakePactl({HIS: _args(SHURE, RAZER)})
    aec._OWNED.add("536870977")
    p.mods["536870977"] = _args(OTHER_MIC, RAZER)
    st = _ensure(aec, p)                                              # his matches: adopted; our stray one goes
    assert st["module"] == HIS and p.unloaded() == ["536870977"]
    aec.release(p, why="off", env={})
    assert HIS in p.mods


def test_a_failed_load_or_a_dead_output_forgets_the_index(aec, monkeypatch):
    monkeypatch.setattr(aec, "dead_output", lambda *a, **k: "dead")
    p = FakePactl()
    st = _ensure(aec, p)
    assert st["on"] is False and aec.owned() == [] and not p.mods


def test_the_kill_switch_is_the_old_rule(aec, monkeypatch):
    p = FakePactl({HIS: _args(SHURE, RAZER)})
    aec.release(p, why="off", env={"CRISSA_EAR_AEC_OWN_ONLY": "0"})
    assert HIS not in p.mods and p.unloaded() == [HIS]
    p = FakePactl({HIS: _args(OTHER_MIC, RAZER)})
    st = _ensure(aec, p, env={"CRISSA_EAR_AEC_OWN_ONLY": "0"})        # old: unload everything named ours, load ours
    assert p.unloaded() == [HIS] and st["why"] == "loaded"
    monkeypatch.setenv("CRISSA_EAR_AEC_OWN_ONLY", "0")               # release() with no env reads the process env
    p = FakePactl({HIS: _args(SHURE, RAZER)})
    aec.release(p, why="the ear stopped")
    assert p.unloaded() == [HIS]


def test_the_ears_exit_still_releases_through_atexit():
    src = (ROOT / "modules/ear/crissa_ear/server.py").read_text(encoding="utf-8")
    assert 'atexit.register(lambda: _aec.release(why="the ear stopped"))' in src
    aec_src = (ROOT / "modules/ear/crissa_ear/aec.py").read_text(encoding="utf-8")
    assert aec_src.count('pactl("unload-module"') == 1, "every unload goes through _unload (which forgets the index)"
