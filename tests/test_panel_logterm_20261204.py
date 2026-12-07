"""Round 4: live log following and the terminal key (CRISSA_PANEL_V2). The terminal is never started here: a stub
launcher / the record hook stands in, so nothing pops on a screen."""
from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import crissa_panel_logterm as lt  # noqa: E402
import test_crissa_panel as base  # noqa: E402


def test_read_after_returns_only_new_complete_lines(tmp_path):
    f = tmp_path / "a.log"
    f.write_text("one\ntwo\n")
    first = lt.read_after(f, None)
    assert first == {"ok": True, "lines": [], "end": 8, "reset": False}
    with f.open("a") as fh:
        fh.write("three\nfou")                       # the last line is half written
    got = lt.read_after(f, first["end"])
    assert got["lines"] == ["three"] and got["end"] == 14
    with f.open("a") as fh:
        fh.write("r\n")
    assert lt.read_after(f, got["end"])["lines"] == ["four"]
    f.write_text("new\n")                            # rotated: shorter than the offset
    got = lt.read_after(f, 999)
    assert got["reset"] is True and got["lines"] == ["new"]
    assert lt.read_after(tmp_path / "none.log", 0)["ok"] is False


def test_the_command_is_built_from_the_source_only():
    assert lt.command_for({"kind": "file", "path": "/x/p.log"}) == ["tail", "-n", "200", "-F", "/x/p.log"]
    assert lt.command_for({"kind": "journal", "unit": "crissa-x.service", "scope": "user"})[:3] == ["journalctl", "--user", "-u"]
    assert lt.command_for({"kind": "poll"}) is None and lt.command_for(None) is None
    for t in lt.TERMINALS:
        a = lt.terminal_argv(t, "log: x", ["tail", "-F", "/x"])
        assert a[0] == t and ("tail" in a or "tail -F /x" in a)


def test_start_uses_the_first_terminal_found_with_a_stub_launcher():
    seen = []
    out = lt.start({"kind": "file", "path": "/x/p.log"}, "t", which=lambda n: "/bin/" + n if n in ("konsole", "xterm") else None,
                   launch=lambda a, e: seen.append((a, e)), env={"DISPLAY": ":9"})
    assert out["ok"] and out["started"] and out["terminal"] == "konsole" and seen[0][0][:2] == ["konsole", "-e"]
    assert seen[0][1] == {"DISPLAY": ":9"}


def test_no_terminal_gives_the_command_to_copy_and_starts_nothing():
    seen = []
    out = lt.start({"kind": "file", "path": "/x/p.log"}, "t", which=lambda n: None, launch=lambda a, e: seen.append(a))
    assert out["ok"] is False and out["started"] is False and out["command"] == "tail -n 200 -F /x/p.log" and not seen


def _server(tmp_path, on=True):
    m = base.Machine(tmp_path, base.fresh_units(tmp_path / "install"))
    m.env.pop("CRISSA_PANEL_V2", None)
    if on:
        m.env["CRISSA_PANEL_V2"] = "1"
    log = m.state / "logs" / "pocket.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("a\nb\n")
    (m.state / "run").mkdir(exist_ok=True)
    (m.state / "run" / "procs.json").write_text(json.dumps({"children": {"pocket": {"name": "pocket", "log": str(log)}},
                                                             "launcher": {}}))
    m.env["CRISSA_PANEL_LOGTERM_RECORD"] = str(tmp_path / "rec.jsonl")
    return m, base.Server(m), log


def test_follow_command_and_terminal_over_http(tmp_path):
    m, s, log = _server(tmp_path)
    try:
        g = s.get("/v1/log-follow?unit=proc:pocket")
        assert g["ok"] and g["kind"] == "file" and g["end"] == 4 and g["lines"] == []
        log.write_text("a\nb\nc\n")
        assert s.get("/v1/log-follow?unit=proc:pocket&after=4")["lines"] == ["c"]
        assert s.get("/v1/log-command?unit=proc:pocket")["command"] == "tail -n 200 -F %s" % log
        assert s.get("/v1/log-follow?unit=lane:stt")["poll"] is True
        try:
            s.get("/v1/log-follow?unit=not-mine")
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 400
        code, out = s.post("/v1/log-terminal", {"unit": "proc:pocket", "command": "rm -rf /"})   # a page's text is never used
        rec = (tmp_path / "rec.jsonl").read_text() if (tmp_path / "rec.jsonl").exists() else ""
        if out.get("terminal"):
            assert code == 200 and "rm -rf" not in rec and str(log) in rec
        else:
            assert code == 409 and out["command"].startswith("tail -n 200 -F")      # no terminal on this machine: the copy answer
    finally:
        s.stop()


def test_off_there_are_no_routes(tmp_path):
    m, s, log = _server(tmp_path, on=False)
    try:
        for p in ("/v1/log-follow?unit=proc:pocket", "/v1/log-command?unit=proc:pocket"):
            try:
                s.get(p)
                assert False
            except urllib.error.HTTPError as e:
                assert e.code == 404
        code, out = s.post("/v1/log-terminal", {"unit": "proc:pocket"})
        assert code == 404
    finally:
        s.stop()
