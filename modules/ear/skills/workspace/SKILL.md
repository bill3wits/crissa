---
name: workspace
description: Use when a project folder is made or opened, when a paper arrives, or when a file is to be named or saved: where work lives across companies and projects, folder layout, outputs vs drafts, naming, and companion skills.
metadata:
  made-by: crissa
  made-on: "2026-12-30"
  tools: "project"
---
This page says where work lives and how project folders are organized. An office may replace it in its state home.
- Top-level folders under `Projects/` may be companies, funds, clinics, or practices (for example, `Projects/<Company-Name>/`), each with its own `Intake/`, `Library/`, optional company `AGENT.md`, and projects underneath. Standalone personal projects live directly under `Projects/<Project-Name>/`.
- When the User has more than one company or office under `Projects/`, ask which one a new project belongs under and pass `under="<Company-Name>/..."` to `project(verb="new")`.
- New papers arrive in `Intake/`; reference papers stay in `Library/`. Copy papers into a project instead of moving them.
- Each project folder holds three subfolders and three notes:
  - `sources/`: copies as received under their original names. Never edit, rename, or write here.
  - `drafts/`: project-scoped working drafts written directly inside the project.
  - `notes/`: papers list, workings, research notes, and dated notes.
  - `README.md`: what the folder is, who opened it, and when.
  - `PLAN.md`: numbered pieces of work with an owner and state.
  - `AGENT.md`: the folder's running memory in eight fixed sections. Points to `PLAN.md` and does not repeat it.
- Plain truth on `outputs/` vs `drafts/`: filled templates and checked deliverables written by `fill_template` and background jobs are saved in the workspace `outputs/` folder (`*-DRAFT.*` until the checker stamps `*-CHECKED.*`). Working drafts written directly inside a project go in its `drafts/` folder. Always record the exact file name and folder (`outputs/` or `drafts/`) in `AGENT.md` under `Done` and `Where things are` so every deliverable is easy to find.
- Name files you create in four parts joined by underscores: date, short hyphenated type, version, status (example: `2027-01-04_screening-memo_v02_DRAFT.docx`). Never overwrite an older version; never mark a file `CHECKED` yourself.
- Nothing in a project is deleted, and never move, delete, or rename someone else's file. Mark finished projects done in `AGENT.md` and `PLAN.md`.
- Companion skills (open by exact name with `skill(action="read", name=...)`): `new-project`, `agent-notes`, `finance-workspace`, `legal-workspace`, and `medical-workspace`.
