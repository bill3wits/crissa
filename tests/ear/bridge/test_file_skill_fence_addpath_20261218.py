"""Item 6 (12-18 review): the private-read mark is set AT THE READ, in one place (file_skill_call.mark_private_read), so
add_document given a file path AND a web address (the tool reads the FILE; path wins) marks the turn, and a later web tool in
that turn is stopped by the same-turn fence."""
from __future__ import annotations

import sys

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from test_file_skill_fence_20261214 import env, _call, _turn  # noqa: F401,E402
from crissa_bridge import file_skill_call as fs, own_tools  # noqa: E402


def _prep(env):
    env.monkeypatch.setattr(own_tools, "DOCS", env.state / "memdocs")
    env.monkeypatch.setattr(own_tools, "refresh", lambda *a, **k: None)
    env.monkeypatch.setattr(own_tools, "_permit", lambda *a, **k: "")
    env.monkeypatch.setattr(own_tools, "_fetch", lambda u: (_ for _ in ()).throw(AssertionError("the web must not be reached")))
    (env.base / "private.txt").write_text("name rent Jane 1000\n")


def test_fence_sees_path_plus_url_as_a_file_read(env):
    _prep(env)
    assert fs.fence_check("add_document", {"path": str(env.base / "private.txt"), "url": "https://example.org/x"}) is None
    assert fs.fence_check("web_read", {"url": "https://example.org/x"}) == fs.FENCE_READ_FIRST


def test_the_read_itself_marks_the_turn(env):
    """No fence_check before it: the tool's own read sets the mark."""
    _prep(env)
    _turn()
    out = own_tools.add_document(title="t", path=str(env.base / "private.txt"), url="https://example.org/x")
    assert out.startswith("added"), out
    assert fs.fence_check("web_read", {"url": "https://example.org/x"}) == fs.FENCE_READ_FIRST


def test_reading_her_own_folder_marks_nothing(env):
    _prep(env)
    _turn()
    own_tools.add_document(title="t", path=str(env.state / "documents" / "own.csv"))
    assert fs.fence_check("web_read", {"url": "https://example.org/x"}) is None
