"""The team end (krew present) walks Crissa in, as the two-voice end does (H night 2026-11-09: Setup's end played
`v2-listen-screen (forced) (stay)` and skipped the entrance). Stubbed player."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import crissa_init as zi  # noqa: E402


def _stub(monkeypatch, enters=True):
    log = []
    monkeypatch.setattr(zi.crissa_home, "is_house", lambda *a, **k: False)
    monkeypatch.setattr(zi, "_crissa_enters", lambda rid, keep_line=False: log.append("enters") or enters)
    monkeypatch.setattr(zi, "_entrance_then_up", lambda *a, **k: log.append("up") or True)
    monkeypatch.setattr(zi, "host_leave", lambda *a, **k: log.append("leave"))
    monkeypatch.setattr(zi, "_land_on_listen", lambda: log.append("listen"))
    monkeypatch.setattr(zi, "wait_drawn", lambda *a, **k: log.append("drawn") or True)
    monkeypatch.setattr(zi, "_landing_key", lambda: "listen")
    return log


def test_the_team_end_walks_her_in_then_heads_up(monkeypatch):
    monkeypatch.delenv("CRISSA_TEAM_END_ENTRANCE", raising=False)
    log = _stub(monkeypatch)
    assert zi._team_lands("r1", True) == (True, True)
    assert log == ["enters", "up"], "the entrance first, then her heads-up loop, never the forced listen before it"


def test_a_walk_in_the_player_did_not_take_falls_back_to_the_landing(monkeypatch):
    log = _stub(monkeypatch, enters=False)
    assert zi._team_lands("r1", True) == (False, True)
    assert log == ["enters", "leave", "listen", "drawn"]


def test_the_kill_is_the_landing_by_hand_and_the_house_never_enters(monkeypatch):
    monkeypatch.setenv("CRISSA_TEAM_END_ENTRANCE", "0")
    log = _stub(monkeypatch)
    assert zi._team_lands("r1", True) == (False, True) and log == ["leave", "listen", "drawn"]
    monkeypatch.delenv("CRISSA_TEAM_END_ENTRANCE")
    log = _stub(monkeypatch)
    monkeypatch.setattr(zi.crissa_home, "is_house", lambda *a, **k: True)
    assert zi._team_lands("r1", True) == (False, True) and "enters" not in log


def test_a_text_only_end_has_no_entrance(monkeypatch):
    monkeypatch.delenv("CRISSA_TEAM_END_ENTRANCE", raising=False)
    log = _stub(monkeypatch)
    assert zi._team_lands("r1", False) == (False, False) and log == ["leave", "listen"]
