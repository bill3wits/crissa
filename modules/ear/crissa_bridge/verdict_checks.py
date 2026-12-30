"""Pure-structure, zero-word-list review checks (build 31).

Check 1 — Dated rate-schedule x periodic-ledger join (`CRISSA_REVIEW_PERIOD_JOIN`, code default 'report'):
  - Finds dated range schedule tables (pipe tables with two-date cells) and periodic ledger tables
    (spreadsheet sheets with single-period rows and verified summary total columns) in DIFFERENT source files.
  - Matches numeric column headers by meaning via `review_call.concepts` (exact normalized match first, then
    unique concept subset/overlap >= 0.5; ambiguous ties are refused, never guessed).
  - Computes period-by-period differences and net differences, ties each additive joined ledger to its checklist
    row by column concepts + TF-IDF stem rarity, and checks the row's rendered/typed figures against the exact join.
  - Plainly reports whenever tables exist across files and the join could not run (never silent).
  - Ships 'report': records `period_join_would` and `period_join_status` on the review record; holds nothing.
    '1' = holds the file as DRAFT with plain reasons and fix lines; '0' = off.
"""
from __future__ import annotations

import calendar
import datetime
import os
import re
from pathlib import Path
from typing import Any

from . import calculate_call, fix_line_facts as _ffl, local_docs, review_call, review_dates, review_stamp, row_block

_MONTHS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_MON_ALT = "|".join(_MONTHS) + "|" + "|".join(m[:3] for m in _MONTHS if m != "may") + "|sept"
_MON_YEAR_RE = re.compile(r"^\s*(" + _MON_ALT + r")\.?\s*,?\s*((?:19|20)\d{2})\s*$", re.I)
_ISO_YM_RE = re.compile(r"^\s*((?:19|20)\d{2})[-/](0?[1-9]|1[0-2])\s*$")
_SLASH_MY_RE = re.compile(r"^\s*(0?[1-9]|1[0-2])[-/]((?:19|20)\d{2})\s*$")
_XLSX_REF_RE = re.compile(r"^(.+)!([A-Z]+)(\d+)$")
_PIPE_RULE_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?$")
_TOKEN_RE = re.compile(r"[a-z]{4,}|(?:19|20)\d{2}", re.I)


