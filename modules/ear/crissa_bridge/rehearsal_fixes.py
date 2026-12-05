"""Build 25 item 24: three small fixes from the 12-03 demo rehearsal (RESULT-20261203-demo-rehearsal-findings.md).

Each has its own switch; code default OFF, the shipped defaults file turns each ON. The kill value is 0.

  EAR_BRIDGE_LEAD_IN_REST   (b) a reply that comes after a SCRIPTED lead-in ("Checking the lease for you.") is spoken
                            whole when it does not begin with that lead-in. 1.0.23's rule matched every reply to the
                            clause on the air; a failed match was silence (`rest_empty`).
  EAR_BRIDGE_SAVE_CLAIM     (c) "I've noted ..." / "I've saved ..." with no remember call in the turn is not spoken as
                            done. The claim sentence is replaced by one honest line; the rest of the reply stands.
  EAR_BRIDGE_SERVING_NAME   (d) the model's serving label ('ops') is a machine key, not her name or brain: the model
                            line in her system text no longer hands it over as a name.
"""
from __future__ import annotations

import os
import re

LEAD_IN_ENV = "EAR_BRIDGE_LEAD_IN_REST"
SAVE_ENV = "EAR_BRIDGE_SAVE_CLAIM"
SERVING_ENV = "EAR_BRIDGE_SERVING_NAME"
OWN_CLAUSE_ENV = "EAR_BRIDGE_OWN_CLAUSE_ANSWER"


def _on(name: str) -> bool:
    return os.environ.get(name, "0").strip().lower() in ("1", "true", "yes", "on")


def lead_in_on() -> bool:
    return _on(LEAD_IN_ENV)


def save_claim_on() -> bool:
    return _on(SAVE_ENV)


def own_clause_on() -> bool:
    return _on(OWN_CLAUSE_ENV)


def serving_name_on() -> bool:
    return _on(SERVING_ENV)


# ---- (b) -------------------------------------------------------------------------------------------------------------

def _flat(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def rest_after_lead_in(reply: str, clause: str, intro_clause: str, rest: str) -> str:
    """`rest` as the caller found it; when it is empty, the reply is not, and the clause on the air IS the scripted
    lead-in (not the first words of her model's text), the whole reply: it is a new answer, not a continuation."""
    if not lead_in_on() or (rest or "").strip():
        return rest
    if not (reply or "").strip() or not (clause or "").strip():
        return rest
    if " ".join(clause.split()) != " ".join((intro_clause or "").split()):
        # her model's OWN clause: a reply that restates it (most of its words again) is never said twice; a reply that is
        # a different answer (demo run9: 'I'm looking for the lease.' then the lease's facts) is spoken whole
        cw = set(_flat(clause).split())
        if not own_clause_on() or not cw or len(cw & set(_flat(reply).split())) / len(cw) >= 0.5:
            return rest
    if _flat(reply) == _flat(clause):      # no answer of her own after the tools: the lead-in stood in as the reply
        return rest
    return str(reply)


# ---- (c) -------------------------------------------------------------------------------------------------------------

_CLAIM = re.compile(
    r"(?:\bi(?:'ve| have)\s+(?:just\s+)?(?:noted|saved|stored|jotted|written\s+(?:that|it|this)\s+down|remembered|"
    r"made\s+a\s+note|added\s+(?:that|it|this)\s+to\s+(?:my\s+)?(?:notes|memory)|kept\s+(?:that|it|this))"
    r"|\bi(?:'ll| will)\s+remember\s+(?:that|it|this)"
    r"|\b(?:noted|saved|stored)\s*[.!](?:\s|$)"
    r"|\bi(?:'ll| will)\s+(?:make\s+a\s+note|note\s+(?:that|it|this)))", re.I)
_SPLIT = re.compile(r"(?<=[.!?])\s+")
SAVE_NOTE = "I haven't saved that to memory yet; ask me to remember it and I'll store it."


def has_save_claim(text: str) -> bool:
    return bool(_CLAIM.search(text or ""))


def saved_in(tools_ran) -> bool:
    return any(str(n) in ("remember", "add_document") for n in (tools_ran or []))


def check_save_claim(text: str, tools_ran) -> tuple[str, bool]:
    """(text, changed). With the switch on, a sentence that claims a save while no remember / add_document call ran
    this turn is dropped and one plain line stands once at its end; a negative ("I haven't noted") is left alone."""
    if not save_claim_on() or not (text or "").strip() or saved_in(tools_ran):
        return text, False
    parts = _SPLIT.split(text.strip())
    keep, hit = [], False
    for p in parts:
        if _CLAIM.search(p) and not re.search(r"\b(?:not|n't|never|haven't|didn't)\b", p, re.I):
            hit = True
            continue
        keep.append(p)
    if not hit:
        return text, False
    return " ".join(keep + [SAVE_NOTE]).strip(), True


# ---- (d) -------------------------------------------------------------------------------------------------------------

# Serving labels: what a local engine is launched as (the house's brain is served as 'ops'), never what she is.
SERVING_NAMES = {"ops", "default", "main", "local", "model", "llm", "server", "served", "crew", "brain", "beast",
                 "chat", "assistant", "gpt", "test"}


def serving_names() -> set[str]:
    extra = {x.strip().lower() for x in os.environ.get("EAR_BRIDGE_SERVING_NAMES", "").split(",") if x.strip()}
    return SERVING_NAMES | extra


def is_serving_name(model: str) -> bool:
    m = str(model or "").strip().split("/")[-1].lower()
    return bool(m) and m in serving_names()


def serving_line(who: str) -> str:
    """The model line when the id is only a serving label."""
    return (" You run on a language model served by %s. Its serving label is a machine key, not a name: never say it "
            "as your name or your brain's name. If they ask which model you are, say only that you run on a language "
            "model on this computer and that you do not know its brand." % who)
