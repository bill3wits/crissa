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


# ---- b30 12-16: her sheet is shown and kept above WITHOUT any activation (the 2 s she held the keyboard) ----
import crissa_window as W


def _sheet_run(sheet=30):
    def run(a):
        if a[:3] == ["xprop", "-root", "_NET_CLIENT_LIST_STACKING"]:
            return "x: window id # 0xa, 0x14, 0x1e\n"
        if a[:2] == ["xprop", "-id"] and a[3] == "WM_CLASS":
            return {10: 'WM_CLASS(STRING) = "gnome-terminal", "Gnome-terminal"\n',
                    20: 'WM_CLASS(STRING) = "crissa", "Crissa"\n',
                    sheet: 'WM_CLASS(STRING) = "127.0.0.1__letter", "Crissa"\n'}[int(a[2], 16)]
        return ""
    return run


def test_sheet_xid_by_its_class():
    assert W.sheet_xid({"DISPLAY": ":0"}, _sheet_run()) == 30


def test_keep_above_quiet_never_needs_the_active_window():
    sent = []
    out = W._keep_above({"DISPLAY": ":0"}, run=_sheet_run(), send=lambda x, d: sent.append(x) or True, plat="linux",
                        sleep=lambda s: None, sheet_only=True)
    assert sent == [30] and "no activation" in out


def test_bring_without_activation_makes_no_activation_call(monkeypatch):
    seen = []
    monkeypatch.setattr(W, "cdp", lambda ws, calls, *a, **k: seen.extend(c[0] for c in calls) or [{} for _ in calls])
    monkeypatch.setattr(W, "pager_raise", lambda *a, **k: seen.append("PAGER") or "activated 0x1")
    monkeypatch.setattr(W, "_window_state", lambda *a, **k: (None, ""))
    page = {"id": "abc", "url": "http://x/letter", "webSocketDebuggerUrl": "ws://x"}
    out = W._bring(9222, page, "http://x/letter", True, activate=False)     # reuse path, same page
    assert out["ok"] and "Page.bringToFront" not in seen and "PAGER" not in seen
    out = W._bring(9222, dict(page, url="http://x/other"), "http://x/letter", True, activate=False)   # navigate path
    assert "Page.navigate" in seen and "Page.bringToFront" not in seen and "PAGER" not in seen
    W._bring(9222, page, "http://x/letter", True)                           # default: as before
    assert "Page.bringToFront" in seen and "PAGER" in seen


def test_show_sheet_uses_no_activation_when_keep_focus_on(monkeypatch):
    got = {}
    monkeypatch.setattr(W, "enabled", lambda e=None: True)
    monkeypatch.setattr(W, "_in_test", lambda e=None: False)
    monkeypatch.setattr(W, "up", lambda p: True)
    monkeypatch.setattr(W, "pages", lambda p: [{"id": "T1", "url": "http://x/letter"}])
    W.SHEET["target"] = "T1"
    monkeypatch.setattr(W, "_bring", lambda p, page, url, front, after_launch=False, activate=True:
                        got.update(activate=activate) or {"ok": True, "how": []})
    monkeypatch.setattr(W, "_keep_above", lambda e=None, **k: got.update(above=k) or "x")
    got["activate"] = True
    monkeypatch.setattr(W, "_keep_focus_on", lambda: True)
    W.show_sheet("http://x", None, None, env={}, popen=object())
    assert got["activate"] is False and got["above"] == {"sheet_only": True}
    monkeypatch.setattr(W, "_keep_focus_on", lambda: False)
    W.show_sheet("http://x", None, None, env={}, popen=object())
    assert got["activate"] is True and got["above"] == {}