def period_join_mode(env=None) -> str:
    """(CRISSA_REVIEW_PERIOD_JOIN, code default 'report'.) 'report' = record period_join_would and notes only,
    nothing held; '1' = hold the file as DRAFT with plain reasons and fix lines; '0' = off."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_PERIOD_JOIN", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def limit_verdict_mode(env=None) -> str:
    """(CRISSA_REVIEW_LIMIT_VERDICT, code default 'report'.) 'report' = record limit_verdict_would only,
    nothing held; '1' = hold the file as DRAFT when a row's verdict contradicts its own limit_check arithmetic; '0' = off."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_LIMIT_VERDICT", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def struck_typed_mode(env=None) -> str:
    """(CRISSA_REVIEW_STRUCK_TYPED, code default '0'.) Typed-only struck-clause check (NO untyped stem matching):
    '0' = off; 'report' = record struck_typed_would only; '1' = hold typed rows marking a wholly deleted clause as meets."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_STRUCK_TYPED", "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


def _month_index(word: str) -> int:
    w = str(word or "").lower().rstrip(".")
    for i, m in enumerate(_MONTHS, 1):
        if w == m or (len(w) >= 3 and m.startswith(w[:3]) and (w == m[:3] or (w == "sept" and i == 9))):
            return i
    return 0


def _norm_header(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split())


def _header_concepts(header: str) -> set[str]:
    """Meaning concepts of a table header via review_call.concepts (fallback: alphabetic tokens >= 3 chars)."""
    cs = set(review_call.concepts(str(header or "")))
    if cs:
        return cs
    return {w.lower() for w in re.findall(r"[A-Za-z]{3,}", str(header or ""))}


def _match_schedule_col(led_header: str, sched_headers: list[str], range_col: int) -> int | None:
    """Match a ledger column header to a schedule column header by structure/meaning:
    1) exact normalized header match; 2) unique best review_call.concepts subset or Jaccard >= 0.5."""
    norm_l = _norm_header(led_header)
    if not norm_l:
        return None
    for ci, sh in enumerate(sched_headers):
        if ci != range_col and _norm_header(sh) == norm_l:
            return ci
    lc = _header_concepts(led_header)
    if not lc:
        return None
    scored: list[tuple[float, int, int]] = []
    for ci, sh in enumerate(sched_headers):
        if ci == range_col:
            continue
        sc = _header_concepts(sh)
        if not sc:
            continue
        inter = lc & sc
        if not inter:
            continue
        jacc = len(inter) / float(len(lc | sc))
        if lc <= sc or sc <= lc or jacc >= 0.5:
            scored.append((jacc, len(inter), ci))
    if not scored:
        return None
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if len(scored) >= 2 and abs(scored[0][0] - scored[1][0]) < 1e-6 and scored[0][1] == scored[1][1]:
        return None
    return scored[0][2]


def _parse_single_period(text: str) -> tuple[datetime.date, datetime.date] | None:
    s = " ".join(str(text or "").split())
    if not s:
        return None
    m = _MON_YEAR_RE.match(s)
    if m:
        mo, yr = _month_index(m.group(1)), int(m.group(2))
        if mo:
            last = calendar.monthrange(yr, mo)[1]
            return datetime.date(yr, mo, 1), datetime.date(yr, mo, last)
    m = _ISO_YM_RE.match(s)
    if m:
        yr, mo = int(m.group(1)), int(m.group(2))
        last = calendar.monthrange(yr, mo)[1]
        return datetime.date(yr, mo, 1), datetime.date(yr, mo, last)
    m = _SLASH_MY_RE.match(s)
    if m:
        mo, yr = int(m.group(1)), int(m.group(2))
        last = calendar.monthrange(yr, mo)[1]
        return datetime.date(yr, mo, 1), datetime.date(yr, mo, last)
    ds = sorted(review_dates.dates_in(s))
    if len(ds) == 1 and not re.search(r"[A-Za-z0-9]", review_dates.blank_dates(s)):
        return ds[0], ds[0]
    return None


def _parse_date_range(text: str) -> tuple[datetime.date, datetime.date] | None:
    ds = sorted(review_dates.dates_in(str(text or "")))
    if len(ds) == 2 and ds[0] <= ds[1]:
        return ds[0], ds[1]
    return None


def _single_number(text: str) -> float | None:
    s = str(text or "").strip()
    if not s or review_dates.dates_in(s):
        return None
    ns = review_call.numbers(s)
    if len(ns) != 1:
        return None
    if re.sub(r"[\s$,()%\-.\dxXkKmMbB]", "", s):
        return None
    return float(ns[0][0])


def _fmt_money_or_num(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val)):,}"
    return f"{val:,.2f}"


def detect_columns_by_structure(
    template_path: str,
    fields: list[str],
    roots: list[Path] | None = None,
) -> dict[str, Any]:
    """Identify each checklist row's (clause_field, change_field, finding_field, note_field)
    strictly from template structure and review_call.change_cell_column() — zero word lists."""
    rows = review_call.template_rows(template_path, fields, roots=roots)
    heads, own = review_call._template_header_text(template_path, roots=roots)
    cols_in_order: list[Any] = [col for col, _name in rows[0]["fields"]] if rows else []
    clause_col = cols_in_order[0] if cols_in_order else None
    fake_rec = {"template_path": template_path, "fields": [{"name": f, "value": ""} for f in fields]}
    change_col, change_note = review_call.change_cell_column(fake_rec, rows, clause_col, roots=roots)
    remaining = [c for c in cols_in_order if c != clause_col and c != change_col]
    finding_col = remaining[0] if remaining else None
    note_col = remaining[1] if len(remaining) >= 2 else None

    structured_rows: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, 1):
        by_col = {col: name for col, name in r["fields"]}
        structured_rows.append({
            "row_num": idx,
            "row_key": f"row_{idx}",
            "title": r["title"],
            "printed": list(r["printed"]),
            "standard": row_block.standard_of(r),
            "clause_field": by_col.get(clause_col, "") if clause_col is not None else "",
            "change_field": by_col.get(change_col, "") if change_col is not None else "",
            "finding_field": by_col.get(finding_col, "") if finding_col is not None else "",
            "note_field": by_col.get(note_col, "") if note_col is not None else "",
        })
    return {
        "rows": structured_rows,
        "has_change_col": change_col is not None,
        "change_note": change_note,
        "headers": {str(k): v for k, v in heads.items()},
        "template_own_text": own,
    }


def _strip_record_values(record: dict[str, Any]) -> dict[str, str]:
    marks = review_stamp.marks_on()
    out: dict[str, str] = {}
    for f in record.get("fields") or []:
        v = str(f.get("value") if f.get("value") is not None else "")
        if marks:
            v = review_stamp.strip_star(v)[0]
        out[str(f.get("name"))] = v.strip()
    return out


def _extract_tables_from_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []

    by_file_lines: dict[str, list[str]] = {}
    for u in units:
        if u.get("form") or _XLSX_REF_RE.match(str(u.get("place") or "")):
            continue
        fn = str(u.get("file") or "")
        for ln in str(u.get("text") or "").splitlines():
            if ln.strip():
                by_file_lines.setdefault(fn, []).append(ln.strip())

    for fn, lines in by_file_lines.items():
        i, n = 0, len(lines)
        while i < n:
            if lines[i].startswith("|") and i + 1 < n and _PIPE_RULE_RE.match(lines[i + 1]):
                split = lambda s: [c.strip() for c in re.split(r"(?<!\\)\|", s.strip().strip("|"))]
                headers = split(lines[i])
                rows: list[list[str]] = []
                j = i + 2
                while j < n and lines[j].startswith("|"):
                    if not _PIPE_RULE_RE.match(lines[j]):
                        rows.append(split(lines[j]))
                    j += 1
                if len(headers) >= 2 and rows:
                    title_ctx = " ".join(lines[max(0, i - 3):i])
                    tables.append({
                        "file": fn, "source_kind": "pipe", "headers": headers, "rows": rows,
                        "title_text": f"{Path(fn).stem.replace('_', ' ')} {title_ctx}".strip(),
                        "total_cols": set(),
                    })
                i = j
            else:
                i += 1

    by_sheet: dict[tuple[str, str], dict[int, dict[int, str]]] = {}
    for u in units:
        if u.get("form"):
            continue
        m = _XLSX_REF_RE.match(str(u.get("place") or ""))
        if not m:
            continue
        fn = str(u.get("file") or "")
        sh, col_letters, rn = m.group(1), m.group(2), int(m.group(3))
        by_sheet.setdefault((fn, sh), {}).setdefault(rn, {})[review_call._col_no(col_letters)] = str(u.get("text") or "").strip()

    for (fn, sh), row_map in by_sheet.items():
        sorted_rns = sorted(row_map)
        hdr_rn = None
        for idx, rn in enumerate(sorted_rns):
            cells = row_map[rn]
            text_cells = [v for v in cells.values() if v and _single_number(v) is None and not _parse_single_period(v)]
            if len(text_cells) >= 2 and idx + 1 < len(sorted_rns):
                nxt = row_map[sorted_rns[idx + 1]]
                if len(set(cells) & set(nxt)) >= 2:
                    hdr_rn = rn
                    break
        if hdr_rn is None:
            continue
        hdr_cells = row_map[hdr_rn]
        col_order = sorted(hdr_cells)
        headers = [hdr_cells[c] for c in col_order]
        title_lines = [
            " ".join(row_map[rn][c] for c in sorted(row_map[rn]))
            for rn in sorted_rns if rn < hdr_rn
        ]
        all_rows = [[row_map[rn].get(c, "") for c in col_order] for rn in sorted_rns if rn > hdr_rn]

        data_rows: list[list[str]] = []
        summary_rows: list[list[str]] = []
        for r in all_rows:
            has_num = any(_single_number(cell) is not None for cell in r)
            has_per = any(_parse_single_period(cell) is not None or _parse_date_range(cell) is not None for cell in r)
            if has_per and has_num:
                data_rows.append(r)
            else:
                summary_rows.append(r)

        total_cols: set[int] = set()
        if len(data_rows) >= 2 and summary_rows:
            for ci in range(len(headers)):
                vals = [_single_number(r[ci]) for r in data_rows if ci < len(r)]
                if len(vals) >= 2 and all(v is not None for v in vals):
                    col_sum = sum(v for v in vals if v is not None)
                    for sr in summary_rows:
                        if ci < len(sr):
                            sv = _single_number(sr[ci])
                            if sv is not None and abs(sv - col_sum) <= max(0.05, 1e-6 * abs(col_sum)):
                                total_cols.add(ci)
                                break

        if data_rows:
            tables.append({
                "file": fn, "sheet": sh, "source_kind": "xlsx", "headers": headers, "rows": data_rows,
                "title_text": f"{Path(fn).stem.replace('_', ' ')} {sh} {' '.join(title_lines)}".strip(),
                "total_cols": total_cols,
            })

    return tables


def period_join_from_units(units: list[dict[str, Any]], *, status: list[str] | None = None) -> list[dict[str, Any]]:
    """Join dated range schedule tables against periodic ledger tables in DIFFERENT source files.
    Matches column headers by review_call.concepts (not exact text equality). Appends a plain note
    to `status` whenever both schedule and ledger tables exist across files and the join could not run."""
    tables = _extract_tables_from_units(units)
    if len(tables) < 2:
        if len(tables) == 1 and status is not None:
            status.append(f"period join could not run: only one table found across source files ({tables[0]['file']})")
        return []

    doc_dates = review_call.doc_dates(units)
    schedules: list[dict[str, Any]] = []
    ledgers: list[dict[str, Any]] = []
    for tbl in tables:
        n_cols = len(tbl["headers"])
        best_range_col, best_range_n = None, 0
        best_period_col, best_period_n = None, 0
        for ci in range(n_cols):
            rn_cnt = sum(1 for r in tbl["rows"] if ci < len(r) and _parse_date_range(r[ci]) is not None)
            pr_cnt = sum(1 for r in tbl["rows"] if ci < len(r) and _parse_single_period(r[ci]) is not None)
            if rn_cnt > best_range_n:
                best_range_col, best_range_n = ci, rn_cnt
            if pr_cnt > best_period_n:
                best_period_col, best_period_n = ci, pr_cnt
        if best_range_col is not None and best_range_n >= 2:
            schedules.append(dict(tbl, range_col=best_range_col, doc_date=doc_dates.get(tbl["file"], (0, 0, 0))))
        elif best_period_col is not None and best_period_n >= 2:
            ledgers.append(dict(tbl, period_col=best_period_col))

    if not schedules or not ledgers:
        if status is not None:
            if schedules and not ledgers:
                status.append(f"period join could not run: dated schedule found ({schedules[0]['file']}), but no periodic ledger table")
            elif ledgers and not schedules:
                status.append(f"period join could not run: periodic ledger found ({ledgers[0]['file']}), but no dated schedule table")
        return []

    schedules.sort(key=lambda s: (s["doc_date"], s["file"]), reverse=True)

    joins: list[dict[str, Any]] = []
    cross_file_pairs: list[tuple[str, str]] = []
    for led in ledgers:
        pcol = led["period_col"]
        other_scheds = [sch for sch in schedules if sch["file"] != led["file"]]
        if not other_scheds:
            continue
        cross_file_pairs.append((other_scheds[0]["file"], led["file"]))
        for l_ci, col_display in enumerate(led["headers"]):
            if l_ci == pcol or not _norm_header(col_display):
                continue
            sched_entries: list[tuple[datetime.date, datetime.date, float, str]] = []
            for sch in other_scheds:
                s_ci = _match_schedule_col(col_display, sch["headers"], sch["range_col"])
                if s_ci is None:
                    continue
                for r in sch["rows"]:
                    if sch["range_col"] >= len(r) or s_ci >= len(r):
                        continue
                    rng = _parse_date_range(r[sch["range_col"]])
                    val = _single_number(r[s_ci])
                    if rng is not None and val is not None:
                        sched_entries.append((rng[0], rng[1], val, sch["file"]))
            if not sched_entries:
                continue

            matched_rows: list[dict[str, Any]] = []
            mismatched_rows: list[dict[str, Any]] = []
            sched_files_used: list[str] = []
            for r in led["rows"]:
                if pcol >= len(r) or l_ci >= len(r):
                    continue
                per = _parse_single_period(r[pcol])
                billed = _single_number(r[l_ci])
                if per is None or billed is None:
                    continue
                p_start, p_end = per
                hit = next((e for e in sched_entries if e[0] <= p_start and p_end <= e[1]), None)
                if hit is None:
                    continue
                s_start, s_end, scheduled, s_file = hit
                if s_file not in sched_files_used:
                    sched_files_used.append(s_file)
                diff = round(billed - scheduled, 6)
                item = {
                    "period_label": r[pcol], "start": p_start.isoformat(), "end": p_end.isoformat(),
                    "billed": billed, "scheduled": scheduled, "diff": diff,
                    "schedule_file": s_file, "schedule_range": f"{s_start.isoformat()}..{s_end.isoformat()}",
                }
                if abs(diff) <= 0.01:
                    matched_rows.append(item)
                else:
                    mismatched_rows.append(item)

            total_periods = len(matched_rows) + len(mismatched_rows)
            if total_periods < 2:
                continue

            all_joined = matched_rows + mismatched_rows
            total_billed = round(sum(x["billed"] for x in all_joined), 2)
            total_scheduled = round(sum(x["scheduled"] for x in all_joined), 2)
            net_diff = round(total_billed - total_scheduled, 2)
            is_additive = l_ci in (led.get("total_cols") or set())

            diff_groups: dict[tuple[float, float, float], list[str]] = {}
            for x in mismatched_rows:
                k = (round(x["scheduled"], 4), round(x["billed"], 4), round(x["diff"], 4))
                diff_groups.setdefault(k, []).append(x["period_label"])
            per_period_diffs = [
                {"scheduled": k[0], "billed": k[1], "diff": k[2], "count": len(lbls), "periods": lbls}
                for k, lbls in diff_groups.items()
            ]

            sch_name = sched_files_used[0] if sched_files_used else ""
            if mismatched_rows:
                first_g = per_period_diffs[0]
                span_desc = (
                    f"{first_g['periods'][0]} to {first_g['periods'][-1]}"
                    if len(first_g["periods"]) > 1 else first_g["periods"][0]
                )
                direction = "overcharge" if net_diff > 0 else "undercharge"
                if is_additive:
                    sum_line = (
                        f"SUM Period join ({col_display}: {led['file']} vs {sch_name}) -> "
                        f"{len(mismatched_rows)} of {total_periods} periods differ ({span_desc}): "
                        f"billed {_fmt_money_or_num(first_g['billed'])} vs scheduled {_fmt_money_or_num(first_g['scheduled'])} "
                        f"(difference {_fmt_money_or_num(abs(first_g['diff']))} per period); "
                        f"total billed {_fmt_money_or_num(total_billed)} vs total scheduled {_fmt_money_or_num(total_scheduled)}; "
                        f"net difference across {len(mismatched_rows)} periods: {_fmt_money_or_num(abs(net_diff))} ({direction}). "
                        f"{len(matched_rows)} periods match."
                    )
                else:
                    sum_line = (
                        f"SUM Period join ({col_display}: {led['file']} vs {sch_name}) -> "
                        f"{len(mismatched_rows)} of {total_periods} periods differ ({span_desc}): "
                        f"billed {_fmt_money_or_num(first_g['billed'])} vs scheduled {_fmt_money_or_num(first_g['scheduled'])} "
                        f"(difference {_fmt_money_or_num(abs(first_g['diff']))} per period); {len(matched_rows)} periods match."
                    )
            else:
                sum_line = (
                    f"SUM Period join ({col_display}: {led['file']} vs {sch_name}) -> "
                    f"all {total_periods} periods match (total {_fmt_money_or_num(total_billed)}; difference 0)."
                )

            sum_groups: list[dict[str, Any]] = []          # b31 S61: the joined periods grouped by (billed, scheduled): what the totals are made of
            for x in all_joined:
                g = next((g for g in sum_groups if g["billed"] == x["billed"] and g["scheduled"] == x["scheduled"]), None)
                if g is None:
                    sum_groups.append({"billed": x["billed"], "scheduled": x["scheduled"], "count": 1})
                else:
                    g["count"] += 1

            joins.append({
                "total_groups": sum_groups,
                "schedule_file": sch_name, "ledger_file": led["file"],
                "ledger_title_text": led["title_text"], "column": col_display,
                "norm_column": _norm_header(col_display), "is_additive": is_additive,
                "total_periods": total_periods, "matched_periods": len(matched_rows),
                "mismatched_periods": len(mismatched_rows),
                "mismatch_labels": [x["period_label"] for x in mismatched_rows],
                "match_labels": [x["period_label"] for x in matched_rows],
                "per_period_diffs": per_period_diffs,
                "total_billed": total_billed, "total_scheduled": total_scheduled,
                "net_diff": net_diff, "sum_line": sum_line,
            })

    if not joins and cross_file_pairs and status is not None:
        sf, lf = cross_file_pairs[0]
        status.append(
            f"period join could not run: no matching numeric column header or overlapping dates between {sf} and {lf}"
        )

    joins.sort(key=lambda j: (not j["is_additive"], -j["mismatched_periods"], j["column"]))
    return joins


def _tie_row_to_ledger_by_tfidf(
    rows: list[dict[str, Any]],
    ledger_title_text: str,
    column_name: str = "",
    ledger_file: str = "",
) -> dict[str, Any] | None:
    stem = lambda t: t.lower()[:4] if t.isalpha() else t
    led_toks = {stem(t) for t in _TOKEN_RE.findall(ledger_title_text)}
    file_toks = {stem(t) for t in _TOKEN_RE.findall(Path(ledger_file).stem.replace("_", " "))} if ledger_file else set()
    col_concepts = review_call.concepts(column_name) if column_name else set()
    if not (led_toks or file_toks) or not rows:
        return None
    row_tok_sets: list[set[str]] = []
    row_concepts: list[set[Any]] = []
    df: dict[str, int] = {}
    for r in rows:
        txt = r["title"] + " " + " ".join(r.get("printed") or [])
        ts = {stem(t) for t in _TOKEN_RE.findall(txt)}
        row_tok_sets.append(ts)
        row_concepts.append(review_call.concepts(txt))
        for tok in ts:
            df[tok] = df.get(tok, 0) + 1

    scored: list[tuple[float, int, dict[str, Any]]] = []
    for idx, (r, ts, rc) in enumerate(zip(rows, row_tok_sets, row_concepts)):
        if col_concepts and not (rc & col_concepts):
            continue
        score = sum(1.0 / df[tok] for tok in (ts & led_toks))
        score += sum(1.5 / df[tok] for tok in (ts & file_toks))
        scored.append((score, idx, r))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if not scored or scored[0][0] < 1.0:
        return None
    if len(scored) > 1 and scored[0][0] <= scored[1][0] * 1.5:
        return None
    return scored[0][2]


def verdict_rate_period_check(
    record: dict[str, Any],
    units: list[dict[str, Any]],
    roots: list[Path] | None = None,
    *,
    typed_rows: dict[str, Any] | None = None,
    layout: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Check 1: verify rate x period joins against typed rows and rendered/stored findings.
    Returns (flags, joins, status_notes)."""
    status: list[str] = []
    joins = period_join_from_units(units, status=status)
    additive = [j for j in joins if j["is_additive"]]
    if not additive:
        if joins and not status:
            status.append("period join could not run: joined column has no verified summary total row")
        return [], joins, status

    vals = _strip_record_values(record)
    tpl = str(record.get("template_path") or record.get("template") or "")
    lay = layout or detect_columns_by_structure(tpl, list(vals), roots=roots)
    rows = lay["rows"]
    if not rows:
        status.append("period join could not run: template has no structured checklist rows")
        return [], joins, status

    flags: list[dict[str, Any]] = []
    for j in additive:
        target_row = _tie_row_to_ledger_by_tfidf(rows, j["ledger_title_text"], j["column"], j["ledger_file"])
        if target_row is None and typed_rows:
            target_row = next(
                (r for r in rows if isinstance((typed_rows.get(r["row_key"]) or {}).get("rate_period_check"), dict)),
                None,
            )
        if target_row is None:
            status.append(
                f"period join could not tie {j['column']} ({j['ledger_file']} vs {j['schedule_file']}) to a template row"
            )
            continue

        rk = target_row["row_key"]
        ffield = target_row["finding_field"]
        ftext = vals.get(ffield, "")
        fnums = [v for v, _d, _raw in review_call.numbers(ftext)]
        expected_net = abs(j["net_diff"])
        has_mismatch = j["mismatched_periods"] > 0 and expected_net > 0.01

        if typed_rows and rk in typed_rows:
            trow = typed_rows[rk] or {}
            fkind = str(trow.get("finding_kind") or "").strip()
            rpc = trow.get("rate_period_check")
            if has_mismatch and fkind == "meets":
                flags.append({
                    "check": "period_join", "kind": "PERIOD JOIN VERDICT CONTRADICTION",
                    "field": ffield, "row": rk,
                    "says": (
                        f"finding_kind is 'meets', but period join ({j['ledger_file']} vs {j['schedule_file']}, "
                        f"{j['column']}) shows {j['mismatched_periods']} of {j['total_periods']} periods differ "
                        f"for a net difference of {_fmt_money_or_num(expected_net)}"
                    ),
                    "fix": (
                        f"{ffield}: set finding_kind to does_not_meet and report the period-joined difference "
                        f"({j['mismatched_periods']} periods, net {_fmt_money_or_num(expected_net)})"
                    ),
                    "ask_fix": _ffl.period_verdict(
                        ffield, j["ledger_file"], j["schedule_file"], j["column"], j["mismatched_periods"], j["total_periods"],
                        j["mismatch_labels"][0], j["mismatch_labels"][-1], _fmt_money_or_num(expected_net)),
                })
            if has_mismatch and not isinstance(rpc, dict):
                flags.append({
                    "check": "period_join", "kind": "PERIOD JOIN CHECK MISSING",
                    "field": ffield, "row": rk,
                    "says": (
                        f"rate_period_check is null on a period-joined row where {j['mismatched_periods']} of "
                        f"{j['total_periods']} periods differ (net {_fmt_money_or_num(expected_net)})"
                    ),
                    "fix": f"{ffield}: populate rate_period_check from the verified period join SUM",
                    "ask_fix": _ffl.period_check_missing(
                        ffield, j["ledger_file"], j["schedule_file"], j["column"], j["mismatched_periods"], j["total_periods"],
                        _fmt_money_or_num(expected_net)),
                })
            elif isinstance(rpc, dict):
                got_mism = rpc.get("mismatched_periods")
                got_net = rpc.get("net_difference")
                if isinstance(got_mism, (int, float)) and int(got_mism) != int(j["mismatched_periods"]):
                    flags.append({
                        "check": "period_join", "kind": "PERIOD JOIN COUNT MISMATCH",
                        "field": ffield, "row": rk,
                        "says": f"rate_period_check.mismatched_periods={got_mism}, period join gives {j['mismatched_periods']}",
                        "fix": f"{ffield}: use the verified period count {j['mismatched_periods']} ({', '.join(j['mismatch_labels'])})",
                        "ask_fix": _ffl.period_count(ffield, j["ledger_file"], j["schedule_file"], int(got_mism), j["mismatched_periods"],
                                                     j["mismatch_labels"]),
                    })
                if isinstance(got_net, (int, float)) and abs(abs(float(got_net)) - expected_net) > 0.05:
                    flags.append({
                        "check": "period_join", "kind": "PERIOD JOIN FIGURE MISMATCH",
                        "field": ffield, "row": rk,
                        "says": f"rate_period_check.net_difference={got_net}, period join gives {_fmt_money_or_num(expected_net)}",
                        "fix": f"{ffield}: use the verified net difference {_fmt_money_or_num(expected_net)}",
                        "ask_fix": _ffl.period_figure(ffield, j["ledger_file"], j["schedule_file"], got_net, _fmt_money_or_num(expected_net)),
                    })

        if has_mismatch:
            has_exact_net = any(abs(abs(v) - expected_net) <= 0.05 for v in fnums)
            wrong_full_year = None
            if j["per_period_diffs"] and j["mismatched_periods"] < j["total_periods"]:
                ppd = abs(j["per_period_diffs"][0]["diff"])
                cand = round(ppd * j["total_periods"], 2)
                if abs(cand - expected_net) > 1.0 and any(abs(abs(v) - cand) <= 0.05 for v in fnums):
                    wrong_full_year = cand
            if wrong_full_year is not None:
                flags.append({
                    "check": "period_join", "kind": "PERIOD JOIN WRONG COUNT",
                    "field": ffield, "row": rk,
                    "says": (
                        f"row reports {_fmt_money_or_num(wrong_full_year)} (all {j['total_periods']} periods), "
                        f"but only {j['mismatched_periods']} periods ({j['mismatch_labels'][0]} to {j['mismatch_labels'][-1]}) "
                        f"differ; exact net difference is {_fmt_money_or_num(expected_net)}"
                    ),
                    "fix": (
                        f"{ffield}: replace {_fmt_money_or_num(wrong_full_year)} with {_fmt_money_or_num(expected_net)} "
                        f"({j['mismatched_periods']} periods x {_fmt_money_or_num(abs(j['per_period_diffs'][0]['diff']))})"
                    ),
                    "ask_fix": _ffl.period_wrong_count(
                        ffield, _fmt_money_or_num(wrong_full_year), j["total_periods"], j["ledger_file"], j["schedule_file"],
                        j["mismatched_periods"], j["mismatch_labels"][0], j["mismatch_labels"][-1], _fmt_money_or_num(expected_net),
                        _fmt_money_or_num(abs(j["per_period_diffs"][0]["diff"]))),
                })
            elif not has_exact_net:
                flags.append({
                    "check": "period_join", "kind": "PERIOD JOIN MISSING",
                    "field": ffield, "row": rk,
                    "says": (
                        f"period join ({j['ledger_file']} vs {j['schedule_file']}, {j['column']}) finds "
                        f"{j['mismatched_periods']} mismatched periods ({j['mismatch_labels'][0]} to {j['mismatch_labels'][-1]}) "
                        f"totalling {_fmt_money_or_num(expected_net)}, which is missing from {ffield}"
                    ),
                    "fix": (
                        f"{ffield}: state the verified period-joined difference of {_fmt_money_or_num(expected_net)} "
                        f"across {j['mismatched_periods']} periods ({j['mismatch_labels'][0]} to {j['mismatch_labels'][-1]})"
                    ),
                    "ask_fix": _ffl.period_missing(
                        ffield, j["ledger_file"], j["schedule_file"], j["column"], j["mismatched_periods"], j["mismatch_labels"][0],
                        j["mismatch_labels"][-1], _fmt_money_or_num(expected_net)),
                })

    return flags, joins, status


