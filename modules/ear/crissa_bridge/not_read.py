"""The papers a fill or review job did NOT read (b31 12-27, S100 mend 1, point 6; kill switch CRISSA_FILL_NOT_READ_SAID, default 1).

A job reads at most eight papers of a folder, its facts text has a cap, and a paper can be unreadable or of a kind no reader takes. Before
this, the papers left out were left out in silence: the draft, the done line and the review said nothing. Now the job RECORDS them
(`not_read`: a name and a reason, the reason one fixed word of REASONS) on every road (typed, bulk, short), and the kit's OWN words say so:
(a) a footnote line on the draft's Notes block, (b) the done line, (c) the review cannot stamp the draft CHECKED while one is recorded.
Values: 1 = acts; report = the old behaviour and one 'fill_not_read_would' log row; 0 = nothing recorded, nothing said.
The text the BRAIN sees (the facts block) is not changed by this switch."""
import os
from pathlib import Path

NOT_READ_ENV = "CRISSA_FILL_NOT_READ_SAID"
ENV = NOT_READ_ENV
REASONS = ("limit", "cap", "part", "unreadable", "unsupported", "no_text", "held", "timeout", "error", "attachment_not_opened", "not_named")      # the closed set: a reason is one of these words, never free text


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(NOT_READ_ENV, "1")).strip().lower()
    return "0" if v in ("0", "off", "false", "no", "") else ("report" if v == "report" else "1")


def on(env=None) -> bool:
    return mode(env) == "1"


def entry(name, why: str, share: str = "", sha: str = "") -> dict:
    e = {"name": Path(str(name or "?")).name, "why": why if why in REASONS else "unreadable"}
    if sha:
        e["sha"] = str(sha)[:64]                           # the paper's bytes (b31 S108 mend 6): "the same paper" is name AND bytes
    if share:
        e["share"] = str(share)[:60]                      # 'part': how much was read, as 'N of M facts'
    return e


def merge(*lists) -> list:
    """One entry per paper name (the first reason stays), in the order met."""
    out, seen = [], set()
    for lst in lists:
        for x in lst or []:
            if isinstance(x, dict) and str(x.get("name") or "") and x["name"] not in seen:
                seen.add(x["name"])
                out.append(entry(x["name"], str(x.get("why") or ""), str(x.get("share") or ""), str(x.get("sha") or "")))
    return out


def add_limit(args: dict, names, why: str = "limit") -> None:
    """The papers beyond the job's limit, put on the job's args (they travel with the job to its fill step)."""
    if not isinstance(args, dict) or not names:
        return
    args["not_read"] = merge(args.get("not_read"), [entry(n, why) for n in names])


def why_of_error(err: str) -> str:
    t = str(err or "").lower()
    if "time limit" in t:
        return "timeout"
    if "no readable text" in t or "needs ocr" in t:
        return "no_text"
    return "unsupported" if any(w in t for w in ("unsupported", "not a kind", "cannot read this kind", "not supported")) else "unreadable"


def _facts(n: int) -> str:
    return "%d fact%s" % (n, "" if n == 1 else "s")


def read_whole(d: dict) -> set:
    """(b31 S108 mend 5/6.) {(name, sha)} of the papers THIS job read whole: the helper's own counts (every part answered, none cut, no facts dropped by
    the cap at CRISSA_READER_CUT = 1, no error, text found). sha is the paper's bytes ('' for a record from before the hash)."""
    from . import reader_cut as _rcm
    out = set()
    for doc in (d or {}).get("docs") or []:
        if not isinstance(doc, dict) or doc.get("no_text") or str(doc.get("error") or "").strip():
            continue
        parts, answered = int(doc.get("parts") or 0), int(doc.get("answered") or 0)
        dropped = int(doc.get("dropped") or 0) if _rcm.mode() == "1" else 0
        if parts and answered >= parts and not int(doc.get("cut_parts") or 0) and not dropped and not doc.get("cut"):
            out.add((Path(str(doc.get("file") or "?")).name, str(doc.get("sha") or "")))
    return out


def reopened(entries, d: dict) -> list:
    """(b31 S108 mend 6.) The held record's not-read entries whose paper this job read WHOLE: same name and, when both carry the bytes, the same bytes.
    A paper that was not read whole and is read whole later re-opens every row that was filled while it was not whole."""
    whole = read_whole(d)
    out = []
    for x in entries or []:
        if not isinstance(x, dict):
            continue
        if any(x.get("name") == n and (not x.get("sha") or not h or x.get("sha") == h) for n, h in whole):
            out.append(x)
    return out


