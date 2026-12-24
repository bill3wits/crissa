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
- **Try before "Not stated".** A field no document states is first tried as a calculation: when the figures the documents state give it (a ratio, a return, a coverage, a payment, a gap, a total), run `calculate` with those figures and write its result. Only a field no stated figure can answer reads `Not stated`.
- **Stated or worked out, said each time.** A figure a document states is reported with its place (file, page or cell); a figure worked out is reported with its inputs, each with the place that states it. The file marks every worked-out figure with a star and a note keyed by the field's label under the table saying how it was worked out and from what; a `Not stated` field gets a star and a note saying what is missing. The star and the note are made by the fill itself from where each figure came from; the values are written plainly.
- **Spoken, short.** Say a filled file is "a draft, not yet checked" until the check clears it, then "checked". Say a starred figure is worked out and not stated in the documents (a few words, once per figure in a reply). Name a `Not stated` field with what is missing.
- **Exact local math.** Use `calculate` (`cap_rate`, `mortgage`, `npv`, `irr`, `date_diff`, or `expr`) for every derived metric, and cite the inputs used.
- **Worked-out figures go through `calculate` first.** A gap, a difference, a sum, a share or any other figure worked out from other figures is run through `calculate` with the source figures, and only then written into a template or a summary. A figure written by hand cannot be traced and the check will not clear it.
- **The check runs after every fill.** The filled file is saved as a DRAFT (the name ends in -DRAFT, and the first sheet or the top of the file shows DRAFT in bold red); the check of every figure runs by itself and its result comes back with the fill. A clear check writes a CHECKED copy, which has no DRAFT mark and keeps the stars and the notes. A starred figure is traced to its calculation and the calculation's inputs to the documents; for each figure the check lists as not traced, run `calculate` on it with the source figures (or read the document that gives it), then call `review_deliverable` once more.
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
7. When a template fill is requested for the documents of a project or folder, start it as a background job (`start_background_job`, kind helpers, the template and every document of the folder); call `fill_template` directly only to change a few values. For a few values: call `fill_template` with `inspect_only=true` first to list every `{{placeholder}}`, map each placeholder to a sourced value, a `calculate` result, or `Not stated` when no stated figure answers it, then call `fill_template` to save the filled copy into the output folder and report the written filename plus any `Not stated` or unfilled fields.
8. Save one short memory line with `remember` recording the date, source files, and output filename.

## Done when

The person has heard the headline numbers and any discrepancies, seen the structured summary on the sheet, every derived figure came from `calculate` with its inputs, every filled figure traces to a document page or cell, every worked-out figure carries its star and note, missing fields read `Not stated*` with what is missing, the file is called a draft until the check clears it, and any filled template is saved cleanly in the output folder.
