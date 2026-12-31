# How this example is laid out and how to copy it
Every name here is invented: firms, fund, properties, brokers, clients, people, numbers and dates. Any likeness to a real one is chance.
## What is here
- Marrowfield-Capital/: an investment office laid out by the finance-workspace skill. Intake/, Library/, and one fund folder,
  Marrowfield-Value-Fund-II/, holding deal-log.csv, the fund's AGENT.md, Pipeline/1-Screening, 2-Underwriting, 3-Under-Contract, Owned, Passed.
  Deals: Pacific-Palms (screening; its sources/ hold the invented demo papers) and Larkspur-Industrial-Center (under contract, work under way).
- Sampleford-Law/: a law office laid out by the legal-workspace skill. Intake/, Library/, and Clients/ with three clients:
  1042-Otterbrook-Bakery (matters 1042-001-Lease-Renewal and 1042-002-Supplier-Claim, work under way),
  1071-Quillfeather-Mapworks (1071-001-Office-Lease-Review) and 1088-Harborview-Dental (1088-001-Services-Agreement-Review),
  whose sources/ hold invented demo papers (real PDF, Word and Excel files, for trying the assistant on).
- Cedar-Ridge-Clinic/: an outpatient clinic laid out by the medical-workspace skill. Intake/, Library/, and Cases/ with case-log.csv,
  a clinic-wide AGENT.md, and two cases named by code, initials, and short administrative type (no full patient names or diagnoses in folder
  names): CR-1988-TK-PreVisit-Prep (work under way) and CR-2041-MR-Prior-Auth (whose sources/ hold invented demo papers: PDF, JPEG, Word and Excel).
## How to read it
- Every project folder (a deal, a matter, a case) holds sources/, drafts/, notes/, README.md, PLAN.md and AGENT.md, as the workspace skill says.
- The demo folders (Pacific-Palms, 1071-001, 1088-001, CR-2041-MR-Prior-Auth) show a folder as the new-project skill leaves it: README, PLAN and AGENT.md started,
  deliverables named in PLAN.md, nothing made yet. Their AGENT.md holds no facts about the deal or the papers, on purpose:
  the facts come from their own papers.
- The other folders show work under way: an open gap waiting on something, a dated decision, a DRAFT deliverable with a starred,
  footnoted close call. Their figures are made up to show the habit. They are nobody's real numbers.
- Each file, except the demo papers, is a plain-text stand-in of a line or two. A real office would hold PDFs, Word files and spreadsheets under the same
  names, ending .pdf, .docx or .xlsx instead of .txt, .md or .csv. Received papers keep the names they came with.
- Intake/ and Library/ would hold the originals; each project's sources/ holds copies. The stand-ins sit in sources/ only, to keep the example small.
- Empty folders are on purpose: nothing is in that stage yet.
## How to copy it
1. Copy the office folder that is closer to yours. Delete the invented projects you do not want; keep one as a pattern.
2. Rename the stage, client or case folders to your own words, and change the matching lines in your copy of the finance-workspace, legal-workspace or medical-workspace skill (see SETUP-GUIDE.md, section 4).
3. Set up a real project with the new-project skill, by hand or by asking the assistant. Compare the result with a demo folder.
SETUP-GUIDE.md, beside this file, says the rest.
