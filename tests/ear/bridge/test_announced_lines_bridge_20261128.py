"""Announced lines, the bridge's half (2026-11-28, build 23; share CONTRACT-20261128-announced-lines-and-queue.md).
EAR_BRIDGE_ANNOUNCED=1: one name per piece for life (r<boot>-<token>-p<order>, passed as --fh-line), and every name handed
out under an older token and not fully said is cancelled by name at the player on a cut. Off = today's command, byte for
byte. Nothing is spawned: Popen is a fake."""
from __future__ import annotations

from crissa_bridge import ear_bridge as B

LOG: list = []


class _Proc:
    def __init__(self, rc=None):
        self.rc, self.pid = rc, 4242

    def poll(self):
        return self.rc


def _setup(monkeypatch, on: bool):
    cmds = []

    def fake_popen(cmd, **kw):
        cmds.append(list(cmd))
        return _Proc()
    monkeypatch.setattr(B.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(B, "_log", lambda ev: LOG.append(ev))
    LOG.clear()
    B.FH_NAMES["seq"].clear()
    B.FH_NAMES["out"].clear()
    if on:
        monkeypatch.setenv("EAR_BRIDGE_ANNOUNCED", "1")
    else:
        monkeypatch.delenv("EAR_BRIDGE_ANNOUNCED", raising=False)
    return cmds


def test_off_is_todays_command(monkeypatch):
    cmds = _setup(monkeypatch, on=False)
    monkeypatch.setattr(B, "_cancel_token", 7)
    B._spawn_speak("Hello there.", "crissa")
    B._spawn_speak("Held.", "crissa", hold=True, release_at=123.4)
    assert "--fh-line" not in cmds[0] and "--fh-line" not in cmds[1]
    assert cmds[0][:4] == [B.SPEAK_PYTHON, str(B.HOUSE_SPEAK), "--voice", "crissa"]
    assert cmds[1][-3:] == ["--prepare-hold", "--expect-release-at", "123.400"]
    assert B.FH_NAMES["out"] == [] and B.FH_NAMES["seq"] == {}


def test_on_names_each_piece_of_a_turn_in_order(monkeypatch):
    cmds = _setup(monkeypatch, on=True)
    monkeypatch.setattr(B, "_cancel_token", 7)
    B._spawn_speak("One.", "crissa")
    B._spawn_speak("Two.", "crissa", hold=True, release_at=5.0)
    boot = B.FH_NAMES["boot"]
    names = [c[c.index("--fh-line") + 1] for c in cmds]
    assert names == ["r%d-7-p1" % boot, "r%d-7-p2" % boot]
    assert [e["name"] for e in B.FH_NAMES["out"]] == names


def test_a_cut_cancels_every_unsaid_name_of_the_older_turn(monkeypatch):
    _setup(monkeypatch, on=True)
    monkeypatch.setattr(B, "_cancel_token", 3)
    B._spawn_speak("Said.", "crissa")
    B._spawn_speak("Playing.", "crissa")
    B._spawn_speak("Prespoken.", "crissa")
    out = B.FH_NAMES["out"]
    out[0]["proc"] = _Proc(rc=0)          # said to its end
    out[1]["proc"] = _Proc(rc=None)       # on the air
    out[2]["proc"] = _Proc(rc=-15)        # killed before it was heard
    posted = []
    gone = B.fh_cancel_older(4, "interrupt", post=posted.append)
    boot = B.FH_NAMES["boot"]
    assert gone == ["r%d-3-p2" % boot, "r%d-3-p3" % boot]
    assert posted == [{"line": n, "state": "cancelled"} for n in gone]
    assert B.FH_NAMES["out"] == [] and LOG[-1]["event"] == "fh_cancel"


def test_the_current_turns_names_are_kept(monkeypatch):
    _setup(monkeypatch, on=True)
    monkeypatch.setattr(B, "_cancel_token", 5)
    B._spawn_speak("Now.", "crissa")
    assert B.fh_cancel_older(5, post=lambda b: None) == [] and len(B.FH_NAMES["out"]) == 1


def test_a_new_turn_cancels_the_old_turns_leftovers_at_its_first_piece(monkeypatch):
    _setup(monkeypatch, on=True)
    monkeypatch.setattr(B, "_cancel_token", 1)
    B._spawn_speak("Old.", "crissa")
    posted = []
    monkeypatch.setattr(B, "fh_cancel_older", (lambda real: (lambda tok, why="", post=None: real(tok, why, post=posted.append)))(B.fh_cancel_older))
    monkeypatch.setattr(B, "_cancel_token", 2)              # a spec restart moved the token without a cut
    B._spawn_speak("New.", "crissa")
    assert posted and posted[0]["line"].endswith("-1-p1")


def test_off_cancels_nothing(monkeypatch):
    _setup(monkeypatch, on=False)
    B.FH_NAMES["out"].append({"name": "x", "token": 1, "t": 0, "proc": _Proc()})
    assert B.fh_cancel_older(9, post=lambda b: None) == []


def test_the_announce_url_is_the_players():
    assert B._announce_url().endswith("/v1/flashhead/announce")
    assert "/v1/mouth" not in B._announce_url()
