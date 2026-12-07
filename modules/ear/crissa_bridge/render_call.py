"""render: her tool for the Render page (build 26; lib/crissa_render_page.py, the page /render). DARK: offered only with
CRISSA_RENDER_PAGE=1.

FOUR VERBS (and arm): make (a new version from her prompt, with one line of why), again (same prompt, a new try), change
(add his critique to the prompt and make the next one), keep (keep the version he likes). Each call posts to the player's
POST /v1/render and every version lands on the page's strip, where he can watch and judge it.

Alone in the dark (the page is not open): she asks him once a session before she makes pictures on her own, and keeps a
daily limit; `arm` is the answer to that ask, called only after he said yes."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

NAME = "render"
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": ("Make pictures on your Render page, where he can watch every version. verb=make: a new picture from "
                    "prompt (write the prompt yourself, and one short line in reason saying why you wrote it so). "
                    "verb=again: the same prompt, a new try. verb=change: add his critique (change) to the prompt and "
                    "make the next version. verb=keep: keep a version he liked (n, or the newest). verb=arm: only after "
                    "he said yes to you making pictures on your own this session."),
    "parameters": {"type": "object", "properties": {
        "verb": {"type": "string", "enum": ["make", "again", "change", "keep", "arm"]},
        "prompt": {"type": "string", "description": ("make: what to draw, in plain words, the medium FIRST "
                                                    "('Photograph of a desk by a window ...', 'Watercolor of ...'), never "
                                                    "as a last word")},
        "reason": {"type": "string", "description": "make: one short line, why you wrote the prompt this way"},
        "change": {"type": "string", "description": "change: his critique, in his words"},
        "n": {"type": "integer", "description": "keep: the version's number"},
        "samples": {"type": "integer", "description": "make, optional: 4 for four small candidates to choose from"},
    }, "required": ["verb"]}}}
GLOSS = "render (make pictures on your Render page: make, again, change, keep)"


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_RENDER_PAGE", "0")).strip().lower() in ("1", "true", "yes", "on")


def creative_on(env=None) -> bool:
    """CRISSA_RENDER_CREATIVE=1 (default off): her creative briefs are filed on the Render page."""
    e = os.environ if env is None else env
    return on(env) and str(e.get("CRISSA_RENDER_CREATIVE", "0")).strip().lower() in ("1", "true", "yes", "on")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def body_of(args: dict) -> dict:
    """The POST body for one call. Pure."""
    a = args if isinstance(args, dict) else {}
    verb = str(a.get("verb") or "").strip().lower()
    b = {"action": verb, "by": "crissa"}
    if verb == "make":
        b["brief"] = str(a.get("prompt") or "")[:1200]
        if a.get("reason"):
            b["reason"] = str(a["reason"])[:200]
        if a.get("samples"):
            b["samples"] = int(a["samples"])
    elif verb == "change":
        b["change"] = str(a.get("change") or "")[:600]
    elif verb == "keep" and a.get("n") is not None:
        b["n"] = int(a["n"])
    return b


def words_of(got: dict) -> str:
    """What the tool answers her, in plain words. Pure."""
    if not isinstance(got, dict):
        return "The Render page did not answer."
    if got.get("ask"):
        return "Ask him first: " + str(got.get("error") or "")
    if not got.get("ok"):
        return "Not made: " + str(got.get("error") or "no reason given")
    if got.get("queued"):
        return ("Drawing it now on %s; it lands on the Render page when done (one job, then the engine stops)."
                % (got.get("engine") or "the engine"))
    if got.get("filed"):
        return "Filed the brief on the Render page (%s); he can make it from there." % got["filed"]
    if got.get("made"):
        n = got["made"]
        return ("Made version %d. It is on the Render page." % n[0]) if len(n) == 1 else \
            ("Made %d candidates (%s). He can pick one on the Render page." % (len(n), ", ".join(map(str, n))))
    if got.get("kept"):
        return "Kept version %d in his renders folder." % got["kept"]
    return str(got.get("note") or "Done.")


def file_brief(args: dict, conductor_url: str, *, post=None, timeout: float = 10.0) -> str:
    """HER CREATIVE BRIEF ON THE PAGE (CRISSA_RENDER_CREATIVE on the player): a `creative` tool call files its brief in
    the Render page's inbox (POST action "file"), so the page shows it; nothing is drawn until it is used there. The
    tool keeps its own answer; this adds one line. Returns the words for her ('' with the switch off: nothing posted).
    His own creative tool (a house-only overlay) needs no call: it writes <state home>/creative/jobs/*.json, which the
    page reads itself."""
    if not creative_on():
        return ""
    a = args if isinstance(args, dict) else {}
    body = {"action": "file", "by": "crissa", "brief": str(a.get("brief") or a.get("prompt") or "")[:1200]}
    for k in ("kind", "size", "job"):
        if a.get(k):
            body[k] = str(a[k])[:120]
    return _post(body, conductor_url, post, timeout)


def run(name: str, args: dict, conductor_url: str, *, post=None, timeout: float = 30.0) -> str:
    body = body_of(args)
    if body["action"] not in ("make", "again", "change", "keep", "arm"):
        return "render: verb is make, again, change, keep or arm."
    return _post(body, conductor_url, post, timeout)


def _post(body: dict, conductor_url: str, post, timeout: float) -> str:
    url = str(conductor_url or "").rstrip("/") + "/v1/render"
    if post is not None:
        return words_of(post(url, body))
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:      # noqa: S310  her own player, loopback
            got = json.loads(r.read(200000).decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        try:
            got = json.loads(e.read().decode("utf-8", "replace") or "{}")
        except ValueError:
            got = {"ok": False, "error": "HTTP %d" % e.code}
    except Exception as e:  # noqa: BLE001
        got = {"ok": False, "error": "the player did not answer (%s)" % type(e).__name__}
    return words_of(got)
