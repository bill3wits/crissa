"""Typed checklist rows under server-enforced JSON Schema (b31 G1b bench levers, all default '0').

Each lever is strictly decoupled behind its own literal switch (all default '0'; zero characters changed
anywhere when off; turning one on NEVER turns on another):
  - CRISSA_FILL_TYPED_ROWS=1       — appends addressed [SpanId]/[ChangeId] catalog + JSON Schema binding,
    decodes under XGrammar response_format, and renders deterministically.
  - CRISSA_FILL_PERIOD_JOIN_SUMS=1 — runs period-join calculator SUM lines in step_sums.
  - CRISSA_FILL_LIMIT_DIR_SECOND=1 — bench-only fail-closed second standard-only direction reading (never
    silent on failure; see review_call / verdict_checks).
  - CRISSA_FILL_SAVE_PROMPTS=1     — bench-only prompt capture beside .chain.json (NEVER forced by
    CRISSA_FILL_TYPED_ROWS; keeps Office mode Q2 clean).
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import helpers_call, local_docs, review_call, verdict_checks

FINDING_KINDS = ["meets", "does_not_meet", "not_stated"]
LIMIT_KINDS = ["at_most", "at_least", "more_than", "less_than"]

_ABBREV_END = re.compile(
    r"(?:^|[\s(\[])(?:s|sec|cl|art|no|nos|inc|corp|ltd|llc|llp|lp|mr|mrs|ms|dr|vs|v|etc|e\.g|i\.e|u\.s|p|pp|fig|est)\.$",
    re.I,
)
_MIN_SPAN_TOKENS = 4
_SPLIT_THRESHOLD = 280

SCHEMA_BINDING_NOTE = (
    " Reply with ONE JSON object matching the provided JSON Schema (keys row_1 .. row_N). "
    "For each row: pick 1 to 3 exact [SpanId] tags from ADDRESSED SOURCE SPANS in quote_span_ids "
    "(code splices the exact quoted text from those spans automatically; keep finding_analysis in plain prose using single quotes or paraphrases for quoted terms); "
    "set finding_kind (meets | does_not_meet | not_stated); "
    "fill limit_check (including one concrete example_value_that_meets and one example_value_that_fails in the limit's unit) "
    "when the row's printed standard states a numeric limit; "
    "fill deadline_date_iso (YYYY-MM-DD) when a date_add or working_day SUM gives a deadline for the row; "
    "fill rate_period_check when a Period join SUM applies to the row; "
    "set has_note=false and note=\"\" unless the row asks for an extra note."
)
SCHEMA_BINDING_CHANGE_NOTE = (
    " When the form has a change column, set has_change=true and list the exact [CHGn]/[CMTn] tags in change_ref_ids "
    "for every tracked change or comment touching the row's clause, or has_change=false and change_ref_ids=[] if unchanged."
)


def on(env=None) -> bool:
    """(CRISSA_FILL_TYPED_ROWS, code default '0'.) 1 = typed-row JSON schema + span IDs + deterministic render only."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FILL_TYPED_ROWS", "0")).strip().lower() in ("1", "true", "yes", "on")


def save_prompts_on(env=None) -> bool:
    """(CRISSA_FILL_SAVE_PROMPTS, code default '0'.) 1 = bench-only prompt capture; strictly independent of TYPED_ROWS."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FILL_SAVE_PROMPTS", "0")).strip().lower() in ("1", "true", "yes", "on")


def period_join_sums_on(env=None) -> bool:
    """(CRISSA_FILL_PERIOD_JOIN_SUMS, code default '0'.) 1 = compute and inject Period join SUM lines in step_sums."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FILL_PERIOD_JOIN_SUMS", "0")).strip().lower() in ("1", "true", "yes", "on")


