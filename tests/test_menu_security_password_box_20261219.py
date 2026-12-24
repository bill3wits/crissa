"""The glass menu's Security page: a level held by the login password (Double Secure) draws the password box.

The fault (12-19, live): the page showed the line about the login password and a Begin row, but no box; Begin did
nothing, because the secret page was asked without its password flag and then called a one-argument sender with two.
Held here without a window: the menu's own method is run on a stand-in that records what page was asked for.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import wall_qt_menu  # noqa: E402


class _Stand:
    def __init__(self):
        self.secret, self.sent = [], []

    def _show_secret(self, title, lines, go, password=False, named=False):
        self.secret.append({"title": title, "lines": list(lines), "go": go, "password": password, "named": named})

    def _send(self, plan):
        self.sent.append(plan)


def test_a_password_level_asks_for_the_password_box():
    s = _Stand()
    wall_qt_menu.MenuHost._security_choose(s, "double_secure", True)
    assert len(s.secret) == 1 and not s.sent
    page = s.secret[0]
    assert page["password"] is True and page["named"] is False


def test_begin_sends_the_typed_password_with_the_level():
    s = _Stand()
    wall_qt_menu.MenuHost._security_choose(s, "double_secure", True)
    s.secret[0]["go"]("typed-here")                     # what the page's Begin calls when only a password is asked
    assert s.sent == [{"kind": "post", "title": "Security",
                       "body": {"action": "security", "mode": "double_secure", "password": "typed-here",
                                "by": "the desk Wall"}}]


def test_a_level_without_a_password_is_sent_at_once():
    s = _Stand()
    wall_qt_menu.MenuHost._security_choose(s, "on", False)
    assert not s.secret
    assert s.sent == [{"kind": "post", "title": "Security",
                       "body": {"action": "security", "mode": "on", "by": "the desk Wall"}}]


def test_every_password_only_page_is_asked_with_its_flag():
    """A caller that hands the secret page a one-argument sender must ask for the password box (else Begin calls it with two)."""
    import ast
    tree = ast.parse((ROOT / "lib" / "wall_qt_menu.py").read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "_show_secret":
            kw = {k.arg: k.value for k in node.keywords}
            go = node.args[2] if len(node.args) > 2 else kw.get("go")
            if isinstance(go, ast.Lambda) and len(go.args.args) == 1:
                flag = node.args[3] if len(node.args) > 3 else kw.get("password")
                if not (isinstance(flag, ast.Constant) and flag.value is True):
                    bad.append(node.lineno)
    assert not bad, "secret page asked with a one-argument sender and no password box at line(s) %s" % bad
