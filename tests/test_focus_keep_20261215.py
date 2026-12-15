import os, sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import focus_keep as F


def test_plan_restore_rules():
    assert F.plan_restore(10, 20, [20]) == "restore"          # her window took it: give it back
    assert F.plan_restore(10, 10, [20]) == "stop"             # nothing took it
    assert F.plan_restore(10, 30, [20]) == "stop"             # he clicked elsewhere: never undone
    assert F.plan_restore(None, 20, [20]) == "stop"           # nothing had the focus
    assert F.plan_restore(20, 20, [20]) == "stop"             # the previous one was hers
    assert F.plan_restore(10, 20, [20], exists=False) == "stop"


def test_switch(monkeypatch):
    assert F.on({}) and not F.on({"CRISSA_KEEP_FOCUS": "0"})


def _fake(active_seq, hers=(20,), client=(10, 20)):
    seq = list(active_seq)

    def run(a):
        if a[:3] == ["xprop", "-root", "_NET_ACTIVE_WINDOW"]:
            v = seq.pop(0) if len(seq) > 1 else seq[0]
            return "_NET_ACTIVE_WINDOW(WINDOW): window id # %s\n" % hex(v)
        if a[:3] == ["xprop", "-root", "_NET_CLIENT_LIST_STACKING"]:
            return "x: window id # " + ", ".join(hex(i) for i in client) + "\n"
        if a[:3] == ["xprop", "-root", "_NET_CLIENT_LIST"]:
            return "x: window id # " + ", ".join(hex(i) for i in client) + "\n"
        if a[:2] == ["xprop", "-id"] and a[3] == "WM_CLASS":
            return 'WM_CLASS(STRING) = "crissa", "Crissa"\n' if int(a[2], 16) in hers else 'WM_CLASS(STRING) = "x", "Other"\n'
        return ""
    return run


def test_gives_back_when_hers_took_it():
    calls = []
    out = F.give_back(10, env={"DISPLAY": ":0"}, run=_fake([20, 10]), activate=lambda x, d: calls.append(("act", x)),
                      restack=lambda x, s, d: calls.append(("stack", x, s)), sleep=lambda s: None, looks=(0.1, 0.2))
    assert ("act", 10) in calls and ("stack", 20, 10) in calls
    assert out[0].startswith("gave the focus back")


def test_leaves_alone_when_he_clicked_elsewhere():
    calls = []
    F.give_back(10, env={"DISPLAY": ":0"}, run=_fake([30]), activate=lambda x, d: calls.append(x),
                restack=lambda *a: calls.append(a), sleep=lambda s: None, looks=(0.1, 0.2))
    assert calls == []


def test_leaves_alone_when_his_window_is_gone():
    calls = []
    F.give_back(10, env={"DISPLAY": ":0"}, run=_fake([20], client=(20,)), activate=lambda x, d: calls.append(x),
                restack=lambda *a: calls.append(a), sleep=lambda s: None, looks=(0.1,))
    assert calls == []


def test_keep_decorator_off_and_in_test_runs_untouched(monkeypatch):
    f = F.keep(lambda: "r")
    assert f() == "r"
    monkeypatch.setenv("CRISSA_KEEP_FOCUS", "0")
    assert f() == "r"


def test_keep_decorator_starts_giveback(monkeypatch):
    monkeypatch.setenv("CRISSA_KEEP_FOCUS_TEST", "1")
    got = []
    monkeypatch.setattr(F, "snapshot", lambda *a, **k: 10)
    monkeypatch.setattr(F, "give_back", lambda prev, **k: got.append(prev))
    monkeypatch.setattr(threading, "Thread", lambda target, args, **k: type("T", (), {"start": lambda s: target(*args)})())
    assert F.keep(lambda: "shown")() == "shown"
    assert got == [10]


def test_roads_are_wrapped():
    import crissa_window as W, show_glass as G
    for n in ("show", "show_sheet", "show_face", "show_panel", "open_page", "open_phone"):
        assert getattr(getattr(W, n), "_keeps_focus", False), n
    assert getattr(G.forward, "_keeps_focus", False)


def test_no_pointer_warp_anywhere():
    root = Path(__file__).resolve().parents[1]
    for p in ("lib/focus_keep.py", "lib/crissa_window.py", "lib/show_glass.py"):
        t = (root / p).read_text()
        assert "mousemove" not in t and "XWarpPointer" not in t