def limit_dir_second_on(env=None) -> bool:
    """(CRISSA_FILL_LIMIT_DIR_SECOND, code default '0'.) 1 = bench-only fail-closed second standard-only direction call."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FILL_LIMIT_DIR_SECOND", "0")).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class SourceSpan:
    span_id: str
    doc_id: str
    doc_file: str
    doc_short: str
    clause_label: str
    place: str
    text: str
    is_struck: bool = False


@dataclass(frozen=True)
class RedlineItem:
    change_id: str
    doc_file: str
    what: str
    kind: str
    clause: str
    place: str
    whole: bool
    text: str
    on: str = ""
    author: str = ""


@dataclass
class SpanCatalog:
    docs: list[dict[str, Any]] = field(default_factory=list)
    spans: dict[str, SourceSpan] = field(default_factory=dict)
    span_order: list[str] = field(default_factory=list)
    changes: dict[str, RedlineItem] = field(default_factory=dict)
    change_order: list[str] = field(default_factory=list)
    multi_clause_docs: bool = False
    primary_doc_file: str = ""
    catalog_text: str = ""
    redline_text: str = ""


def _clean_doc_short(fname: str, label_info: dict[str, Any] | None) -> str:
    title = str((label_info or {}).get("title") or "").strip()
    if title and len(title) <= 44:
        if title.isupper():
            words = []
            for w in title.split():
                if w in ("NDA", "MSA", "SOW", "RFP", "LLC", "LLP", "LP", "INC", "IT", "IP"):
                    words.append(w)
                elif w.lower() in ("to", "of", "for", "and", "the", "in", "on", "a", "an") and words:
                    words.append(w.lower())
                else:
                    words.append(w.capitalize())
            return " ".join(words)
        return title
    stem = Path(fname).stem
    stem = re.sub(r"^\d+_", "", stem)
    short = stem.replace("_", " ").strip() or fname
    if len(short) > 36:
        short = short[:36].rsplit(" ", 1)[0].rstrip(" ,;:-") or short[:36]
    return short


def _split_verbatim_segments(text: str, threshold: int = _SPLIT_THRESHOLD) -> list[str]:
    cleaned = review_call.document_words_only(text)
    norm_lines = [" ".join(ln.split()) for ln in cleaned.splitlines() if ln.strip()]
    if not norm_lines:
        return []
    full = " ".join(norm_lines)
    if len(full) <= threshold:
        return [full] if len(review_call.quote_toks(full)) >= _MIN_SPAN_TOKENS else []

    raw_pieces: list[str] = []
    for ln in norm_lines:
        if len(ln) <= threshold:
            raw_pieces.append(ln)
            continue
        start, in_dq, i, n = 0, False, 0, len(ln)
        while i < n:
            ch = ln[i]
            if ch in ('"', "\u201c", "\u201d"):
                in_dq = not in_dq
            elif not in_dq and ch in (".", ";", "?", "!") and i + 1 < n and ln[i + 1].isspace():
                seg = ln[start : i + 1].strip()
                prev_ok = not _ABBREV_END.search(seg)
                nxt = ln[i + 1 :].lstrip()
                nxt_ok = bool(nxt) and (nxt[0].isupper() or nxt[0] in ('"', "'", "(") or nxt[0].isdigit())
                if prev_ok and nxt_ok and len(seg) >= 35:
                    raw_pieces.append(seg)
                    start = i + 1
                    while start < n and ln[start].isspace():
                        start += 1
                    i = start
                    continue
            i += 1
        tail = ln[start:].strip()
        if tail:
            raw_pieces.append(tail)

    if not raw_pieces:
        return [full] if len(review_call.quote_toks(full)) >= _MIN_SPAN_TOKENS else []

    merged: list[str] = []
    for piece in raw_pieces:
        if not merged:
            merged.append(piece)
        elif len(review_call.quote_toks(merged[-1])) < _MIN_SPAN_TOKENS or len(merged[-1]) < 30:
            merged[-1] = merged[-1] + " " + piece
        elif len(review_call.quote_toks(piece)) < _MIN_SPAN_TOKENS or len(piece) < 30:
            merged[-1] = merged[-1] + " " + piece
        elif len(merged[-1]) + 1 + len(piece) <= threshold:
            merged[-1] = merged[-1] + " " + piece
        else:
            merged.append(piece)

    parent_toks = review_call.quote_toks(full)
    verified = [
        seg for seg in merged
        if len(review_call.quote_toks(seg)) >= _MIN_SPAN_TOKENS
        and review_call._run_at(review_call.quote_toks(seg), parent_toks) >= 0
    ]
    return verified if verified else ([full] if len(parent_toks) >= _MIN_SPAN_TOKENS else [])


def build_catalog(
    reads: list[dict[str, Any]],
    template_path: str,
    roots: list[Path] | None,
    chain_data: dict[str, Any],
    read_as: list[str] | None = None,
) -> SpanCatalog:
    """Build deterministic span + redline catalog with reader markup stripped."""
    from . import job_chain

    units, _notes = review_call.source_units(list(reads or []), roots=roots, template_path=template_path)
    raw_spans = review_call.clause_spans(units)
    doc_labels = job_chain.doc_labels(chain_data)

    ordered = [Path(str(x.get("file") or "")).name for x in job_chain.ordered_docs(chain_data)]
    ordered = list(reversed(ordered))
    for fn in raw_spans:
        if fn not in ordered:
            ordered.append(fn)

    numbered_counts = {
        fn: sum(1 for sp in sps if str(sp.get("label") or "").strip())
        for fn, sps in raw_spans.items()
    }
    cat = SpanCatalog(
        multi_clause_docs=(sum(1 for n in numbered_counts.values() if n > 0) > 1),
        primary_doc_file=max(numbered_counts, key=lambda f: (numbered_counts[f], f), default=""),
    )

    catalog_lines = [
        "ADDRESSED SOURCE SPANS (each selectable span starts with [SpanId]; select exact SpanIds in quote_span_ids):"
    ]
    doc_idx = 0
    for fn in ordered:
        sps = raw_spans.get(fn)
        if not sps:
            continue
        doc_idx += 1
        did = f"D{doc_idx}"
        info = doc_labels.get(fn) or {}
        dshort = _clean_doc_short(fn, info)
        cat.docs.append({"doc_id": did, "file": fn, "short": dshort, "numbered_clauses": numbered_counts.get(fn, 0)})
        role_tag = " [numbered clauses]" if numbered_counts.get(fn, 0) > 0 else " [supporting document]"
        catalog_lines.append(f"\nDOCUMENT {did}: {fn} - {dshort}{role_tag}")

        used_base: dict[str, int] = {}
        for sp in sps:
            raw_label = str(sp.get("label") or "").strip()
            place = str(sp.get("place") or "").strip()
            cleaned_text = review_call.document_words_only(str(sp.get("text") or "")).strip()
            is_struck = "struck" in place.lower()
            if len(review_call.quote_toks(cleaned_text)) < _MIN_SPAN_TOKENS:
                clean_head = " ".join(cleaned_text.split())
                if clean_head:
                    catalog_lines.append(f"  -- heading (not selectable){' [STRUCK]' if is_struck else ''}: {clean_head} --")
                continue

            base_key = raw_label or "open"
            used_base[base_key] = used_base.get(base_key, 0) + 1
            suffix = f"~{used_base[base_key]}" if used_base[base_key] > 1 else ""
            segs = _split_verbatim_segments(cleaned_text)
            for si, seg in enumerate(segs, 1):
                sid = f"{did}:{base_key}{suffix}" if len(segs) == 1 else f"{did}:{base_key}{suffix}#{si}"
                cat.spans[sid] = SourceSpan(
                    span_id=sid, doc_id=did, doc_file=fn, doc_short=dshort,
                    clause_label=raw_label, place=place, text=seg, is_struck=is_struck,
                )
                cat.span_order.append(sid)
                meta = [f"clause {raw_label}" if raw_label else "opening/text"]
                if is_struck:
                    meta.append("STRUCK OUT BY TRACKED CHANGE")
                catalog_lines.append(f"[{sid}] ({'; '.join(meta)}) {seg}")

    cat.catalog_text = "\n".join(catalog_lines)

    said = [str(x) for x in (read_as or []) if isinstance(x, str)]
    rl_lines_out: list[str] = []
    done_rl: set[str] = set()
    chg_n = cmt_n = 0
    for ev in reads or []:
        p, err = review_call.resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
        if err or p is None or p.suffix.lower() != ".docx" or p.name in done_rl:
            continue
        done_rl.add(p.name)
        rl = local_docs.docx_redline(p)
        if not rl or (not rl.get("changes") and not rl.get("comments")):
            continue
        if said and not any(x.startswith(p.name + ":") and "listed for the fill" in x for x in said):
            continue
        _raw_rl, got = helpers_call.redline_lines(p.name, rl)
        if not got:
            continue
        rl_lines_out.append(f"TRACKED CHANGES AND COMMENTS IN {p.name} (select [CHGn]/[CMTn] in change_ref_ids):")
        for c in (rl.get("changes") or [])[: got.get("changes", 0)]:
            chg_n += 1
            cid = f"CHG{chg_n}"
            place_s = str(c.get("place") or c.get("clause") or "")
            kind_s = str(c.get("kind") or "")
            whole_b = bool(c.get("whole"))
            text_s = helpers_call._rl_cut(c.get("text"))
            where_s = f"clause {place_s}" if place_s else "opening"
            what_s = kind_s.upper() + (" (WHOLE CLAUSE STRUCK OUT; NOT IN ACCEPTED TEXT)" if whole_b and kind_s == "deleted" else "")
            rl_lines_out.append(f'[{cid}] [{where_s}] {what_s}: "{text_s}"')
            cat.changes[cid] = RedlineItem(
                change_id=cid, doc_file=p.name, what="change", kind=kind_s,
                clause=str(c.get("clause") or ""), place=place_s, whole=whole_b,
                text=str(c.get("text") or ""), author=str(c.get("author") or ""),
            )
            cat.change_order.append(cid)
        for c in (rl.get("comments") or [])[: got.get("comments", 0)]:
            cmt_n += 1
            cid = f"CMT{cmt_n}"
            clause_s = str(c.get("clause") or "")
            text_s = helpers_call._rl_cut(c.get("text"))
            on_s = helpers_call._rl_cut(c.get("on"))
            rl_lines_out.append(f'[{cid}] [clause {clause_s or "doc"}] COMMENT: "{text_s}" (on: "{on_s}")')
            cat.changes[cid] = RedlineItem(
                change_id=cid, doc_file=p.name, what="comment", kind="comment",
                clause=clause_s, place=clause_s, whole=False,
                text=str(c.get("text") or ""), on=str(c.get("on") or ""), author=str(c.get("author") or ""),
            )
            cat.change_order.append(cid)

    cat.redline_text = "\n".join(rl_lines_out)
    return cat


def build_verdict_json_schema(
    layout: dict[str, Any],
    catalog: SpanCatalog,
    *,
    only_row_keys: list[str] | None = None,
) -> dict[str, Any]:
    has_change = bool(layout["has_change_col"] and catalog.change_order)
    defs: dict[str, Any] = {
        "SpanId": {"type": "string", "enum": list(catalog.span_order)},
        "FindingKind": {"type": "string", "enum": list(FINDING_KINDS)},
        "LimitKind": {"type": "string", "enum": list(LIMIT_KINDS)},
        "LimitCheck": {
            "type": "object",
            "properties": {
                "value": {"type": "number"}, "value_unit": {"type": "string"},
                "limit": {"type": "number"}, "limit_unit": {"type": "string"},
                "limit_kind": {"$ref": "#/$defs/LimitKind"},
                "example_value_that_meets": {"type": "number"},
                "example_value_that_fails": {"type": "number"},
            },
            "required": [
                "value", "value_unit", "limit", "limit_unit", "limit_kind",
                "example_value_that_meets", "example_value_that_fails",
            ],
            "additionalProperties": False,
        },
        "RatePeriodCheck": {
            "type": "object",
            "properties": {
                "mismatched_periods": {"type": "integer"},
                "per_period_difference": {"type": "number"},
                "net_difference": {"type": "number"},
            },
            "required": ["mismatched_periods", "per_period_difference", "net_difference"],
            "additionalProperties": False,
        },
    }
    row_props: dict[str, Any] = {
        "clause_ref": {"type": "string", "minLength": 1},
        "quote_span_ids": {"type": "array", "items": {"$ref": "#/$defs/SpanId"}, "minItems": 1, "maxItems": 3},
        "finding_kind": {"$ref": "#/$defs/FindingKind"},
        "has_other_unmet_requirement": {"type": "boolean"},
        "limit_check": {"anyOf": [{"$ref": "#/$defs/LimitCheck"}, {"type": "null"}]},
        "deadline_date_iso": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "rate_period_check": {"anyOf": [{"$ref": "#/$defs/RatePeriodCheck"}, {"type": "null"}]},
        "finding_analysis": {"type": "string", "minLength": 10},
        "has_note": {"type": "boolean"},
        "note": {"type": "string"},
    }
    row_req = [
        "clause_ref", "quote_span_ids", "finding_kind", "has_other_unmet_requirement",
        "limit_check", "deadline_date_iso", "rate_period_check", "finding_analysis",
        "has_note", "note",
    ]
    if has_change:
        defs["ChangeId"] = {"type": "string", "enum": list(catalog.change_order)}
        row_props["has_change"] = {"type": "boolean"}
        row_props["change_ref_ids"] = {"type": "array", "items": {"$ref": "#/$defs/ChangeId"}, "minItems": 0, "maxItems": 6}
        row_props["change_summary"] = {"type": "string"}
        row_req = row_req[:-2] + ["has_change", "change_ref_ids", "change_summary"] + row_req[-2:]

    defs["ChecklistRow"] = {
        "type": "object", "properties": row_props, "required": row_req, "additionalProperties": False,
    }
    keys = list(only_row_keys) if only_row_keys else [r["row_key"] for r in layout["rows"]]
    return {
        "type": "object",
        "$defs": defs,
        "properties": {rk: {"$ref": "#/$defs/ChecklistRow"} for rk in keys},
        "required": keys,
        "additionalProperties": False,
    }


def build_direction_schema(row_keys: list[str]) -> dict[str, Any]:
    defs = {
        "LimitKind": {"type": "string", "enum": list(LIMIT_KINDS)},
        "StandardDirection": {
            "type": "object",
            "properties": {
                "has_numeric_limit": {"type": "boolean"},
                "limit": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                "limit_unit": {"type": "string"},
                "limit_kind": {"anyOf": [{"$ref": "#/$defs/LimitKind"}, {"type": "null"}]},
                "example_value_that_meets": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                "example_value_that_fails": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            },
            "required": [
                "has_numeric_limit", "limit", "limit_unit", "limit_kind",
                "example_value_that_meets", "example_value_that_fails",
            ],
            "additionalProperties": False,
        },
    }
    return {
        "type": "object",
        "$defs": defs,
        "properties": {rk: {"$ref": "#/$defs/StandardDirection"} for rk in row_keys},
        "required": list(row_keys),
        "additionalProperties": False,
    }


def build_direction_prompt(layout: dict[str, Any]) -> tuple[str, str]:
    sys_p = (
        "You read ONLY the printed standard sentences of a checklist (no contract text and no deal figures). "
        "For each row, decide if the printed standard states a numeric limit. If it does, state the limit number, "
        "its unit, which limit_kind satisfies the standard (at_most = limit or less; at_least = limit or more; "
        "more_than = strictly over limit; less_than = strictly under limit), one concrete example_value_that_meets "
        "the standard, and one concrete example_value_that_fails the standard. Reply with ONE JSON object matching the schema."
    )
    lines = ["PRINTED STANDARDS (no contract values shown):"]
    for r in layout["rows"]:
        lines.append(f"- {r['row_key']} | {r['title']} | {r['standard']}")
    return sys_p, "\n".join(lines)


def wrap_shipped_prompts(
    shipped_system: str,
    shipped_user: str,
    layout: dict[str, Any],
    catalog: SpanCatalog,
    *,
    only_row_keys: list[str] | None = None,
) -> tuple[str, str]:
    has_change = bool(layout["has_change_col"] and catalog.change_order)
    sys_prompt = shipped_system + SCHEMA_BINDING_NOTE + (SCHEMA_BINDING_CHANGE_NOTE if has_change else "")
    target_rows = (
        [r for r in layout["rows"] if r["row_key"] in set(only_row_keys)]
        if only_row_keys else layout["rows"]
    )
    row_map_lines = ["ROW KEYS (fill these schema keys in order):"]
    for r in target_rows:
        row_map_lines.append(f"- {r['row_key']}: {r['title']} (fields: {r['clause_field']}, {r['finding_field']})")
    extra = ["\n".join(row_map_lines), catalog.catalog_text]
    if catalog.redline_text:
        extra.append(catalog.redline_text)
    return sys_prompt, shipped_user + "\n\n" + "\n\n".join(extra)


def _office_doc_open_for_dump() -> bool:
    """(D1) Refuse writing raw fill prompts containing document text while Office mode has a document open
    (or mail round private). Fails closed when privacy_calls.on() and the check cannot run."""
    try:
        from . import office_clean, privacy_calls  # noqa: PLC0415
        if office_clean.active(fresh=True):
            return True
        return False
    except Exception:  # noqa: BLE001
        try:
            from . import privacy_calls  # noqa: PLC0415
            return bool(privacy_calls.on())
        except Exception:  # noqa: BLE001
            return True


def save_fill_prompts(side_path: Path, tag: str, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    """Bench-only prompt capture (CRISSA_FILL_SAVE_PROMPTS=1). Refuses in Office mode with a document open
    (returns shape metadata only, writes zero document text to disk)."""
    if _office_doc_open_for_dump():
        return {
            "tag": tag,
            "refused": "office_mode_open_document",
            "system_chars": len(system_prompt),
            "user_chars": len(user_prompt),
        }
    stem = side_path.name.replace(".chain.json", "")
    sp = side_path.parent / f"{stem}.{tag}.system_prompt.txt"
    up = side_path.parent / f"{stem}.{tag}.user_prompt.txt"
    try:
        side_path.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(system_prompt, encoding="utf-8")
        up.write_text(user_prompt, encoding="utf-8")
    except OSError:
        pass
    return {
        "tag": tag,
        "system_chars": len(system_prompt),
        "user_chars": len(user_prompt),
        "system_sha256": hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
        "user_sha256": hashlib.sha256(user_prompt.encode("utf-8")).hexdigest(),
    }


def _join_row_title(j: dict[str, Any], template_path: str, fields: list | None, roots: list[Path] | None) -> str | None:
    """b31 S54: the title of the template's row a join belongs to, by Check 1's own tie (verdict_checks._tie_row_to_ledger_by_tfidf, the one
    function) over the rows of the template; None when the template has no rows read or the tie names none."""
    if not fields:
        return None
    try:
        rows = review_call.template_rows(template_path, fields, roots)
        tied = verdict_checks._tie_row_to_ledger_by_tfidf(rows, j["ledger_title_text"], j["column"], j["ledger_file"])
    except Exception:  # noqa: BLE001
        return None
    return str(tied["title"]) if tied else None


def run_period_join_calcs(d: dict[str, Any], docs: list[str], template_path: str, roots: list[Path] | None, fields: list | None = None,
                          calc_out: list | None = None) -> list[dict[str, Any]]:
    reads = [{"path": doc} for doc in docs if doc]
    units, _ = review_call.source_units(reads, roots=roots, template_path=template_path)
    joins = verdict_checks.period_join_from_units(units)
    added: list[dict[str, Any]] = []
    existing_labels = {str(s.get("label") or "") for s in d.get("sums") or []}

    def _calc(c: dict[str, Any]) -> dict[str, Any] | None:
        # b31 S66: calc_out is a list the review road passes to KEEP the calculations (full args, nothing noted in the ledger); None = as before
        r = helpers_call._run_calc(c, note=calc_out is None)
        if calc_out is not None and r and r.get("result") and not str(r["result"]).startswith("not run"):
            calc_out.append(r)
        return r

    for j in joins:
        if not j["is_additive"]:
            continue
        lbl = f"Period join ({j['column']}: {j['ledger_file']} vs {j['schedule_file']})"
        if lbl in existing_labels:
            continue
        row = _join_row_title(j, template_path, fields, roots)          # b31 S54: the sums stand with the row they belong to (none tied = they stay general)
        tie = {"row": row} if row else {}
        d.setdefault("period_join_ties", []).append({"column": j["column"], "row": row})
        if j["mismatched_periods"] > 0 and j["per_period_diffs"]:
            g0 = j["per_period_diffs"][0]
            r1 = _calc({
                "label": f"{j['column']} per-period difference",
                "action": "expr",
                "args": {"expression": f"{g0['billed']} - {g0['scheduled']}"},
            })
            if r1 and r1.get("result"):
                d.setdefault("sums", []).append({"label": r1["label"], "result": str(r1["result"])[:300], "period_join": True, **tie})
            r2 = _calc({
                "label": f"{j['column']} net difference ({j['mismatched_periods']} periods)",
                "action": "expr",
                "args": {"expression": f"({g0['billed']} - {g0['scheduled']}) * {j['mismatched_periods']}"},
            })
            if r2 and r2.get("result"):
                d.setdefault("sums", []).append({"label": r2["label"], "result": str(r2["result"])[:300], "period_join": True, **tie})
        # b31 S61: the join sentence's "total billed" and "total scheduled" are each a calculation of the same ledger rows (period count x
        # amount, one term per distinct pair), tied to the row like the others, so every figure of the sentence has a sum that gives it
        groups = [g for g in (j.get("total_groups") or []) if g.get("count")]
        n_all = sum(int(g["count"]) for g in groups)
        for key, word, only_mismatch in (("billed", "total billed", False), ("scheduled", "total scheduled", True)):
            if not groups or (only_mismatch and not (j["mismatched_periods"] > 0 and j["per_period_diffs"])):
                continue
            rt = _calc({
                "label": f"{j['column']} {word} ({n_all} periods)",
                "action": "expr",
                "args": {"expression": " + ".join(f"{g[key]!r} * {int(g['count'])}" for g in groups)},
            })
            if rt and rt.get("result"):
                d.setdefault("sums", []).append({"label": rt["label"], "result": str(rt["result"])[:300], "period_join": True, **tie})
        d.setdefault("sums", []).append({
            "label": lbl,
            "result": j["sum_line"].split(" -> ", 1)[-1],
            "period_join": True,
            **tie,
        })
        added.append(j)
    return added


def _safe_quote_inner(text: str) -> str:
    return " ".join(str(text or "").split()).replace("\u201c", "'").replace("\u201d", "'").replace('"', "'")


def _strip_double_quotes(text: str) -> str:
    s = str(text or "").replace("\u201c", "'").replace("\u201d", "'").replace('"', "'")
    return " ".join(s.split())


def _span_cite_label(sp: SourceSpan, multi_clause_docs: bool) -> str:
    if sp.clause_label:
        struck = " (struck)" if sp.is_struck else ""
        return f"{sp.doc_short}, Clause {sp.clause_label}{struck}" if multi_clause_docs else f"Clause {sp.clause_label}{struck}"
    return f"{sp.doc_short}, Preamble"


def _compact_clause_cell(spans: list[SourceSpan], model_clause_ref: str, multi_clause_docs: bool) -> str:
    numbered = [sp for sp in spans if sp.clause_label]
    use_spans = numbered if numbered else spans
    seen: list[str] = []
    for sp in use_spans:
        lab = _span_cite_label(sp, multi_clause_docs)
        if lab not in seen:
            seen.append(lab)
    out = "; ".join(seen) if seen else model_clause_ref.strip()
    if len(out) > 60 and len(seen) > 1:
        short = []
        for sp in use_spans:
            s = f"Clause {sp.clause_label}" + (" (struck)" if sp.is_struck else "") if sp.clause_label else "Preamble"
            if s not in short:
                short.append(s)
        cand = "; ".join(short)
        out = cand if len(cand) <= 60 else seen[0][:60]
    return out


def _cut_words(text: str, limit: int = 180) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or s[:limit]) + " ..."


def _render_change_cell(has_change: bool, change_ids: list[str], change_summary: str, catalog: SpanCatalog) -> str:
    seen = [cid for cid in dict.fromkeys(change_ids) if cid in catalog.changes]
    clean_sum = _strip_double_quotes(change_summary)
    if not has_change and not seen:
        return review_call.UNCHANGED_TEXT
    if not seen:
        return clean_sum or review_call.UNCHANGED_TEXT
    parts = []
    for cid in seen:
        it = catalog.changes[cid]
        where = f"clause {it.place}" if it.place else "opening"
        qtxt = _cut_words(_safe_quote_inner(it.text), 180)
        if it.what == "comment":
            parts.append(f"{where} comment: '{qtxt}'")
        elif it.whole and it.kind == "deleted":
            parts.append(f"{where} struck in full: '{qtxt}'")
        elif it.kind == "deleted":
            parts.append(f"{where} struck: '{qtxt}'")
        elif it.kind == "inserted":
            parts.append(f"{where} inserted: '{qtxt}'")
        else:
            parts.append(f"{where} {it.kind}: '{qtxt}'")
    grounded = "; ".join(parts)
    return f"{clean_sum} ({grounded})" if clean_sum else grounded


def render_typed_rows(
    typed_obj: dict[str, Any],
    layout: dict[str, Any],
    catalog: SpanCatalog,
) -> tuple[dict[str, str], set[str]]:
    values: dict[str, str] = {}
    blank_remarks: set[str] = set()
    for r in layout["rows"]:
        rk = r["row_key"]
        if rk not in typed_obj or not isinstance(typed_obj[rk], dict):
            continue
        row_rec = typed_obj[rk]
        spans = [catalog.spans[sid] for sid in dict.fromkeys(row_rec.get("quote_span_ids") or []) if sid in catalog.spans]
        fkind = str(row_rec.get("finding_kind") or "not_stated").strip()
        clause_val = _compact_clause_cell(spans, str(row_rec.get("clause_ref") or ""), catalog.multi_clause_docs)

        quote_clauses = []
        for sp in spans:
            clab = _span_cite_label(sp, catalog.multi_clause_docs)
            safe_txt = _safe_quote_inner(sp.text)
            if sp.is_struck:
                quote_clauses.append(f'{clab} (struck out by tracked change) read: "{safe_txt}"')
            else:
                quote_clauses.append(f'{clab} states: "{safe_txt}"')
        quotes_block = " ".join(quote_clauses)
        analysis = _strip_double_quotes(str(row_rec.get("finding_analysis") or ""))

        if fkind == "not_stated":
            finding_val = f"Not stated. {quotes_block} {analysis}".strip()
        elif fkind == "meets":
            finding_val = f"{quotes_block} Meets the standard. {analysis}".strip()
        else:
            finding_val = f"{quotes_block} Does not meet the standard. {analysis}".strip()

        if r["clause_field"]:
            values[r["clause_field"]] = clause_val
        if r["finding_field"]:
            values[r["finding_field"]] = finding_val
        if r["change_field"]:
            values[r["change_field"]] = _render_change_cell(
                bool(row_rec.get("has_change")),
                list(row_rec.get("change_ref_ids") or []),
                str(row_rec.get("change_summary") or ""),
                catalog,
            )
        if r["note_field"]:
            note_clean = _strip_double_quotes(str(row_rec.get("note") or ""))
            if not bool(row_rec.get("has_note")) or not note_clean:
                values[r["note_field"]] = ""
                blank_remarks.add(r["note_field"])
            else:
                values[r["note_field"]] = note_clean
    return values, blank_remarks
