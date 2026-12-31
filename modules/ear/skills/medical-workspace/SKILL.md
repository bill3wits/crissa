---
name: medical-workspace
description: Use when the work is a case for an outpatient clinic: privacy-first folders, incoming papers, the case log, PHI-minimized AGENT.md notes, and what intake, prior-auth, and pre-visit prep must produce.
metadata:
  made-by: crissa
  made-on: "2026-12-30"
  tools: "project"
---
This page lays the workspace page over administrative and chart-prep work for an outpatient clinic. The clinic may edit it by hand at any time.
- Top folders: Intake/ (incoming referrals, faxes, portal PDFs), Library/ (payer policies, blank clinic templates, fee and rule sheets), and Cases/ (active and closed work items).
- Cases/ holds case-log.csv, a clinic-wide AGENT.md (policies, sign-off rules, clinic contacts), and one folder per case.
- Privacy-first naming: name each case folder with an internal case or MRN code, initials, and a short administrative type, such as Cases/CR-2041-MR-Prior-Auth/ or Cases/CR-1988-TK-PreVisit-Prep/. Never put a full patient name or diagnosis in a folder or file name.
- Cross-reference stays in case-log.csv using the case code or MRN only; full identity stays in the clinic's restricted EHR or roster.
- Inside each case folder: sources/ (immutable copies as received), drafts/ (marked DRAFT until checked and clinician-signed), notes/ (papers list and working notes), README.md, PLAN.md, and AGENT.md (the exact eight headings).
- Keep AGENT.md PHI-minimized: dates, status, missing items, owner, and document pointers only. Do not write patient full names, diagnoses, or narrative clinical history in AGENT.md.
- Incoming papers arrive in Intake/. Log the case in case-log.csv the same day (date received, case code, type, payer, stage, next action, owner), copy the papers unchanged into sources/, and start the papers list in notes/.
- Minimum deliverables by workflow stage, with example names:
- Intake check: 2026-12-29_intake-checklist_v01_DRAFT.xlsx (identifiers, signatures, missing records, allergy and medication match).
- Prior authorization: 2026-12-29_prior-auth-brief_v01_DRAFT.docx (policy criteria against source facts, date counts, discrepancies, questions for the clinician).
- Pre-visit prep: 2026-12-29_previsit-summary_v01_DRAFT.docx (pending orders, recent imaging or lab cover sheets received, open items before the visit).
- Any packet returning signed from a clinician, patient, or payer is a received paper: copy it into sources/.
- Sign-off boundary: nothing is submitted to a payer or shared with a patient or outside provider without supervising clinician or authorized staff review and explicit yes.
- When a case finishes or closes, mark it done in AGENT.md, PLAN.md, and case-log.csv with the date and outcome. Never delete a case folder or its papers.
