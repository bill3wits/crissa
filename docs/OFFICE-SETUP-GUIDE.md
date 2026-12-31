# Setting up your office: a guide for the person, in plain words
These habits apply when the workspace pages are turned on (the switch CRISSA_WORKSPACE_PAGES, which ships on as 1; set it to 0 to turn them off). They are new and not yet widely tried: treat them as a starting point to adjust, not a finished method.

This is how an office makes the pages and folders its own, in about an afternoon. You need no code. The shipped pages are read-only inside the kit (an update would replace an edit made there); your own copy goes in your state home, as section 4 says.

## 1. What the pieces are
- The workspace pages are skills, one folder each, in the kit under modules/ear/skills/: workspace/SKILL.md (where work lives, the folders of a project, file names, when work is done), agent-notes/SKILL.md (how the folder's memory is kept), finance-workspace/SKILL.md, legal-workspace/SKILL.md and medical-workspace/SKILL.md (the folders of a deal, a matter or a clinic case), and new-project/SKILL.md (starting a piece of work). Only workspace is on the assistant's list; the others are opened by name when the work needs them.
- The document pages say how to read papers and write answers: general-documents.md, answer-form.md, finance.md, legal.md, medical.md and office.md, in modules/ear/skills/documents/. They are read by the job that fills a template from papers, when that job's own switch (CRISSA_JOB_OPEN_LOOP) is on.
- AGENT.md: the memory of one project folder: facts, state, open gaps. Never rules.
- README.md and PLAN.md in each project: what the folder is, and the pieces of work with their owner and state.
- The program itself keeps the promises (for example, nothing is sent off the machine without your yes). The pages say how to do things well.

## 2. Copy the example office (20 minutes)
- Open examples/example-office/ and read its README.md. Every name in it is invented.
- Copy Marrowfield-Capital/ if you buy or invest, Sampleford-Law/ if you practise law, Cedar-Ridge-Clinic/ if you run an outpatient clinic, both (finance and legal), or all three.
- To make the copy by script: python3 scripts/example-office-install.py --to <your folder> --office finance, legal, medical, both or all. Nothing already there is overwritten.
- Or ask the assistant for the example office (the project tool's example verb): it makes the same copy in Projects/Example-Office.
- Rename the top folder to your office's name. Delete the invented projects you do not need, but keep one as a pattern.
- Multiple companies: if you run more than one company, fund, clinic, or practice, keep one top-level folder per company under `Projects/<Company-Name>/` (for example, `Projects/Acme-Capital/` and `Projects/Acme-Holdings/`), each with its own `Intake/`, `Library/`, optional `AGENT.md`, and projects underneath. Pass `under="<Company-Name>/..."` when starting a new project.

## 3. Rename the folders to your own words (20 minutes)
- Finance: if your office says "Sourcing" rather than "Screening", or "Portfolio" rather than "Owned", rename the folders,
  then make the same change in your copy of the finance-workspace page (section 4). Keep the numbers in front of the stage names so they sort in order.
- Law: if you number clients and matters differently, rename one client and one matter to your pattern,
  then change the example names in your copy of the legal-workspace page.
- Clinic: keep folder and file names privacy-first (code or MRN, initials, and short administrative type; never a full patient name or diagnosis),
  and update your copy of the medical-workspace page if your clinic uses different folder or stage names.
- Keep the same names inside every project (sources, drafts, notes) so anyone can find things in any folder.

## 4. Where your own pages go, and how they replace the shipped ones
Your state home is the folder named by CRISSA_HOME (otherwise the avatar manifest's state_home). The kit reads your pages from its skills folder, <state home>/skills/.
- A workspace page is a folder: <state home>/skills/<name>/SKILL.md, for example <state home>/skills/finance-workspace/SKILL.md. Copy the shipped SKILL.md there and edit the copy. It must start with a front-matter block between --- lines, like the shipped file's, with a name equal to the folder's name and a description; without them the page is not read. A page of the same name as a shipped one replaces it; a page with a new name is added.
- A document page is a plain file: <state home>/skills/<file name>.md, for example <state home>/skills/answer-form.md. A file of the same name as a shipped document page replaces it for the job that fills templates. Any other .md file in that folder is offered to the same job as an extra page.
- The folder's own template, AGENT-TEMPLATE.md, works the same way: your copy in <state home>/skills/ replaces modules/ear/skills/AGENT-TEMPLATE.md, and a copy that does not keep the eight headings in order is ignored.
- If your own page is missing or cannot be read, the shipped one is used.

## 5. Edit the pages (an hour)
Read each page once. Most lines are general good practice. These are the judgement calls your office should own:
- answer-form.md: how dates, money and percentages are written, and what goes in a cell when the papers are silent.
- finance.md: which basis you use for ratios and adjustments, and which is "the more careful one".
- finance-workspace: your stage names, the fund's tests, the verdict words, what each stage must produce.
- legal.md and legal-workspace: your review standard, your risk or status words, how you mark work product, who enters and who checks calendar dates.
- medical.md and medical-workspace: your clinic's sign-off boundary, privacy-first naming pattern, PHI-minimization rule for AGENT.md, and minimum deliverables for intake, prior-auth, and pre-visit prep.
- office.md: tone, sign-off, and who may approve anything that is sent.
Cross out what does not fit you. Add a line where your office does something its own way. Keep lines short.

## 6. Add your templates and minimum deliverables (an hour)
- Put your own templates (screening memo, investment memo, issues list, checklists) in your Library folder.
- On the page for that kind of work, list the minimum deliverables for each stage, with an example file name, like the ones already there.
- If a stage has no list, the assistant will ask once what you expect. Write the answer into the page so it is not asked again.

## 7. Add a new kind of project by hand
- Copy the example project closest to it (a deal or a matter folder) and rename the copy. Keep sources, drafts and notes.
- Edit its README.md (what the folder is), PLAN.md (the pieces of work) and AGENT.md (the eight sections: keep the headings and their order).
- Put your copy under a fund or client folder, not inside another project and not inside a sources, drafts or notes folder.
- If the new kind needs its own habits, write a page for it as in section 4 (a folder with a SKILL.md) and name it in your workspace page.
- Or ask the assistant to start it: the project tool's new verb makes the same folders and a fresh AGENT.md.

## 8. Check that it worked (15 minutes)
- Put a few papers in Intake and ask for a new project for them.
- Look at the folder: the name follows your convention; README.md, PLAN.md and AGENT.md exist. Papers are copied into sources by you or by the assistant's file tools; the project tool never writes into sources.
- Read AGENT.md: the eight sections are there, and PLAN.md lists your minimum deliverables.
- Ask for the first deliverable. Check the file name and the DRAFT mark. Only the check after the work makes a CHECKED copy.
- If something is off, change the page, not the folder, and try again.

## What is general, what you add, and where an adviser helps
- General, and ships with the product: the folder habit (sources, drafts, notes, README, PLAN, AGENT.md), file naming, the AGENT.md sections, the document pages, and the invented example office.
- What an office adds for itself: its own pages and the lines it changes in these; its templates; its stage and folder names; its standards for figures and reviews; its holiday calendar and the counting rules of the places it works; who may give which yes.
- Where an adviser helps: turning an office's written standards and habits into short pages that work; building its templates and example folders; testing the set on the office's own papers and fixing what fails before anyone relies on it.
