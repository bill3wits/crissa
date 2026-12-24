"""The page stamp (b30 12-20, CRISSA_PAGE_DRAFT_STAMP): a page the brain composes and shows (display, what=artifact) is born DRAFT.

His words: 'draft in bold red somewhere before reviewed. Review takes it off' / 'we were supposed to have a draft stamp for when non
reviewed'. Until now only a filled FILE carried the stamp (review_stamp); on a composed page it was whatever the brain chose to write.

THE TOOL STAMPS, NOT THE BRAIN. At the brain's own display call the bridge works out the bar and hands it to the display tool as the call's
`page_stamp` argument (lib/crissa_display.plan puts it at the top of the body, after the page is sanitised, so Save HTML and Print keep
it). The kit's own pages (the blackboard, a folder's list, a document, the fill work page) never go through here.

THE RED BAR 'DRAFT - not yet checked' (the words and the red of review_stamp) is on every such page EXCEPT when the page names a file by its
exact name that is the agent's own CHECKED output with its record (<name>.review.json: status CHECKED, checked_file = that name, the date and
the count of figures traced); then the bar is the tool's own grey line, review_stamp.checked_text(date, figures), built from THE RECORD.
A page that also names a DRAFT file, a FAILED record, a CHECKED name with no record or a record that does not match gets the red bar. A record
that cannot be read: red. The brain's own look-alike label (a small element whose whole text is only a stamp phrase) is taken out by the
display tool, so the page never shows two stamps or a CHECKED the tool did not verify.
"""
from __future__ import annotations

import html as _html
import os
import re
from pathlib import Path

from . import review_stamp

ENV = "CRISSA_PAGE_DRAFT_STAMP"
BAR_ID = "crissa-page-stamp"
EXTS = "xlsx|xlsm|docx|dotx|md|txt|html|htm|csv|tsv|pdf|pptx"
_TAGGED_RE = re.compile(r"[A-Za-z0-9_][\w.()\-]*-(?:DRAFT|CHECKED|APPROVED)(?:-\d+)?\.(?:%s)\b" % EXTS, re.I)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_SCAN = 600

_LOG = {"fn": None}


def set_log(fn) -> None:
    """The bridge's own log writer (one 'page_stamp' row per stamped page); None = no log."""
    _LOG["fn"] = fn


def on(env=None) -> bool:
    """CRISSA_PAGE_DRAFT_STAMP (default 1; 0 = pages exactly as before)."""
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


# ---------------------------------------------------------------- the two bars (plain inline html: no script, no outside reference)
_PRINT = "-webkit-print-color-adjust:exact;print-color-adjust:exact;"


def draft_bar(variant: int = 1) -> str:
    """Variant 1 (default, his pick 12-20 'a1 and b are great'): a dark red bar with a red border and light red text. Variant 2: white bold on the red C00000 bar."""
    txt = _html.escape(review_stamp.DRAFT_TEXT)
    base = ("position:sticky;top:0;z-index:99;box-sizing:border-box;margin:0 0 16px;padding:10px 16px;text-align:center;"
            "font:700 18px/1.3 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;letter-spacing:.06em;" + _PRINT)
    if variant == 1:
        style = base + "background:#2B0A0A;color:#FF8A8A;border:3px solid #%s;" % review_stamp.DRAFT_RGB
    else:
        style = base + "background:#%s;color:#FFFFFF;border:3px solid #%s;" % (review_stamp.DRAFT_RGB, review_stamp.DRAFT_RGB)
    return '<div id="%s" data-stamp="draft" role="note" style="%s">%s</div>' % (BAR_ID, style, txt)


def checked_bar(lines: list[str]) -> str:
    """The tool's own grey line(s): QUIET_RGB text, not bold, on a light strip so the grey stays readable on the dark page."""
    style = ("box-sizing:border-box;margin:0 0 16px;padding:8px 16px;text-align:center;background:#E6E6E6;color:#%s;font-weight:400;"
             "font:400 15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;border:1px solid #%s;" % (review_stamp.QUIET_RGB, review_stamp.QUIET_RGB)) + _PRINT
    body = "<br>".join(_html.escape(x) for x in lines)
    return '<div id="%s" data-stamp="checked" role="note" style="%s">%s</div>' % (BAR_ID, style, body)


