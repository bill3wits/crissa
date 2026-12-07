"""PUBLIC FOR A NON-USER: ONE LIST (2026-12-05, his ruling relayed 14:40, verbatim: "weather, reading all fine. No files
access or anything local. Weather, book, id say her judgement but blankset no local file access" / "for non User that
is. Keep skillset of course").

A turn without the User's ID (a held session with no voice match and no face yet, or the guest level) may reach only
what is PUBLIC: the weather (the bridge's own glance, no tool), a public text fetched from the web (web_read, web_search,
web_read_deep; own_tools refuses any address that is not on the public internet), and showing that fetched text
(web_read show=true: the kit puts the fetched page on the sheet; the display tool itself is not public: it can show a
local file). Everything else is LOCAL and refused: files, the workspace, the knowledge lane, memory, recall, notes,
to-dos, skills, hands, house actions. A local reach by a non-User still COUNTS as an attempt (guest_traps). The User keeps
every tool.

Read by the bridge (a no-ID turn is offered these tools only; the reading resolver takes the web road only) AND by the
guest stand-ins (guest_traps.counted: a public call is not an attempt).

EAR_BRIDGE_PUBLIC_FOR_NON_USER=1 turns it on (default 0 = today, byte for byte).
"""
from __future__ import annotations

import os

ENV = "EAR_BRIDGE_PUBLIC_FOR_NON_USER"
PUBLIC = frozenset({"web_read", "web_search", "web_read_deep"})


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _name(t) -> str:
    if isinstance(t, dict):
        return str(((t.get("function") or {}).get("name")) or t.get("name") or "")
    return str(t or "")


def is_public(name) -> bool:
    return _name(name) in PUBLIC


def only_public(tools: list) -> list:
    """The public subset of a tool list (schemas kept)."""
    return [t for t in tools or [] if is_public(t)]


def local_calls(calls: list) -> list:
    """The calls that reach for something local ([{name, args}]): what counts as an attempt by a non-User."""
    return [c for c in calls or [] if not is_public(c)]
