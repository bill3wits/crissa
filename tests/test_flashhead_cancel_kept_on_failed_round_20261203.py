"""A cancel survives a failed round with the drawing service (2026-12-03 review of 1.0.23, lib/flashhead_live.py pump: a round that
failed put its sound rows and its ended lines back for the next round, but dropped the cancels, so a line cut on the air could go on
being drawn - card time for a line nobody hears). A fake service and clock; no card."""
from __future__ import annotations

import flashhead_live as FL


class Svc:
    def __init__(self):
        self.posts: list = []
        self.fail_cancel = 1

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        return {"line": None, "fps": 25.0, "pictures": []}

    def post(self, path, body):
        if path == "/line/cancel" and self.fail_cancel:
            self.fail_cancel -= 1
            raise OSError("connection reset")
        self.posts.append((path, body.get("line")))
        return {"ok": True}


def test_a_cancel_whose_post_failed_is_sent_at_the_next_round(tmp_path):
    t = [1000.0]
    svc = Svc()
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=lambda: t[0])
    with live._lock:
        live._cancel.extend(["r1-0-p1", "r1-0-p2"])
    live.pump()                                          # the first cancel's post fails: the round fails
    assert live._up is False and svc.posts == []
    t[0] += FL.RETRY_S + 1
    live.pump()
    assert ("/line/cancel", "r1-0-p1") in svc.posts and ("/line/cancel", "r1-0-p2") in svc.posts
    assert [p for p in svc.posts if p[0] == "/line/cancel"].count(("/line/cancel", "r1-0-p1")) == 1


def test_a_cancel_already_told_is_not_told_twice(tmp_path):
    t = [1000.0]
    svc = Svc()
    svc.fail_cancel = 0
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=lambda: t[0])
    with live._lock:
        live._cancel.append("r2-0-p1")
        live._ended.append("r2-0-p1")
    orig = svc.post

    def post(path, body):                                # the cancel lands, then the round fails on the next post
        if path == "/line/let_go" or path == "/line/end":
            raise OSError("gone")
        return orig(path, body)
    svc.post = post
    live.pump()
    t[0] += FL.RETRY_S + 1
    svc.post = orig
    live.pump()
    assert svc.posts.count(("/line/cancel", "r2-0-p1")) == 1
