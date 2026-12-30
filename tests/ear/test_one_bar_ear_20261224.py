"""b31 12-24 L11, ONE BAR, THE EAR'S END (EAR_PRINT_IS_FACT = report (ships) | 1 | 0, place "one_bar").

The ear decides "this voice is the User's" once (id_matrix: 0.45 with its margin over any other voice) and writes that on the
stamp (`is_user`). It then posts the stamp to the camera side WITHOUT its verdict, and the camera side asks the score again
at its own 0.48 (crissa_presence/service.py, op user.voice): the same voice, a second bar. At 1 the post carries the ear's own
yes as `match`, so the camera side does not ask a second time; the ear's "not sure" and "no" are posted as today.
report and 0: the post is today's, byte for byte (the bridge's `one_bar` key on the turn's verdict is the report).
Stand-ins only: no microphone, no recogniser, no port."""
from __future__ import annotations

import json

import pytest

from crissa_ear import own_verdict as EV, presence as P, server

SW = "EAR_PRINT_IS_FACT"
PL = "EAR_PRINT_FACT_PLACES"


def _st(sim=0.477, is_user=True, pid="user", source="voice_emb"):
    return {"person_id": pid, "voice_emb_sim": sim, "source": source, "is_user": is_user}


@pytest.fixture
def clean(monkeypatch):
    for k in (SW, PL):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_the_ears_yes_is_sent_only_when_the_one_bar_is_armed():
    assert EV.stamp_match(_st(), {}) is None and EV.stamp_match(_st(), {SW: "report"}) is None
    assert EV.stamp_match(_st(), {SW: "0"}) is None
    assert EV.stamp_match(_st(), {SW: "1"}) is True
    assert EV.stamp_match(_st(), {SW: "1", PL: "one_bar"}) is True
    assert EV.stamp_match(_st(), {SW: "1", PL: "verdict,answer"}) is None, "a place not named stays as shipped"


@pytest.mark.parametrize("st", [_st(is_user=None), _st(is_user=False), _st(0.62, is_user=None), {}, None])
def test_only_the_ears_own_yes_is_sent_never_a_no(st):
    """Not sure and no are left to the camera side's own reading, as today: the one bar never refuses what passed before."""
    assert EV.stamp_match(st, {SW: "1"}) is None


def _sync_threads(monkeypatch, sent):
    class Now:
        def __init__(self, target=None, args=(), kwargs=None, daemon=None):
            self.go = lambda: target(*args, **(kwargs or {}))

        def start(self):
            self.go()
    monkeypatch.setattr(server.threading, "Thread", Now)
    monkeypatch.setattr(server, "post_user_voice", lambda *a, **k: sent.append((a, k)))
    monkeypatch.setattr(server, "_stamp_names_user", lambda pid: str(pid) == "user")


def test_the_post_is_as_shipped_while_the_switch_is_unset(clean):
    sent: list = []
    _sync_threads(clean, sent)
    server._maybe_post_voice_stamp({"stamp": _st()})
    assert sent == [(("user", 0.477), {})]


def test_at_1_the_post_carries_the_ears_yes_for_the_user(clean):
    sent: list = []
    _sync_threads(clean, sent)
    clean.setenv(SW, "1")
    server._maybe_post_voice_stamp({"stamp": _st()})
    assert sent == [(("user", 0.477), {"match": True})]


def test_at_1_another_name_or_no_verdict_is_posted_as_shipped(clean):
    sent: list = []
    _sync_threads(clean, sent)
    clean.setenv(SW, "1")
    server._maybe_post_voice_stamp({"stamp": _st(pid="dana")})
    server._maybe_post_voice_stamp({"stamp": _st(is_user=None)})
    server._maybe_post_voice_stamp({"stamp": _st(0.3, is_user=False)})
    assert [k for _a, k in sent] == [{}, {}, {}]


def test_the_body_names_a_match_only_when_one_is_given(monkeypatch):
    bodies: list = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def opener(req, timeout=None):
        bodies.append(json.loads(req.data.decode()))
        return Resp()
    monkeypatch.setattr(P, "POST_VOICE_STAMP", True)
    monkeypatch.setattr(P.urllib.request, "urlopen", opener)
    P.post_user_voice("user", 0.477)
    P.post_user_voice("user", 0.477, match=True)
    assert "match" not in bodies[0] and bodies[0] == {"op": "user.voice", "person_id": "user", "voice_emb_sim": 0.477,
                                                      "source": "crissa_ear"}
    assert bodies[1]["match"] is True and {k: v for k, v in bodies[1].items() if k != "match"} == bodies[0]


def test_the_camera_side_takes_a_match_it_is_given():
    """Where the second bar is read on that side, and that a given `match` goes before it (the text of the shipped file)."""
    from pathlib import Path
    src = (Path(server.__file__).resolve().parents[2] / "presence" / "crissa_presence" / "service.py").read_text(encoding="utf-8")
    i = src.index('thr = float(os.environ.get("HOUSE_USER_VOICE_MIN_SIM", "0.48"))')
    assert 'if body.get("match") is not None:' in src[i:i + 200]
