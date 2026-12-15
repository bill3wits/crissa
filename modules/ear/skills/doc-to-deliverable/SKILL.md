---
name: doc-to-deliverable
description: Use when the person wants local PDF, Excel, or Word deal files reviewed, numbers checked with calculate, shown on the sheet, and filled into a local template in the output folder.
metadata:
  made-by: crissa
  made-on: "2026-12-12"
  tools: "list_documents read_document calculate display fill_template remember"
---

# Document to deliverable

Review local PDF, Excel (.xlsx), Word (.docx), or text files in the allowlisted documents folder, compute financial metrics locally, show a structured summary on the sheet, and fill a local template into the configured output folder.
This file is a written procedure. Every step uses local tools already loaded; every tool in this workflow runs when the User is identified.

## Facts and standards

- **Local tools only.** This workflow uses `list_documents`, `read_document`, `calculate`, `display`, `fill_template`, and `remember` on files already on this machine.
- **Sourced figures.** Every figure and term comes from the local documents or from `calculate`, with its source filename and page number or sheet/cell named.
- **Mismatches surfaced.** When two documents give different figures for the same item, state both values with each document's page or cell and flag the discrepancy clearly.
- **Missing fields marked plainly.** When a template field is absent from every document, write `Not stated` and report it in the summary.
- **Exact local math.** Use `calculate` (`cap_rate`, `mortgage`, `npv`, `irr`, `date_diff`, or `expr`) for every derived metric, and cite the inputs used.
- **Worked-out figures go through `calculate` first.** A gap, a difference, a sum, a share or any other figure worked out from other figures is run through `calculate` with the source figures, and only then written into a template or a summary. A figure written by hand cannot be traced and the check will not clear it.
- **The check runs after every fill.** The filled file is saved as a DRAFT (the name ends in -DRAFT); the check of every figure runs by itself and its result comes back with the fill. A clear check writes a CHECKED copy; for each figure it lists as not traced, run `calculate` on it with the source figures (or read the document that gives it), then call `review_deliverable` once more.
- **Fresh output files.** `fill_template` writes into the single configured output folder using a new filename (or the next free filename it offers when a name is already taken).

## When to use

- The person placed a PDF offering memo, Excel rent roll or trailing-twelve-month workbook, loan term sheet, Word memo, or analysis template in the documents folder and wants figures verified, shown on the screen, or filled into a template.

## Steps

1. Speak one short opening line saying you are checking the documents folder, keeping the procedure itself silent.
2. Call `list_documents` (`folder="documents"`) when you need the exact paths of the source files and template.
3. Call `read_document` with `list_only=true` first on multi-page PDFs or multi-sheet Excel workbooks to see page counts and sheet names, then read the needed pages or sheets (continuing through any remaining pages or sheets if a truncation notice appears).
4. Cross-check key numbers across all documents (such as offering memo vs. rent roll, T-12, and loan term sheet) and note any discrepancy with exact page or cell references.
5. Call `calculate` for every requested or implied deal metric (going-in cap rate, NOI, annual debt service, monthly payment / balloon balance, DSCR, LTV, cash-on-cash return, NPV, IRR, lease term days). For every covenant, minimum, or maximum named in the documents (such as a minimum DSCR or maximum LTV), pass `threshold` (and `threshold_kind="min"` or `"max"`) to `calculate` and report the tool's exact comparison verdict in words.
6. Put a concise, structured summary on the screen with `display` listing each source file, verified metric, discrepancy, and missing field, and speak the top 2–3 takeaways concisely.
7. When a template fill is requested, call `fill_template` with `inspect_only=true` first to list every `{{placeholder}}`, map each placeholder to a sourced value, a `calculate` result, or `Not stated` when absent, then call `fill_template` to save the filled copy into the output folder and report the written filename plus any `Not stated` or unfilled fields.
8. Save one short memory line with `remember` recording the date, source files, and output filename.

## Done when

The person has heard the headline numbers and any discrepancies, seen the structured summary on the sheet, every derived figure came from `calculate` with its inputs, every filled figure traces to a document page or cell, missing fields are marked `Not stated`, and any filled template is saved cleanly in the output folder.