def of_job(d: dict, args: dict, sent_text: str = "") -> list:
    """Everything this job did not read: the limit's (on the args), a paper whose reader failed, a paper whose facts were cut away by the
    facts cap (its DOCUMENT line is not in the text that was sent, and that text ends in a cut)."""
    out = [x for x in (args or {}).get("not_read") or [] if isinstance(x, dict)]
    docs = [x for x in (d or {}).get("docs") or [] if isinstance(x, dict)]
    for doc in docs:
        err = str(doc.get("error") or "").strip()
        parts, answered = int(doc.get("parts") or 0), int(doc.get("answered") or 0)
        if doc.get("no_text"):                              # S103: the reader's own count of recognised characters was 0 (an OCR page that found nothing)
            out.append(entry(doc.get("file"), "no_text"))
        elif parts:                                           # the helper's own numbers decide, never a sentence
            from . import reader_cut as _rcm
            cut_p = int(doc.get("cut_parts") or 0)
            dropped = int(doc.get("dropped") or 0) if _rcm.mode() == "1" else 0     # S103 mend 2: the cap's drops mark a paper ONLY at CRISSA_READER_CUT = 1
            if answered >= parts and not dropped:
                continue                                    # every part answered: read (a cover letter that holds nothing is read)
            if answered >= parts:                           # every part answered whole, but the facts cap dropped some (at 1)
                out.append(entry(doc.get("file"), "part", "%s dropped by the cap" % _facts(dropped), doc.get("sha") or ""))
            elif not answered and not cut_p:
                out.append(entry(doc.get("file"), "error", "", doc.get("sha") or ""))
            else:                                           # parts left out or cut: how many were whole (and the facts the cap dropped)
                out.append(entry(doc.get("file"), "part", "%d of %d parts%s%s" % (answered, parts, " whole" if cut_p else "", ("; %s dropped" % _facts(dropped)) if dropped else ""), doc.get("sha") or ""))
        elif err and not (doc.get("facts") or doc.get("calcs")):
            out.append(entry(doc.get("file"), why_of_error(err)))      # a paper that never got to its parts (refused, no text, time limit, not found)
    for doc in docs:                                        # S103 mend 1: a paper inside a mail that nobody read
        for att in doc.get("attachments") or []:
            out.append(entry("%s (in %s)" % (str(att)[:100], Path(str(doc.get("file") or "?")).name), "attachment_not_opened"))
    for h in (d or {}).get("held") or []:                  # a paper the helpers never started (held for heat)
        if isinstance(h, dict) and str(h.get("document") or "").strip():
            out.append(entry(h["document"], "held"))
    if sent_text and "[cut]" in sent_text:
        for doc in docs:
            n = Path(str(doc.get("file") or "?")).name
            facts = [f for f in doc.get("facts") or [] if isinstance(f, dict)]
            if not facts:
                continue
            if ("DOCUMENT " + n) not in sent_text and ("/" + n) not in sent_text:
                out.append(entry(n, "cap"))
                continue
            seen = sum(1 for f in facts if ("- %s = " % f.get("fact")) in sent_text)
            if seen < len(facts):
                out.append(entry(n, "part", "%d of %d facts" % (seen, len(facts))))
    return merge(out)


PLAIN = {"limit": "over the eight-paper limit", "cap": "left out by the length limit", "part": "read in part", "unreadable": "could not be read",
         "unsupported": "a kind the kit does not read", "no_text": "no readable text", "held": "held back for heat", "timeout": "ran out of time",
         "error": "no part was answered", "attachment_not_opened": "a paper inside a mail, not opened", "not_named": "not among the papers named for this job"}          # the codes stay in the record; the sheet says it in plain words


def footnote(nr: list) -> str:
    """The line on the draft's Notes block (plain words; the record keeps the codes)."""
    if not nr:
        return ""
    items = ["%s (%s)" % (x["name"], PLAIN.get(x["why"], x["why"]) + (", " + x["share"] if x.get("share") else "")) for x in nr]
    head = "* Not read: %d paper%s of the folder %s not read for this draft: " % (len(nr), "" if len(nr) == 1 else "s", "was" if len(nr) == 1 else "were")
    keep, used = [], len(head) + 40                       # the sheet's note is cut at 600 characters: whole names, then 'and N more'
    for it in items:
        if used + len(it) + 2 > 580 and keep:
            break
        keep.append(it)
        used += len(it) + 2
    rest = len(items) - len(keep)
    return head + "; ".join(keep) + ("; and %d more." % rest if rest else ".")


def done_tail(nr: list) -> str:
    """The kit's own done line: how many were not read (the names are on the draft)."""
    if not nr:
        return ""
    return " %d paper%s not read (named on the draft)." % (len(nr), " was" if len(nr) == 1 else "s were")


def count_phrase(nr: list) -> str:
    """The count as a clause for the done line, placed BEFORE any list that the queue's 400-character cut could take."""
    if not nr:
        return ""
    return "%d paper%s not read (named on the draft)" % (len(nr), " was" if len(nr) == 1 else "s were")


def flag(nr: list) -> str:
    return "NOT READ: %d paper%s of the folder %s not read, so the draft cannot be CHECKED: %s" % (
        len(nr), "" if len(nr) == 1 else "s", "was" if len(nr) == 1 else "were", ", ".join(x["name"] for x in nr[:12]))


def log(event: str, **kw) -> None:
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn(dict(event=event, **kw))
    except Exception:  # noqa: BLE001
        pass
