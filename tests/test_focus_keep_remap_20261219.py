import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import focus_keep as F

ENV = {"DISPLAY": ":0"}


def _fake(active_seq, hers=(20,), client=(20,)):
    seq = list(active_seq)

    def run(a):
        if a[:3] == ["xprop", "-root", "_NET_ACTIVE_WINDOW"]:
            v = seq.pop(0) if len(seq) > 1 else seq[0]
            return "_NET_ACTIVE_WINDOW(WINDOW): window id # %s\n" % hex(v)
        if a[:3] in (["xprop", "-root", "_NET_CLIENT_LIST_STACKING"], ["xprop", "-root", "_NET_CLIENT_LIST"]):
            return "x: window id # " + ", ".join(hex(i) for i in client) + "\n"
        if a[:2] == ["xprop", "-id"] and a[3] == "WM_CLASS":
            return 'WM_CLASS(STRING) = "crissa", "Crissa"\n' if int(a[2], 16) in hers else 'WM_CLASS(STRING) = "x", "Other"\n'
        return ""
    return run


def _go(prev, active, env=ENV, client=(20,), hers=(20,), looks=(0.05, 0.12), fail=False):
    calls = []

    def remap(x, d):
        calls.append(("remap", x))
        if fail:
            raise OSError("x")
        return True
    out = F.give_back(prev, env=env, run=_fake(active, hers=hers, client=client), activate=lambda x, d: calls.append(("act", x)),
                      restack=lambda *a: calls.append(("stack",) + a), sleep=lambda s: None, looks=looks, remap=remap,
                      above=lambda x, d: calls.append(("above", x)))
    return calls, out


def test_wayland_before_remaps_once_in_order():
    calls, out = _go(0x200003, [0x200003, 20, 20])
    assert calls == [("remap", 20), ("above", 20)]
    assert out[-1].startswith("gave the keyboard back")


def test_none_before_remaps():
    calls, _ = _go(None, [20])
    assert calls == [("remap", 20), ("above", 20)]


def test_x_window_before_is_todays_restore_no_remap():
    calls, out = _go(10, [20, 10], client=(10, 20))
    assert ("act", 10) in calls and not any(c[0] == "remap" for c in calls)


def test_he_clicked_elsewhere_nothing():
    calls, _ = _go(0x200003, [30], client=(20, 30), hers=(20,))
    assert calls == []


def test_not_hers_nothing():
    calls, _ = _go(0x200003, [20], hers=())
    assert calls == []


def test_late_hold_is_not_undone():
    calls, _ = _go(0x200003, [0x200003, 0x200003, 20], looks=(0.05, 1.5, 2.0))
    assert calls == []


def test_remap_switch_off_is_todays_behaviour():
    calls, _ = _go(0x200003, [20], env={"DISPLAY": ":0", "CRISSA_KEEP_FOCUS_REMAP": "0"})
    assert calls == []
    assert not F.remap_on({"CRISSA_KEEP_FOCUS_REMAP": "0"}) and F.remap_on({})


def test_keep_focus_off_nothing_at_all(monkeypatch):
    assert not F.remap_on({"CRISSA_KEEP_FOCUS": "0"})
    monkeypatch.setenv("CRISSA_KEEP_FOCUS", "0")
    started = []
    monkeypatch.setattr(F.threading, "Thread", lambda *a, **k: started.append(1))
    assert F.keep(lambda: "r")() == "r" and not started


def test_failing_x_call_never_raises():
    calls, out = _go(0x200003, [20], fail=True)
    assert out[-1].startswith("remap failed")


def test_plan_remap():
    assert F.plan_remap(0x200003, 20, [20], [20]) == "remap"
    assert F.plan_remap(10, 20, [20], [10, 20]) == "stop"
    assert F.plan_remap(0x200003, 0x200003, [20], [20]) == "wait"
    assert F.plan_remap(0x200003, 30, [20], [20, 30]) == "stop"


def test_first_looks_are_tight():
    assert F.REMAP_LOOKS_S[0] <= 0.05 and F.REMAP_LOOKS_S[-1] <= F.REMAP_WINDOW_S
