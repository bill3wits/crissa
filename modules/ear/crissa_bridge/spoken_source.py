"""A spoken source is named by its publication alone (build 30, 12-22; EAR_BRIDGE_SPOKEN_SOURCE_NAME, default 1; 0 = the text of
before, bit for bit).

The User, 12-22, in a current-affairs conversation with web tools: "You could just summarize your sources, maybe not read the whole
citation for me." / "For you and me, you could just tell me the name of the publication." Read aloud, a full citation (title,
address, date) is long.

ONE sentence reaches the brain, and only on a turn where a web tool (web_search, web_read, web_read_deep) returned a result: it rides
on the LAST web result of the round that carried one, once per turn (the same road as the shown note: display_call.follow_up), never
in the standing system prompt. A turn that put a page on the screen or runs a document job never gets it (the answer goes to a shown
page or a written deliverable, where the full title, date and address belong).
"""
from __future__ import annotations

import os

ENV = "EAR_BRIDGE_SPOKEN_SOURCE_NAME"
WEB_TOOLS = ("web_search", "web_read", "web_read_deep")
SENTENCE = (" - When you say a fact from these results aloud, name its source by the publication's name alone, for example "
            "'according to Reuters'; the full title, date and address belong on a shown page or in a written document.")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def suffix_for(ran: list[dict], meta: dict | None = None, *, written: bool = False) -> dict:
    """{index in ran: SENTENCE} for the last web result of this round, or {}. Once per turn (meta['spoken_source_noted']);
    {} when a page was shown or a written deliverable is being made (`written`), or a web call failed to return a result."""
    if not on() or written:
        return {}
    if meta is not None and meta.get("spoken_source_noted"):
        return {}
    if any(c.get("shown_doc") or str(c.get("result") or "").startswith("shown") for c in ran):
        return {}
    last = None
    for i, c in enumerate(ran):
        if str(c.get("name") or "") in WEB_TOOLS and str(c.get("result") or "").strip() \
                and not str(c.get("result") or "").startswith("NOT DONE"):
            last = i
    if last is None:
        return {}
    if meta is not None:
        meta["spoken_source_noted"] = True
    return {last: SENTENCE}