# ---------------------------------------------------------------------------
# Check 2: Row's own limit_check arithmetic (inside / outside) vs typed verdict
# ---------------------------------------------------------------------------
def _match_calc_to_row(args: dict[str, Any], rows: list[dict[str, Any]], titles: list[str]) -> int | None:
    """Match a limit_check calc strictly to its OWN template row (printed standard first, then row_block.match_row)."""
    cstd = _norm_header(str(args.get("standard") or ""))
    if cstd and len(cstd) >= 12:
        hits = []
        for idx, r in enumerate(rows):
            rstd = _norm_header(str(r.get("standard") or ""))
            if not rstd:
                continue
            if cstd == rstd or cstd in rstd or rstd in cstd:
                hits.append(idx)
        if len(hits) == 1:
            return hits[0]
    lbl = str(args.get("label") or "").strip()
    if lbl:
        idx = row_block.match_row(lbl, titles)
        if idx is not None and 0 <= idx < len(rows):
            return idx
    return None


def verdict_limit_agreement_check(
    record: dict[str, Any],
    *,
    roots: list[Path] | None = None,
    calc_rows: list[dict[str, Any]] | None = None,
    typed_rows: dict[str, Any] | None = None,
    layout: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Check 2: compare each checklist row's OWN checked limit_check arithmetic (inside / outside) against
    the row's typed verdict (finding_kind). Typed-only (ZERO word lists or phrase patterns on untyped text).
    Does NOT duplicate S23 d2's cross-round disagreement check."""
    if not typed_rows or not isinstance(typed_rows, dict):
        return []
    vals = _strip_record_values(record)
    tpl = str(record.get("template_path") or record.get("template") or "")
    lay = layout or detect_columns_by_structure(tpl, list(vals), roots=roots)
    rows = lay["rows"]
    if not rows:
        return []
    titles = [r["title"] for r in rows]

    per_row: dict[int, list[dict[str, Any]]] = {}
    for j, c in enumerate(record.get("calcs") or [], 1):
        if calc_rows is not None and j <= len(calc_rows) and (calc_rows[j - 1] or {}).get("inputs_bad"):
            continue
        a = c.get("args") if isinstance(c, dict) and isinstance(c.get("args"), dict) else {}
        if str(a.get("action") or "").strip().lower() != "limit_check":
            continue
        try:
            co = calculate_call._coerce_numbers(dict(a))
            res = calculate_call.calc_limit(
                co.get("value"), co.get("limit"), co.get("limit_kind"),
                co.get("unit"), co.get("value_unit"), co.get("limit_unit"),
            )
        except Exception:  # noqa: BLE001
            continue
        ridx = _match_calc_to_row(a, rows, titles)
        if ridx is None:
            continue
        per_row.setdefault(ridx, []).append(res)

    flags: list[dict[str, Any]] = []
    for ridx, calcs_list in sorted(per_row.items()):
        r = rows[ridx]
        rk = r["row_key"]
        ffield = r["finding_field"]
        trow = typed_rows.get(rk)
        if not isinstance(trow, dict):
            continue
        any_outside = any(x["inside"] is False for x in calcs_list)
        all_inside = all(x["inside"] is True for x in calcs_list)
        out_ex = next((x for x in calcs_list if x["inside"] is False), calcs_list[0])
        in_ex = calcs_list[0]
        fkind = str(trow.get("finding_kind") or "").strip()
        has_other_unmet = bool(trow.get("has_other_unmet_requirement"))
        if any_outside and fkind == "meets":
            flags.append({
                "check": "limit_verdict", "kind": "LIMIT VERDICT CONTRADICTION",
                "field": ffield, "row": rk,
                "says": (
                    f"typed verdict is 'meets', but this row's own limit_check "
                    f"({out_ex['value']} {out_ex['value_unit']} vs {out_ex['kind']} {out_ex['limit']} {out_ex['limit_unit']}) "
                    f"is outside the limit"
                ),
                "fix": (
                    f"{ffield}: hand to the User to decide which reading matches the standard — "
                    f"checked limit_check ({out_ex['value']} {out_ex['value_unit']} vs {out_ex['kind']} "
                    f"{out_ex['limit']} {out_ex['limit_unit']}) says outside the limit while typed finding_kind says meets"
                ),
                "ask_fix": _ffl.limit_verdict(ffield, True, out_ex["value"], out_ex["value_unit"], out_ex["kind"], out_ex["limit"], out_ex["limit_unit"]),
            })
        elif all_inside and fkind == "does_not_meet" and not has_other_unmet:
            flags.append({
                "check": "limit_verdict", "kind": "LIMIT VERDICT CONTRADICTION",
                "field": ffield, "row": rk,
                "says": (
                    f"typed verdict is 'does_not_meet' with has_other_unmet_requirement=False, but this row's own "
                    f"limit_check ({in_ex['value']} {in_ex['value_unit']} vs {in_ex['kind']} {in_ex['limit']} {in_ex['limit_unit']}) "
                    f"is inside the limit"
                ),
                "fix": (
                    f"{ffield}: hand to the User to decide which reading matches the standard — "
                    f"checked limit_check ({in_ex['value']} {in_ex['value_unit']} vs {in_ex['kind']} "
                    f"{in_ex['limit']} {in_ex['limit_unit']}) says inside the limit while typed finding_kind says does_not_meet "
                    f"(or set has_other_unmet_requirement=True if a separate non-numeric requirement is unmet)"
                ),
                "ask_fix": _ffl.limit_verdict(ffield, False, in_ex["value"], in_ex["value_unit"], in_ex["kind"], in_ex["limit"], in_ex["limit_unit"]),
            })

    return flags


# ---------------------------------------------------------------------------
# Bench-only typed struck-clause check (ZERO untyped stem matching)
# ---------------------------------------------------------------------------
def _whole_deleted_clauses(
    record: dict[str, Any],
    units: list[dict[str, Any]],
    roots: list[Path] | None = None,
) -> list[dict[str, Any]]:
    accepted_units = [u for u in units if not u.get("form") and "struck" not in str(u.get("place") or "").lower()]
    acc_spans = review_call.clause_spans(accepted_units)
    acc_labels: dict[str, set[str]] = {
        fn: {str(sp.get("label") or "").lower() for sp in sps if sp.get("label")}
        for fn, sps in acc_spans.items()
    }
    out: list[dict[str, Any]] = []
    done_files: set[str] = set()
    for ev in record.get("reads") or []:
        p, err = review_call.resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
        if err or p is None or p.suffix.lower() != ".docx" or p.name in done_files or review_call._is_own_output(p):
            continue
        done_files.add(p.name)
        rl = local_docs.docx_redline(p)
        if not rl or not rl.get("changes"):
            continue
        whole_dels = [
            c for c in rl.get("changes") or []
            if isinstance(c, dict) and c.get("kind") == "deleted" and c.get("whole") and c.get("clause")
        ]
        if not whole_dels:
            continue
        file_acc = acc_labels.get(p.name, set())
        by_root: dict[str, list[dict[str, Any]]] = {}
        for c in whole_dels:
            cl = str(c.get("clause") or "").lower()
            root_cl = cl.split(".")[0]
            if any(lab == cl or lab.startswith(cl + ".") for lab in file_acc):
                continue
            by_root.setdefault(root_cl, []).append(c)
        for root_cl, items in by_root.items():
            has_live_root = any(lab == root_cl or lab.startswith(root_cl + ".") for lab in file_acc)
            clauses_set = {str(c.get("clause") or "").lower() for c in items}
            if not has_live_root:
                clauses_set.add(root_cl)
            texts = [str(c.get("text") or "") for c in items]
            heading_words: set[str] = set()
            for h in (t for t in texts if len(t) <= 80):
                heading_words |= set(row_block._words(re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", h)))
            out.append({"file": p.name, "root_clause": root_cl, "clauses": sorted(clauses_set), "heading_words": heading_words})
    return out


def verdict_struck_typed_check(
    record: dict[str, Any],
    units: list[dict[str, Any]],
    roots: list[Path] | None = None,
    *,
    typed_rows: dict[str, Any] | None = None,
    struck_span_ids: set[str] | None = None,
    span_clause_map: dict[str, str] | None = None,
    layout: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Typed-only struck-clause check: refuses typed finding_kind=='meets' and has_change==False when a clause
    was wholly deleted by a tracked change with no surviving accepted text. Returns [] when typed_rows is absent."""
    if not typed_rows:
        return []
    deleted_groups = _whole_deleted_clauses(record, units, roots=roots)
    if not deleted_groups:
        return []
    vals = _strip_record_values(record)
    tpl = str(record.get("template_path") or record.get("template") or "")
    lay = layout or detect_columns_by_structure(tpl, list(vals), roots=roots)
    rows = lay["rows"]
    if not rows:
        return []
    struck_set = set(struck_span_ids or ())
    span_cl = dict(span_clause_map or {})
    flags: list[dict[str, Any]] = []
    for r in rows:
        rk = r["row_key"]
        trow = typed_rows.get(rk)
        if not isinstance(trow, dict):
            continue
        cfield, chfield, ffield = r["clause_field"], r["change_field"], r["finding_field"]
        cval = vals.get(cfield, "")
        cited_labs = set(review_call.cell_refs(cval)) if cval else set()
        row_title_words = set(row_block._words(r["title"]))
        sids = list(trow.get("quote_span_ids") or [])
        all_struck = bool(sids and struck_set and all(sid in struck_set for sid in sids))
        span_labs = {span_cl[sid].lower() for sid in sids if sid in span_cl and span_cl[sid]}
        matched_del = None
        for dg in deleted_groups:
            dset = set(dg["clauses"])
            all_labs = cited_labs | span_labs
            lab_hit = any(lab in dset or any(lab.startswith(d + ".") or d.startswith(lab + ".") for d in dset) for lab in all_labs)
            title_hit = bool(dg["heading_words"]) and bool(row_title_words) and (
                dg["heading_words"] <= row_title_words or row_title_words <= dg["heading_words"]
            )
            if lab_hit or title_hit or all_struck:
                matched_del = dg
                break
        if matched_del is None:
            continue
        if str(trow.get("finding_kind") or "").strip() == "meets":
            flags.append({
                "check": "struck_typed", "kind": "STRUCK CLAUSE CANNOT MEET",
                "field": ffield, "row": rk,
                "says": (
                    f"finding_kind is 'meets', but clause {matched_del['root_clause']} in {matched_del['file']} "
                    f"was deleted in full by a tracked change with no surviving accepted text"
                ),
                "fix": f"{ffield}: set finding_kind to does_not_meet (clause {matched_del['root_clause']} was struck out in full)",
                "ask_fix": _ffl.struck_meets(ffield, matched_del["root_clause"], matched_del["file"]),
            })
        if chfield and (trow.get("has_change") is False or not (trow.get("change_ref_ids") or [])):
            flags.append({
                "check": "struck_typed", "kind": "STRUCK CLAUSE UNREPORTED CHANGE",
                "field": chfield, "row": rk,
                "says": (
                    f"change column reports no change, but clause {matched_del['root_clause']} "
                    f"was deleted in full in {matched_del['file']}"
                ),
                "fix": f"{chfield}: set has_change=true and select the [CHGn] ID(s) deleting clause {matched_del['root_clause']}",
                "ask_fix": _ffl.struck_change(chfield, matched_del["root_clause"], matched_del["file"]),
            })
    return flags


# ---------------------------------------------------------------------------
# Bench-only fail-closed second standard-only direction check (CRISSA_FILL_LIMIT_DIR_SECOND)
# ---------------------------------------------------------------------------
def verdict_limit_dir_second_check(
    rows: list[dict[str, Any]],
    typed_rows: dict[str, Any] | None,
    independent_directions: dict[str, Any] | None,
    *,
    error: str = "",
) -> list[dict[str, Any]]:
    """Strictly fail-closed check of a second standard-only direction reading against typed limit_check rows.
    Holds and names the row whenever the second call failed, omitted the row, gave self-contradictory examples,
    or disagreed with the row's limit_kind."""
    if not typed_rows:
        return []
    flags: list[dict[str, Any]] = []
    for r in rows:
        rk = r["row_key"]
        trow = typed_rows.get(rk)
        if not isinstance(trow, dict) or not isinstance(trow.get("limit_check"), dict):
            continue
        tlc = trow["limit_check"]
        ffield = r["finding_field"]
        tk = calculate_call.limit_kind_of(tlc.get("limit_kind"))
        if not tk or not isinstance(tlc.get("value"), (int, float)) or not isinstance(tlc.get("limit"), (int, float)):
            continue
        if error:
            flags.append({
                "check": "limit_dir_second", "kind": "LIMIT DIRECTION SECOND CHECK FAILED",
                "field": ffield, "row": rk,
                "says": f"independent standard-only direction check could not run ({error}); failing closed",
                "fix": f"{ffield}: re-run standard-only direction check for {r['standard']!r}",
            })
            continue
        ind = (independent_directions or {}).get(rk) if isinstance(independent_directions, dict) else None
        if not isinstance(ind, dict) or not ind.get("limit_kind"):
            flags.append({
                "check": "limit_dir_second", "kind": "LIMIT DIRECTION SECOND CHECK MISSING",
                "field": ffield, "row": rk,
                "says": "independent standard-only direction check gave no limit_kind for this row; failing closed",
                "fix": f"{ffield}: verify limit_kind against printed standard ({r['standard']!r})",
            })
            continue
        ind_kind = calculate_call.limit_kind_of(ind.get("limit_kind"))
        ind_dir = calculate_call.limit_direction(ind_kind)
        if not ind_dir:
            flags.append({
                "check": "limit_dir_second", "kind": "LIMIT DIRECTION SECOND CHECK INVALID",
                "field": ffield, "row": rk,
                "says": f"independent standard-only direction check returned unknown limit_kind={ind.get('limit_kind')!r}",
                "fix": f"{ffield}: verify limit_kind against printed standard ({r['standard']!r})",
            })
            continue
        # Contradictory examples MUST fail closed (never silently skipped!)
        if ind.get("limit") is not None and ind.get("example_value_that_meets") is not None and ind.get("example_value_that_fails") is not None:
            try:
                im = calculate_call.calc_limit(ind["example_value_that_meets"], ind["limit"], ind_kind)
                if_ = calculate_call.calc_limit(ind["example_value_that_fails"], ind["limit"], ind_kind)
                if im["inside"] is not True or if_["inside"] is not False:
                    flags.append({
                        "check": "limit_dir_second", "kind": "LIMIT DIRECTION SECOND CHECK INVALID",
                        "field": ffield, "row": rk,
                        "says": (
                            f"independent direction check examples contradict limit_kind={ind_kind!r} "
                            f"(meets={ind['example_value_that_meets']} -> {im['inside']}, "
                            f"fails={ind['example_value_that_fails']} -> {if_['inside']}); failing closed"
                        ),
                        "fix": f"{ffield}: verify limit_kind against printed standard ({r['standard']!r})",
                    })
                    continue
            except Exception as exc:  # noqa: BLE001
                flags.append({
                    "check": "limit_dir_second", "kind": "LIMIT DIRECTION SECOND CHECK INVALID",
                    "field": ffield, "row": rk,
                    "says": f"independent direction check examples could not be checked ({exc}); failing closed",
                    "fix": f"{ffield}: verify limit_kind against printed standard ({r['standard']!r})",
                })
                continue
        cv, clim = float(tlc["value"]), float(tlc["limit"])
        cdir = calculate_call.limit_direction(tk)
        on_boundary = abs(cv - clim) < 1e-9
        strict_flip = on_boundary and ((tk in calculate_call._STRICT_KINDS) != (ind_kind in calculate_call._STRICT_KINDS))
        if cdir != ind_dir or strict_flip:
            flags.append({
                "check": "limit_dir_second", "kind": "LIMIT DIRECTION MISMATCH VS INDEPENDENT",
                "field": ffield, "row": rk,
                "says": (
                    f"row used limit_kind={tk!r} (dir={cdir}) for value={_fmt_money_or_num(cv)} vs "
                    f"limit={_fmt_money_or_num(clim)}, but independent standard-only check gave "
                    f"limit_kind={ind_kind!r} (dir={ind_dir})"
                ),
                "fix": f"{ffield}: resolve direction mismatch against printed standard ({r['standard']!r})",
            })
    return flags
