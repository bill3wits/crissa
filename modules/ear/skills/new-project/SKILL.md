---
name: new-project
description: Use when the User wants to start a piece of work taking several steps or sittings. Check existing companies with project list, confirm company and goal, create the folder with project new, rough out the plan, and keep AGENT.md current.
metadata:
  made-by: crissa
  made-on: "2026-12-30"
  tools: "project"
---

# New project

A project is a folder under `Projects/` (directly, or under a company/fund/client folder via `under`) with `README.md`, `PLAN.md`, `AGENT.md` (when workspace pages are on), and folders for `notes/`, `drafts/`, and `sources/`. Every step uses the `project` tool; nothing runs by itself.

## When to use

- The User wants to start, plan, or work through something that takes more than one step or sitting.
- They say "new project", or describe work bigger than a single answer.

## Steps

1. Check existing companies and projects with `project(verb="list")`. If the User has more than one company, fund, clinic, or office under `Projects/`, ask which one the new project belongs under.
2. Ask for a short project name if none was given. Say the goal back in one sentence and confirm before creating the folder.
3. Read `workspace` and `agent-notes` via `skill(action="read", name=...)`, plus `finance-workspace`, `legal-workspace`, or `medical-workspace` when the work matches that office, for naming and minimum deliverables.
4. Call `project(verb="new", name=..., under=..., goal=..., for_whom=...)`. Omit `under` only for a standalone personal project directly under `Projects/`.
5. Rough out 4 to 8 numbered pieces, each a small outcome with an owner (`crissa` or `user`), and call `project(verb="plan", name=..., pieces=...)`. Put decisions or papers needed from the User in `user`.
6. Say the pieces in one short spoken line; "open the project" puts the plan on the board.
7. As work progresses, call `project(verb="step", ...)` (use `for review` with a one-line handoff when ready) and `project(verb="note", ...)` to keep `AGENT.md` current when pieces finish, gaps open or close, or decisions are made. Use `project(verb="park", ...)` for notes to save for later.

## Rules

- Never read the plan or these steps aloud; say one line and put details on the board.
- Filled templates and checked deliverables written by `fill_template` and background jobs go in the workspace `outputs/` folder (`*-DRAFT.*` / `*-CHECKED.*`). Working drafts written directly inside a project go in its `drafts/` folder. Record exact file names and folders (`outputs/` or `drafts/`) in `AGENT.md`.
- Copy source papers into `sources/`; never edit, rename, or move originals out of `Intake/` or `Library/`.
- Nothing in a project is deleted. Mark finished projects done in `PLAN.md` and `AGENT.md`.