# ---------------------------------------------------------------- the evidence
def _cleared(p: Path):
    """(date, figures) when p is the agent's own CHECKED output whose record says so, else None."""
    from . import review_call
    if review_stamp.tag_of(p.name) != "CHECKED":
        return None
    rec = review_call.load_record(p)
    if not isinstance(rec, dict) or not review_call._is_own_output(p):
        return None
    if str(rec.get("status") or "") != "CHECKED" or str(rec.get("checked_file") or "") != p.name:
        return None
    date, n = str(rec.get("checked_on") or ""), rec.get("traced")
    if not _DATE_RE.match(date) or isinstance(n, bool) or not isinstance(n, int) or n < 0:
        return None
    return date, n


def _own_files(out_dir: Path) -> list[Path]:
    """The deliverables in the outputs folder (it and one level of folders): files with a tag in the name or a record beside them."""
    found: list[Path] = []
    try:
        level = [out_dir] + [d for d in sorted(out_dir.iterdir()) if d.is_dir()][:60]
        for d in level:
            for f in sorted(d.iterdir()):
                if len(found) >= MAX_SCAN:
                    return found
                if f.is_file() and not f.name.endswith(".review.json") and (review_stamp.tag_of(f.name) or f.with_name(f.stem + ".review.json").is_file()):
                    found.append(f)
    except OSError:
        pass
    return found


def decide(title: str, html: str, out_dir: Path | None = None) -> dict:
    """{'stamp': 'draft' | 'checked', 'file': the file named ('' for none), 'lines': [...] for a checked page}. Never raises (an error = draft)."""
    try:
        if out_dir is None:
            from .local_docs import _outputs_dir
            out_dir = _outputs_dir()
        text = _html.unescape(str(title or "") + "\n" + str(html or ""))
        named = [f for f in _own_files(out_dir) if f.name in text]
        left = text
        for f in sorted(named, key=lambda x: -len(x.name)):
            left = left.replace(f.name, " ")
        stray = _TAGGED_RE.search(left)                       # a tagged name nothing in the outputs folder backs: untrusted
        good, bad = [], []
        for f in named:
            c = _cleared(f)
            (good if c else bad).append((f, c))
        if good and not bad and not stray:
            lines = [review_stamp.checked_text(c[0], c[1]) for _f, c in good[:3]]
            return {"stamp": "checked", "file": good[0][0].name, "lines": lines}
        first = (bad[0][0].name if bad else (stray.group(0) if stray else (good[0][0].name if good else "")))
        return {"stamp": "draft", "file": first, "lines": []}
    except Exception:  # noqa: BLE001 - the record cannot be read: red
        return {"stamp": "draft", "file": "", "lines": []}


def apply(args: dict, *, variant: int = 1, out_dir: Path | None = None) -> dict:
    """The brain's display args -> the args the display tool gets. Only what='artifact' (or html with no what) is stamped; the brain's own
    `page_stamp` key is always taken off (the tool alone says what a page is). With the switch off the page is exactly as before."""
    if not isinstance(args, dict):
        return args
    out = {k: v for k, v in args.items() if k != "page_stamp"}
    what = str(out.get("what") or "").strip().lower()
    is_art = what == "artifact" or (not what and out.get("html") and not (out.get("url") or out.get("query") or out.get("text")))
    html = str(out.get("html") or out.get("text") or "").strip()
    if not on() or not is_art or not html:
        return out
    verdict = decide(str(out.get("title") or ""), html, out_dir)
    bar = checked_bar(verdict["lines"]) if verdict["stamp"] == "checked" else draft_bar(variant)
    try:
        from . import display_call
        removed = display_call._lib().strip_stamp_labels(html)[1]
    except Exception:  # noqa: BLE001
        removed = 0
    out["page_stamp"] = {"bar": bar}
    row = {"event": "page_stamp", "stamp": verdict["stamp"], "file": verdict["file"][:120], "labels_removed": removed}
    try:
        fn = _LOG["fn"]
        if fn is not None:
            fn(row)
    except Exception:  # noqa: BLE001
        pass
    return out
