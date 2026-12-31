# Changelog

Every public release of Crissa, newest first. krew is released with the same version number; its changes are in
krew's own changelog.

**How this file is kept.** Each release adds one `## <version> (<date>)` entry at the top, written from that
release's own notes and its record test, before the release is cut: the docs check that runs with every cut
(`tests/test_public_docs_current.py`) refuses a cut whose version has no entry here. An entry says what a person
installing it will notice, in plain words, then what is known not to work; a number in it carries its date. Versions
that were built but never published are named, not described one by one.

## 2.0.2 (2026-12-31)

Build 32. This release focuses on lower wake-to-speech latency, drawn-face and memory stability, a live speech-synced Blackboard presenter, cleaner document and multi-company workspace handling, fresh local documentation indexing, and Control Panel upgrades for multi-brain management, Krew VRAM fit, and local model registry rows (including Gemma 4 26B NVFP4).

**Talk, wake latency, and drawn-face stability**

- **Sub-second bare-wake acknowledgements.** Pre-drawn stored wake acknowledgements air directly on a desk pose with an equal-chance five-phrase pool, and uncached wake acknowledgements bypass relief-valve defer holds (`HOUSE_SPEAK_STORED_WAKE_ACK`, `HOUSE_SPEAK_FAST_WAKE_ACK`, `EAR_BRIDGE_WAKE_SHORT_LINES`, shipped on).
- **Keep-warm and swap guards.** Voice keep-warm follows the active engine (`CRISSA_VOICE_WARM_FOLLOW_ACTIVE`, shipped 1), and Pocket and FlashHead units set `MemorySwapMax=0` (`CRISSA_POCKET_NO_SWAP`, `CRISSA_FLASHHEAD_NO_SWAP`, shipped 1).
- **Drawn-face ladder and relief-valve stability.** Stored lines no longer step the size ladder (`HOUSE_FLASHHEAD_STORED_NO_STEP`, shipped 1), idle resets return directly to full size (`HOUSE_FLASHHEAD_SIZE_IDLE_RESET_S`, shipped 90.0), and a quiet-card probe prevents stale chunk rates from dropping to tiles (`HOUSE_RELIEF_VALVE_QUIET_PROBE`, shipped 1).
- **Tighter spoken continuations and honest job status.** Mid-reply revisions are capped and stripped of stray formatting (`EAR_BRIDGE_REVISE_MAX_TOKENS`, `EAR_BRIDGE_REVISE_BRIEF`, shipped 180 / 1), post-display confirmations disable thinking so short confirmations are not cut mid-word (`EAR_BRIDGE_SHOWN_SHORT_NO_THINK`, shipped 1), and an unbacked claim that a refused background job started is replaced with the refusal reason (`CRISSA_JOB_START_CLAIM_CHECK`, shipped 1).

**Blackboard presenter, Reader mode, and workspaces**

- **Live speech-synced Blackboard presenter.** The Blackboard lands flush at the right screen edge with snap-to-edge placement, moves a gold presenter pointer across cards as live speech names them (`CRISSA_BLACKBOARD_FOLLOW_SPEECH`, shipped 1), supports flat-Z pointer wiggles, separated bidirectional arrow labels, persistent chalk circles with callout pills, and numbered card ref resolution.
- **Reader mode and project isolation.** `display(what="document")` fills text automatically from `path` or a recent read with automatic document titles (`CRISSA_DISPLAY_DOC_AUTOTEXT`, shipped 1), switching projects under `Projects/` isolates stale job state (`EAR_BRIDGE_JOB_DEAL_ISOLATE`, shipped 1), `list_documents` accepts relative subfolders, and multi-company workspace and medical office templates join the shipped workspace skills.

**Fresh documentation and local model READMEs**

- **No downgrade on release docs, plus model READMEs.** The knowledge lane skips release tags older than the installed version (`CRISSA_KNOWLEDGE_RELEASE_NO_DOWNGRADE`, shipped 1), indexes `README.md` from active Ops and Crew model folders in an untrusted reference tier (`CRISSA_KNOWLEDGE_MODELS`, shipped 1), auto-refreshes stale local docs (`CRISSA_KNOWLEDGE_AUTO_REFRESH`, shipped 1), and adds Control Panel Knowledge refresh actions (`CRISSA_PANEL_KNOWLEDGE_ACTIONS`, shipped 1).

**Control Panel, Krew VRAM fit, Model Registry, and Gemma 4 26B**

- **Ops/Crew controls, Krew VRAM fit, Model Registry, and Switch Editor.** Easy/Dev brain controls with model README drawer (`CRISSA_PANEL_BRAIN_FLAGS`, shipped 1), a self-contained Krew tab with a per-row VRAM fit solver and context-window shrink hints (`CRISSA_KREW_VRAM_FIT`, shipped 1), Dynamic Model Registry (`CRISSA_MODELS_REGISTRY`, shipped 1), centralized Control Panel switch editor (`CRISSA_CONFIG_PANEL`, shipped 1), and an allowlisted config proposal tool (`CRISSA_PROPOSE_CONFIG_TOOL`, shipped 1).
- **Gemma 4 26B NVFP4 and Nemotron 3.5 Lightning in brain rows.** `Gemma 4 26B (Google / NVIDIA NVFP4, Apache-2.0)` joins `Nemotron 3.5 Lightning 30B (NVIDIA, OpenMDW-1.1)` in presets, Control Panel brain rows, tested pulls, card memory, and Krew VRAM fit (`CRISSA_BRAIN_ROWS_EXTRA`, shipped 1; Muse Glimmer stays marked not offered).

**Room Vision v2 (shipped off by default)**

- **Frame bursts and permission-gated motor gimbal aim.** Short RAM ring-buffer frame bursts (`CRISSA_CAMERA_BURST`, shipped 0) and permission-gated motor gimbal aim (`CRISSA_CAMERA_GIMBAL`, shipped 0), both inert unless `CRISSA_CAMERA_TOOL=1` and paused fail-closed while documents are open in Office mode.

### Known not to work yet

- **Room Vision v2 (`CRISSA_CAMERA_BURST`, `CRISSA_CAMERA_GIMBAL`) and `CRISSA_CAMERA_TOOL` ship off by default** (`0`); turning them on requires setting their switches in `~/.crissa/tuning.local.json`.
- **Gemma 4 26B vision look calls** have not been verified end-to-end through the room-camera `look` bridge yet.
- **No separate 2.0.2 record test has been run yet.** The README carries the measurements of the 2.0.0 record test of 2026-12-24 (`cf1f5b03`). Everything 2.0.1 listed as not yet verified on a clean install still stands: treat every filled deliverable as a draft for a person to read, no real mailbox has been tried, and Render has not drawn a picture in a clean-install record test.


## 2.0.1 (2026-12-30)

Build 31. This release is about being plain with the person: who Crissa talks to, what leaves the computer, which papers a job read and which it did not, and what a brain switch will and will not do on a given computer. Where a part is built but ships in report mode, that means it writes down what it would do and changes nothing the person sees or hears until its switch is set to 1.

**People and privacy**

- **A person Crissa does not recognise.** Gets polite talk and no tools; voice and face are collected at Setup. This replaces the rule of 2.0.0 and earlier, in the entries below, that such a person got public things such as the weather and a reading. (`CRISSA_STRANGER_NO_TOOLS`, shipped 1.)
- **Four further guards around that rule ship in report mode.** Asking an unrecognised person's name, counting their refused tries across sessions and recording an incident (`CRISSA_STRANGER_ID_FLOW`); letting a file out on a computer with no camera by the login password or a voice match (`CRISSA_EXPORT_NO_CAMERA`); not counting a strike while a known face is in view (`CRISSA_STRIKE_KNOWN_FACE_HOLD`); and a ten-minute brake after a run of wrong login passwords (`CRISSA_PASSWORD_HOLD_LOCKOUT`). One refused request, then two more tries, is the rule before a try counts as an incident (`CRISSA_INCIDENT_TRIES_AFTER_DECLINE`, shipped 2).
- **Two libraries no longer report their use.** Releases before 2.0.1 let two code libraries inside Crissa's programs report usage to their makers by themselves: onnxruntime to Microsoft at each start of a program, and mediapipe (the face finder) to Google now and then. From 2.0.1 Crissa switches both off: it tells onnxruntime not to report, in every program it starts, and it changes the reporting address in the installed mediapipe file to one that goes nowhere, checking this at every start (a build it does not know is not started). The third-party notices say so. A person who wants the reporting back can set `CRISSA_LIBRARY_TELEMETRY` to 1 (shipped 0), and the kit puts the original file back at the next start.

**The brain card, and what a switch can do**

- **The Control Panel's brain card follows what is stored for each brain.** It shows, per brain, the stored start and stop commands, which brain a boot starts and what a press of Switch would run. A press that cannot be carried out is refused in plain words and changes nothing. A tile for each stored brain shows that brain's live log; in Office with a document open it shows the shape of the lines, not their words. (`CRISSA_PANEL_BRAIN_LOG_TILE`, shipped 1.) The check that tests a new brain now asks its side questions the way the bridge asks them (`CRISSA_BRAIN_TEST_AS_BRIDGE`, shipped 1), which cured a false failure seen on one brain.
- **What is true on a fresh install.** Crissa's installer does not store start and stop commands for any brain, and the switch road ships in report mode (`CRISSA_BRAIN_SWAP_ROAD`). So on a fresh install the Switch key acts on nothing: it refuses with words and the brain keeps serving. Switching is for a computer where a person has stored a start and a stop command for each brain (`docs/INSTALL.md` says how). With the road on, a switch that fails puts the old brain back and says so.
- **What was tried.** On the maker's test computer, Qwen4 and Nemotron 3.5 Lightning were switched to and back through the kit's own road, several times, including one press of the card's own key by the owner; one failed check on 2026-12-27 put the old brain back by itself. That is the whole of what has been tried.
- **Brains in the kit's lists.** Qwen4 is the default. **Nemotron 3.5 Lightning 30B (NVIDIA). Licence OpenMDW 1.1 (its text is in the notices). Switched to and back on the maker's test computer, 2026-12-27.** It is listed on the card only when `CRISSA_BRAIN_ROWS_EXTRA` is set to 1 (shipped 0). That one switch also lists Muse Glimmer 1.5 (Meta), which has never been switched to through the card, whose thinking cannot be turned off and which comes under Meta's usage policy; it is not offered. **Inkling-2-Mini (Thinking Machines)** is tested alongside Qwen4 (measured 6/6 talk and 8/8 documents on 2026-12-29); its repository states Apache-2.0 and links to Thinking Machines' Model Acceptable Use Policy, so its pull row requires the licence tick (`use_restriction: true`). Qwen 3.8 27B and Inkling have a row but no stored commands here, so a press is refused; with commands stored the switch's own speed rule (the new brain must reach half the old one's speed) would probably put either back.
- **Dual (two brains at once) is not part of this release.**

**Render**

- **The Render page says what it can do.** A face chip that tells the truth about the drawn face, a true "From:" line, offline mode stops an engine pull, the runner's refusals in plain words, and the Keep key's hover names its folder. One offline switch now covers the Render pulls too.
- **Render draws with the brain off the card, or on another computer.** The brain takes the graphics card it finds free at its start, so nothing fits beside it. A key, "Rest the face and the brain for this draw", is built to stop both for one draw and start them again; it ships off (`CRISSA_RENDER_REST_FOR_DRAW`, shipped 0). Picture engines are pulled only by a key press and only with the network on.

**Documents**

- **Open-loop document jobs and independent check.** A document-filling job now runs as one working session of the brain with the papers, the template's labels, local tools (read-only spreadsheet SQL, the calculator, picture inspection) and editable plain-words skill pages (`CRISSA_JOB_OPEN_LOOP`, shipped 1; set to 0 for the earlier job road). The output is written as a DRAFT and checked by an independent blind second pass, comparison, and a third pass for rows that differ; nothing the brain writes is run as code.
- **Workspace pages and Work-on-screen.** Editable workspace skill pages (`workspace`, `agent-notes`, `finance-workspace`, `legal-workspace`), per-project `AGENT.md` notes, relative project paths, and an example office scaffold ship enabled (`CRISSA_WORKSPACE_PAGES`, shipped 1; set to 0 to turn off). Work-on-screen displays live job steps including `Pace: Live` and strips raw template placeholder braces.
- **A matter with a later paper.** When a later document, such as an amendment, replaces a clause of an earlier one, the fill and the review are now shown which text is in force: the later clause is put ahead of the earlier one, a quotation from it is accepted, and the fix lines name it. The brain is asked once per job whether each later clause is a term the parties set or only a paper reporting what the earlier document says, so a reminder letter or an estoppel certificate is not treated like the amendment. Where no later paper ties to a clause, nothing changes. (`CRISSA_FILL_IN_FORCE_SHOWN`, `CRISSA_FILL_LATER_EFFECT`, both shipped 1.) A talk turn's job facts mark a replaced clause the same way (`CRISSA_TALK_FACTS_IN_FORCE`, report).
- **Papers that were not read are said.** A fill or review job records each paper it left unread, with a one-word reason (a limit, unreadable, a kind no reader takes); the filled draft carries a footnote naming them, the done line says how many, and the review will not stamp the draft CHECKED while any is recorded. (`CRISSA_FILL_NOT_READ_SAID`, shipped 1.) A scanned page that holds no text is counted as not read. Reading every paper of a large folder, each with its own share of the facts, is built and ships on (`CRISSA_READ_EVERY_PAPER`, shipped 1); with it set to 0 a job reads at most eight papers.
- **Open projects.** Every file of an open project can be listed with one line of what it is (report mode, `CRISSA_PROJECT_FOLDER_FACTS`); a tool call that arrives cut short is never run and the brain is told so (`CRISSA_CUT_TOOL_CALL_NOT_RUN`, shipped 1); the work page draws one table for each sheet of a workbook it read.
- **The screen and the notes tell the truth.** A note Crissa's own program wrote is never read as the person's words, and a web page whose only text is its title is not shown as a document. (`CRISSA_DISPLAY_TRUTH`, shipped plain.)
- **More checks on the finished file, mostly in report mode.** The check that a row marked Not stated is proved by a search of the papers, a rule for sums across rent periods, a rule against a clause called missing that the papers state, the reader's reply kept as a record (its shape only; its text only if the person chooses), and plainer fix lines. Each of these ships off or in report mode, so on a fresh install they write down what they would do and do not change a file.
- **Talk and screen.** A short listening film is now warmed when the player starts, so the opening line is less likely to fall back to tiles (`CRISSA_LISTEN_WARM_AT_START`, shipped 1); a late answer from the player is no longer taken for no drawn head, and the player keeps a short record of the drawn head's state (report). Three further features ship on: the avatar's heads-down working pose now follows the same shared tool, job and thinking signals as the Wall globe (`HOUSE_POSE_FOLLOWS_GLOBE`, shipped 1; needs `HOUSE_TOOL_WORK_DOWN=1`); sentence yield swallows the next sentence before it starts when another voice is heard on the microphone and resumes once the speaker finishes (`EAR_BRIDGE_SENTENCE_YIELD`, shipped 1); and after a session ends, each line from the recognised person gets one short local ask of the brain (1.5 s limit) to judge whether it is meant for Crissa (`EAR_BRIDGE_AFTER_END_BRAIN`, shipped 1; busy, down or slow falls back to the word rule).
- **Room camera `look` tool.** A local-only `look` tool reads one fresh still frame in memory from the existing camera grabber for live turns of the identified person when the serving brain is local on this computer, paused while documents are open in Office mode (`CRISSA_CAMERA_TOOL`, shipped 0, off by default as safest; the Qwen4 vision architecture entry ships in 2.0.1 so turning it on works cleanly on Qwen4).

### Known not to work yet

- **A file marked CHECKED can still hold a wrong figure or a wrong call.** CHECKED means each figure was traced to a paper or a sum and the checklist was complete; it does not mean the figure is right. In rehearsals of invented deals the filled sheets and issue lists were sometimes wrong while marked CHECKED: a figure taken from a note cell in place of the cell it belongs to, a figure placed against the wrong row, and a clause called met when a dated sum showed otherwise. Several checks that would catch these are built and ship in report mode only. Treat every deliverable as a draft for a person to read.
- **In rehearsals on an invented set of papers, run on the default brain at earlier build values, not every check passed cleanly.** The finance underwriting sheet came out clean in live rehearsals after the open-loop and talk-fix updates (2026-12-29); a folder of many papers lost papers before `CRISSA_READ_EVERY_PAPER` was switched on (now shipped 1); an issue list can still need a lawyer's review; spoken answers can still be longer than desired.
- **Nemotron 3.5 Lightning is less reliable than Qwen4 for document work so far.** On one rehearsal sheet it filled several figures wrongly and the sheet was still marked CHECKED, and its answers to a helper's read can be cut short without a warning. The document rehearsals were run on Qwen4.
- **Asked how the jobs stand, Crissa can name an older finished job instead of the one that is running.** On the earlier job road the cure is built and ships in report mode (`CRISSA_JOB_STATUS_RUNNING`). On open-loop lists (`CRISSA_JOB_OPEN_LOOP`, shipped 1), status lines read the open-loop check's own record.
- **The guards of the people-and-privacy group have not been seen working by the person.** The unrecognised-person name flow, the camera-less export, the strike hold and the password brake ship in report mode and have not been tried live; the brake has not been tried with real wrong passwords. Whether an owner's own voice on a computer with no camera is always recognised, so that the no-tools rule never meets the owner, has not been shown with a real voice on a clean install.
- **The brain card has been tried on one computer.** A switch to Muse Glimmer, Qwen 3.8 27B or Inkling through the card has never passed (Inkling-2-Mini has been tested as a brain alongside Qwen4, not switched through stored card commands). Two brains at once has not been measured beside the drawn head.
- **Render has never drawn a picture through this release's code.** A press on the Render page of an installed kit has not drawn a picture in any record test. A pull of a picture engine takes the newest runner by default, which has not been tried with this release; a fall back to the tested runner has not been watched. The rest key has never run on a real card.
- **No separate 2.0.1 record test has been run yet.** The README carries the measurements of the 2.0.0 record test of 2026-12-24 (`cf1f5b03`). The drawn head's quick-wake fault, the cure for a cold listening film, and Setup on a clean install have not been re-measured on 2.0.1.
- **Everything 2.0.0 listed as not yet seen on a real screen** still stands: no real mailbox has been tried, Office has not been tried live end to end, a spoken what-if is not traced by the check that clears a file, and the dark features (the share watcher, the knees loops, the timed Secure hold) are off.


## 2.0.0 (2026-12-24)

- **Document jobs from start to finish.** Crissa works a deal's folder: opens a project, lists and reads the documents (Word clause numbers, headers and footers, scanned pages by a local reader), fills a template from them as a background job with its real steps on the work page, and says when it is done. Every worked-out figure comes from the calculator, which refuses an input that is in no document and no earlier sum, reads "1,234" as a thousand and "1,5" as not understood, and writes percentages the way the cell shows them. Typed numbers go into spreadsheet cells as numbers, and a spreadsheet with stale totals is recalculated first. A practice deal (an invented package) can be made to try it on. (`CRISSA_LOCAL_DOCS`, `CRISSA_CALCULATE_TOOL`, `CRISSA_TEMPLATE_TOOL`.)
- **A check on every deliverable.** A finished file is marked DRAFT in bold red until a separate check has traced its figures. A figure that is worked out, or has no document behind it, carries a star and a footnote that names the calculation and the places it came from, and a line says in words what was checked and what was not. An issue list whose findings only repeat the checklist's own text stays a DRAFT. (`CRISSA_DRAFT_MARKS`, `CRISSA_REVIEW_COPIED`.)
- **Helpers, and a job that outlives a turn.** Up to three helpers can each read one document side by side (the number is a setting), a job is kept when the person keeps talking, and the done line says whether the whole job finished. A hold stops Crissa's voice, not the work. (`CRISSA_HELPERS`.)
- **A library, an Intake folder and Projects.** Plain folders that Crissa and the person share, with bookmarks, a desktop link and a PLAN file per project. A file that reaches outside is read first and the person is told. (`CRISSA_LIBRARY`, `CRISSA_FILE_SKILL`.)
- **Reading aloud.** A reading starts where the person asks (a chapter, a book, the beginning, "from here"), the shown page follows the voice, and a sound-it-out table covers numerals, contents lists, "read" and "live" and business acronyms said by their letters. A file name is said by its words and kind; a source is named by its publication only.
- **Talking over Crissa.** Words said over a reading are heard and judged; listener words ("I see") do not stop a reading; a stop or the name Crissa settles a held microphone at once; a turn that goes another way loses no words. The ear keeps the evidence of each utterance (how much was voiced, how loud). Three steps ship switched on after a trial at the microphone: the ear's own verdict on words over Crissa's voice (`EAR_OWN_VERDICT`: the played voice coming back is not answered), the facts of a pickup told to the judge (`EAR_BRIDGE_OVER_LINE_FACTS`), and the brain's judgement in place of a fixed word list (`EAR_BRIDGE_OVER_LINE_ASK_WORDS` at 0). Two newer steps ship report-first, which means they write down what they would do and change nothing until their switch is set to 1: giving way at a sentence's end ("Got it. I was going to say…", `EAR_BRIDGE_SENTENCE_YIELD`) and treating a voice match as a fact for the judge and never as a gate (`EAR_BRIDGE_OWN_TO_JUDGE`).
- **A drawn head that keeps in step.** The full decoder is tried first at the person's chosen size and stays, with a faster path through it. A piece that is late gets one more silent clip before tiles, and no frozen or pasted mouth shows while Crissa speaks. The menu's size row tints when the drawn size is below the pick. The ladder follows the person's menu and no tuning value overrides it.
- **A globe.** The working dot is a globe with three states: gold while a tool works, mint while a turn waits or is on air, dim at rest.
- **Outside reads only by a stored permission.** Weather, release news and a news headline are read only behind their own keys in the Control Panel. A key's hover shows the address it reads and says it keeps running until switched off; all three are off on a fresh install. After Setup, a start that finds a part missing asks before it downloads, and every key that offers a download shows its address. (`CRISSA_OUTSIDE_READS`, `CRISSA_START_ASKS_FIRST`, `CRISSA_PULL_SOURCE_LINE`.)
- **Priority.** Under Tasks the work in hand comes first; under Speech the person's words come first. Two additions are built and ship report-first (they write down what they would do and change nothing until switched on): under Tasks a short line when spoken to during work ("Still on this. Need me right now?", `EAR_BRIDGE_PRIORITY_LINE`), and under Speech moving the cut work to the to-do (`EAR_BRIDGE_CUT_WORK_TODO`).
- **A day-end and a greeting.** "Out for the day" is ended by the wake word or a typed turn only; a short greeting follows an entry.
- **Setup and first run.** Setup's start-at-login box starts ticked; the brain starts after the drawn head is ready; a card-fan step is offered as one step the person says yes to; one door joins the core to krew.
- **A cooler processor, now on by default.** The drawn head's service keeps its work on the cooler half of the chip and waits on the graphics card instead of spinning, and the glass splits its picture work onto a sibling core. On the one computer measured, the processor's peak during a long reading fell from 85.6 C to 81.9 C (2026-12-16). On a chip with one core group nothing is pinned. Each can be turned off with `=0` (`HOUSE_FLASHHEAD_COOL_HALF`, `HOUSE_FLASHHEAD_BLOCKING_SYNC`, `HOUSE_WALL_QT_SPLIT_FRAMES`).
- **One settings file.** The switches that had run only as override files on the reference machine are now the shipped defaults (`config/crissa-wall-defaults.json`), and a machine's own values live in one file (`~/.crissa/tuning.local.json`).
- **Control Panel.** Plain names on the first screen, a grey lamp for a lane held in standby, a quieter poll, and a model row for krew.
- **Rich pages and a blackboard.** The display can show a page Crissa builds, and a blackboard the person and Crissa both write on; scripts in such a page stay stripped. (`CRISSA_HTML_ARTIFACT`, `CRISSA_BLACKBOARD`.)
- **Safer stops.** Every place that stops a group of programs goes through one helper, and a test refuses a raw group kill.
- **New, off until switched on. Mail.** The Control Panel's Tools row has mailbox fields. Crissa drafts; a draft is sent only after the person presses Send for that one draft (face-checked, good for ten minutes, one send), and every sent mail carries a hidden copy to the owner. A watch that counts new mail (it reads no sender and no subject) and a mail round with the owner each wait for their own key. The kill switch and the Office lock stop all mail. (`CRISSA_MAIL_TOOL`.)
- **New, off by default.** A watcher that offers a file when it lands in the documents folder (`CRISSA_SHARE_WATCH`); the hug-knees pose's loops (`CRISSA_CASUAL_KNEES_LOOPS`); a timed Secure hold for test days (`CRISSA_SECURE_TEST_HOLD`).

### Known not to work yet

- **The contract-review issue list is not reliable yet.** In rehearsals of an invented law-office matter the filled issue list was sometimes wrong while reading well: findings copied from the firm's own checklist (now held as a DRAFT), the firm's own insurance cover set down as a requirement on the other side, and once a clause called missing that the draft states. The main cause was found and corrected late in this build (the fill had been shown each row's label without the cells already printed beside it); four rehearsals after the correction came out right, which is too few to call it reliable. Treat an issue list as a first pass to be read by a lawyer. The finance sheet (an invented apartment deal) came out right in every rehearsal of this build: 24 fields filled, none wrong (2026-12-23).
- **A spoken what-if is not checked.** A figure Crissa works out aloud in conversation ("if that unit leases…") comes from the calculator but is not traced by the check that clears a file.
- **No real mailbox has been tried.** Mail is proved with stand-ins.
- **Not yet seen working on a real screen by the person:** the Control Panel's mail keys, the newest document checks, the report-first ear steps, the full-decoder-first ladder under load, and a first Setup on a clean install.
- **Office has not been tried live end to end** (see 1.0.29); a turn already running at a close is not covered.
- **The drawn head's quick-wake fault** has not been re-measured on the record test.
- **Dark features** (the share watcher, the knees loops, the timed Secure hold) have not been seen working by the person; they are off.
- **The record test of 2.0.0 is a fail with named rows, as 1.0.28's and 1.0.29's were.** All eight drawn-head cases ran. The README in the repository shows this test's measurements; the README inside the download shows those of 1.0.26.
- **Its red rows.** In the ten-minute reading, one tool turn after the lead-in was counted without the heads-down move. In the web-search case Crissa did not search: the reply repeated the request and asked the person to look at the camera, on an install that has no camera; the same request a minute earlier had searched. In the story case the slowest drawn piece took 1.20 s for 1.12 s of picture (1.0.29: 2.20 s). The talk-over matrix has 14 red cells of 570, 13 of them one side-talk phrase ("Did you feed the cat?") taken as a request (1.0.29: 26 red cells). A wake with the request in the same breath took 3.41 s at the median against a 3.0 s line, as in 1.0.29. The start pictures hold two more files (the knees pose) than the older list the checker compares.
- **The test machine's heat.** Two tries of this record test stopped at the default processor limit (85 C). The third ran with the stop raised to 93 C; it read 82.9 C at most in the ten-minute reading (1.0.29: 85.2 C) and 88.8 C once, when the kit restarted right after that reading.
- **The new Priority line under Tasks ships log-only.** It writes down what it would say and says nothing; it is planned to be switched on in 2.0.1.


## 1.0.29 (2026-12-16)

- **Document work.** Crissa can list the documents in a folder, read them, and fill a template from them (a Word or spreadsheet file). A calculator tool does sums and finance maths without guessing: the answer comes from the calculator, not from the model. A job that runs several tools is now held while it works, so more talking does not throw it away, and the done line says whether the whole job finished. A spreadsheet whose totals were not recalculated after it was last changed is recalculated on a copy first, and the answer says so; a spreadsheet that reaches outside the computer (links, connections, macros) is never handed to the office program (`CRISSA_DOC_FRESH_TOTALS`, `CRISSA_DOC_RECALC_LIBREOFFICE`; plain formulas are recalculated by the kit itself and LibreOffice Calc is used for the rest; without LibreOffice the answer names the cells whose saved values may be out of date). Opening a filled Word file needs an office program with a word processor, such as LibreOffice Writer. All of it runs on this computer; a document is never sent anywhere by these tools. These tools are on in a fresh install; each has a switch to turn it off (`CRISSA_LOCAL_DOCS`, `CRISSA_TEMPLATE_TOOL`, `CRISSA_CALCULATE_TOOL`, `EAR_BRIDGE_JOB_HOLD`). The crissa-tools pack carries the matching tool descriptions and a skill for turning documents into a finished deliverable.
- **Show your work.** A page on the display shows the steps of a job as they happen, with partner view and narration off to begin with (`CRISSA_WORK_ON_SCREEN`).
- **A Privacy row.** The Control Panel has a Home / Office choice. In Office, while a local document is open, outside tools are paused, nothing is sent without a yes from the person, the logs keep the shape of what happened and not the text of the document, and closing the documents clears what Crissa holds. Closing takes the identified person's words or the panel with a face check. Office needs the brain on this computer. A third choice, Custom, is greyed and says to ask by email. The row's two values read out what the mode sets. (`CRISSA_PRIVACY_MODE`; Home changes nothing.)
- **A Look up row, Smooth or Fast.** In Smooth the picture rises to look up by a short film when Crissa is called, and the first word waits for it; in Fast the voice starts at once. Smooth is the default. The menu row is named Look up.
- **The drawn mouth stays off a bowed head.** A guard keeps the drawn mouth from being painted while the head is bowed over work, which was a known fault of 1.0.26, 1.0.27 and 1.0.28. `HOUSE_FLASHHEAD_BOW_GUARD=0` turns it off.
- **Casual clips can be switched.** The Security section has a Casual clips On / Off row. A fresh install has it Off. (`CRISSA_CASUAL_SWITCH`.)
- **The Control Panel's gear opens on its Settings** in the two-column look on the first screen (`CRISSA_PANEL_SETTINGS_ON_TOP`).
- **The Render page looks for new versions only when you press.** A page view never looks; offline mode and the kill switch refuse the look. (`CRISSA_RENDER_UPDATES_ON_PRESS`.)
- **What this card can run.** One table, "what this card can run", is written into the README from a data file; rows nobody has measured say so.
- **Crissa can name the model behind the brain.** The prompt passes the brain's own model type, read from the engine, so a brain served under another label is described plainly. (`EAR_BRIDGE_SERVING_CLARITY`.)
- **Crissa's own answers come first in the look-up** when a pack brings a large reference library (`CRISSA_KNOWLEDGE_REFERENCE_TIER`).
- **A smoother glass.** The glass rests after 300 s into a spoken session, Crissa's short memory of recent exchanges lasts two hours or eight exchanges, the tile pre-bake no longer re-walks clips it already finished (`HOUSE_MOUTH_PREBAKE_PROBE`), and the glass builds the pictures of the library it wears while idle, so a new clip's first plays are not drawn fresh (`HOUSE_WALL_ASCII_PREFILL_WORN_LIBRARY`).
- **Two random test failures are fixed.** A rounding race in the face-first signal and a reaper race in the team tool were fixed, and their tests now ship.
- **The hug-knees casual pose.** Way up, a listening, reading or multitasking loop, way down, and a drawn head that speaks from the pose (`CRISSA_CASUAL_KNEES_LOOPS`, `CRISSA_FLASHHEAD_POSE_SET`). The films ship in the default skin. The pose is a casual clip, so it plays only with Casual clips On (a fresh install has it Off). Its way up, loops and way down are joined so the drawn face stays on through each join (`CRISSA_FLASHHEAD_POSE_SEAM`).
- **A draft stamp and a check before work is called done.** A deliverable Crissa fills is saved marked DRAFT. A separate check reads its figures back against the sources and clears it to CHECKED only when every figure traces. One untraced figure keeps it a draft. (`CRISSA_REVIEW_LOOP`.)
- **A working board.** A list Crissa keeps for a job is shown on the sheet and carried into each turn until it is cleared (`CRISSA_BOARD`).
- **Words said over Crissa are logged.** What a person says while Crissa is speaking now appears in the on-screen log, marked as heard over Crissa's voice, and is given to Crissa's next reply as context. It never becomes a turn of its own and never interrupts. Crissa's own echo is dropped.
- **Look-alike words read right.** Rules now settle words spelled alike but said differently (read / read, live / live, lead / lead) by the words around them before the voice speaks.
- **The log can be held and dragged.** A press-and-drag holds the on-screen log; it glides back to live 5 s after it is let go, and a double-click returns at once (`HOUSE_WALL_QT_LOG_RETURN_S`). The log scrolls smoothly (`HOUSE_WALL_QT_LOG_SMOOTH`).
- **Showing something no longer takes the pointer.** A page Crissa shows or brings to the front leaves the keyboard and mouse where the person had them.
- **The drawn head's four guards are on by default** (`HOUSE_FLASHHEAD_AHEAD_GUARD`, `HOUSE_FLASHHEAD_REPLY_LIGHT`, `HOUSE_FLASHHEAD_LIGHT_LOSING`, `HOUSE_FLASHHEAD_DECODER_SYNC`), as they ran on the reference machine.
- **A long reading keeps its pieces.** A piece made ready while the one before plays is spoken as made, instead of being cut again under load and thrown away (`EAR_BRIDGE_READ_ARMED_EXACT`).
- **A reply's first piece gets a pause clip before tiles** on a loaded card (`HOUSE_RELIEF_VALVE_FIRST_PIECE`).
- **The done line comes after a whole sentence.** Crissa's own words end at a sentence before a job's done line (`EAR_BRIDGE_DONE_LINE_LAST`).

### In this release, new and off by default

These are built, tested with stand-ins, and switched off. Nothing here is claimed to work on a real computer yet.

- **New, off by default. A cooler processor.** The drawn head's service can keep its work on the cooler half of the chip (`HOUSE_FLASHHEAD_COOL_HALF`), and the glass can split its picture work across sibling cores (`HOUSE_WALL_QT_SPLIT_FRAMES`). Measured on one computer only.
- **New, off by default. The ready window.** An alert sequence of the head-up work films while Crissa waits for the next word (`HOUSE_ALERT_WINDOW`).
- **New, off by default. Enquiry drafts.** Crissa drafts a reply to an enquiry that arrives by email, with a requirements template; drafts only, nothing is sent (`CRISSA_ENQUIRY_DRAFTS`).
- **New, off by default. A phone hand-off that counts.** A claimed QR hand-off counts as one use of the phone (`CRISSA_PHONE_HANDOFF_USE`).
- **New, off by default. The file skill.** Crissa can make a folder and write new files only, in places the person names; secrets are never read; nothing is ever overwritten (`CRISSA_FILE_SKILL`). Built and tested with stand-ins; off.

### Known not to work yet

- **The record test of 1.0.29 is a fail with named rows, as 1.0.28's was.** None of the rows comes from a change made in 1.0.29 (read from the saved logs).
  - A ten-minute reading went quiet for 13.5 s. The brain thought for 18 s beside the drawn head, then returned an empty reply, and Crissa's short fallback line followed.
  - The slowest drawn chunk was 2.20 s in one reply, once. The cause is not proven; the card had less free room than in 1.0.28's test.
  - The words-over-Crissa table had 26 cells judged wrongly (1.0.28: 18). This is the brain's variation: the code is unchanged.
  - A slow outside search left a 28 s silence, as in 1.0.26 to 1.0.28.
  - The bowed-head start was not exercised by this test.
- **The test machine's heat.** The record test ran with the processor stop raised to 93 C. Under the defaults (85 C) it stops in the ten-minute reading on the reference machine. The cooler-processor switches are off by default.
- **Office has not been tried live end to end.** The Privacy row's Office mode, its close and the clearing of what Crissa holds are proved with stand-in tests and on a copy, not on a person's real turn. A turn already running at the moment of a close, and an agent gateway that keeps its own conversation, are not covered.
- **Fresh totals have limits.** The recalculation is proved on plain formulas; shared and array formulas are not proved, and the no-network wrapper around the office program has been run on one computer only. A filled Word file has been opened in LibreOffice Writer on one computer.
- **The wake and bowed-wake cases pass; a line that starts on a bowed head was not exercised** by the record test.
- **Dark features** (the ready window, enquiry drafts, the phone hand-off, the file skill) have not been seen working by the person; they are off. The hug-knees pose has been seen once on one computer and is not yet judged right.
- **A first-sentence flash** some people see after Crissa's first sentence is not explained; which of two faults it is has not been settled.


## 1.0.28 (2026-12-11)

- **Safe updates.** The Render page's Update builds the new version beside the old one, smoke-tests it, then switches. The new version is on trial: it counts as working after its first finished job, and goes back by itself if it does not come up or its first job fails. A Go back key stays.
- **Clean House.** A Control Panel card lists older versions, unfinished downloads, older update files, old logs and models with their sizes, and removes only what the person ticks and confirms.
- **A brain card with a Pull key.** The kit has its own brain picker, and a brain row on the brain card can have a Pull key.
- **Plug-ins are found.** Every installed plug-in is listed on the Kit tab, and the desktop icon starts the installed Krew pack's board.
- **A chooser for plug-in boards.** With more than one plug-in board installed, the Krew key in the Wall's menu (the desktop glass and the browser page) shows a list with each plug-in's own title and opens the one you pick. With one board it opens at once, as before.
- **Four small faults on the Wall menus.** On the browser Wall, Remove a person asks for the login password the player asks for, and the phone key opens the QR card. A menu link that names an updates or skin section of the Control Panel opens its Settings tab, not the first tab. The desktop glass's Version row opens the Control Panel's updates section instead of saying it is not on the menu.
- **A Krew pack that installs cleanly.** The panel finds the published Krew pack, its model box writes the pack's own settings file and starts nothing, and its model pull checks the disk first and names the licence.
- **Downloads are pinned.** A pack Download is pinned by tag and sha256, the tools pack lands as data, and nothing downloaded is ever run.
- **The tool loader is on.** Each tool states what it needs in a manifest, and a tool this computer cannot run is not offered.
- **Crew first, Ops behind it.** The Krew pack's install writes a fallback chain into every profile that does work (Ops through the small hop, then Ops direct), and its front-door profile uses Ops. The pack's tab says which brain answers now: "Primary Crew, backup Ops.", "Using Ops. Crew is not loaded.", or a plain line to run the install again. Crew has no default model: its start asks for one on the Control Panel's Core tab, and the Krew model box offers the kit's own presets, the 27B dense one first.
- **A pack with its own brain, decided on the card.** The Control Panel's button for the Krew pack starts Crew when there is room for a second brain beside what is loaded, else the pack uses the brain already running (Ops). Its tab shows which, with a Check again key. A pack that is not installed, or needs a graphics card this computer lacks, has no tile or tab at all.
- **The type bar** is empty after Enter, and a line that was not taken returns by the Up arrow.
- **Setup's room clock** keeps a tap made the moment it opens. A newly opened section of Setup now jumps into view instead of sliding there; while it slid, a quick first tap could be lost (in 1.0.27 too).
- **An update on open.** The kit can install a newer release when it is opened; `CRISSA_UPDATE_ON_OPEN` switches it off.
- **install.sh says** when the system library the Qt Wall needs (`libxcb-cursor.so.0`) is missing, and gives the one command to add it. It installs nothing itself.
- **A faster start for the drawn head.** The kit keeps the encoded start pictures and the compiled code between starts, so a restart takes about a minute instead of about three. The kept pictures give the same result as a fresh start; the kept compile gives pictures that differ very slightly (measured, not yet judged by eye). `HOUSE_FLASHHEAD_COLD_CACHE_LATENTS=0` and `HOUSE_FLASHHEAD_COLD_CACHE_COMPILE=0` turn each half off; `HOUSE_FLASHHEAD_COLD_CACHE=0` turns both off.
- **A new ear.** Speech recognition is now Cohere Transcribe 2.0 nano (Apache-2.0) on the CPU, with no card memory. A fresh install pulls it (about 284 MB, every file checked by size and sha256) instead of the older ear. An install made before keeps hearing with the older ear until you press Pull on the Control Panel's "A faster ear is available (284 MB)" line; nothing is downloaded without that press. `CRISSA_ASR_ENGINE` is `auto` (default), `cohere` or `ark`. The new ear writes her name as Chrissa, Krissa or Krista, writes digits ("Genesis 1"), and drops a leading "Okay"; the wake rules and the reading parser were taught to cope.
- **The agent's update tool** (`update_item`: status, update, go back) is built and ships switched off (`CRISSA_AGENT_UPDATES`).
- **The newest ComfyUI, by default.** The Render page has a choice, "Use the newest ComfyUI (not tested by the kit)", ticked unless you untick it. With it on, the Pull key builds the newest ComfyUI release first and uses it only if it passes the kit's checks on your computer; if it does not, the version the kit tested is installed instead, and one plain sentence says so. The Update key takes the newest release the same careful way: it is built beside the working one, the working one is never touched before the new one has passed its checks, and the new one goes back by itself if its first picture fails. It happens only when you press, never by itself and never in a kit update. The kit has not tested that version and says so wherever it is named. Untick the choice to stay on the tested version.
- **A newest ComfyUI that does not draw.** If the first Pull took the newest release and its first picture fails, there is nothing to go back to. The page says that release did not draw on this computer and that the Pull key now installs the tested version; the release is never taken again by itself, Clean House lists its folder as removable, and nothing is downloaded until you press. Offline mode stops that Pull as it stops every other.
- **One tested set.** The Render runner, its workflow files and the model files of the engines you have installed are tested together, and the Update key brings everything in line in one step: it builds and tests it all beside what is in use, switches it all together, and puts all of it back if the first job fails. Only what differs is fetched, and an engine you never installed is never added. The kit's own update only asks; it never does this by itself. The kit's tested ComfyUI is now 0.48.1: a first Pull fetches it, and the Update key brings an earlier tested version up to it. Its Qwen-Image, SDXL and Wan 2.2 workflows were each drawn on a card by the Render page's own draw call and the pictures were checked by eye; the earlier tested version, 0.46.2, was drawn with the Qwen-Image workflow only. After an update from 0.46.2, Go back returns to it.

### Known not to work yet

- Inkling has no tested download yet, so its Pull key is grey. Qwen4 and Qwen3.8 27B are listed, but a whole pull through the key has not been run end to end.
- The newest-ComfyUI choice is proved with stand-in programs only. It has not been run against the real release list or a real card.
- SDXL and Wan 2.2 can be pulled and each drew a picture on a card, on ComfyUI 0.48.1 only and on one computer. Wan 2.2 makes one still picture, not a film.
- The pack's brain start is proved with stand-in servers and a stand-in card; it has not been pressed on a real card.
- "Primary Crew, backup Ops" is routed by settings and proved with stand-in servers; it has not been run with two real brains on one card. A Crew that is not loaded steps down to Ops at once; nothing here loads or starts Crew.
- Priority (Speech | Tasks) holds only an add-on pack's work that lands on Ops, through a small hop the Wall starts while such a pack is installed. Work on Crew's own brain is not held.
- The agent's update tool ships switched off.
- The new ear was measured on recorded clips and on synthetic voices only. A bare "Stop!" in a synthetic voice is heard less reliably than before; it has not been tried with a real voice on a real install, and her name's spellings have not been re-measured across the voices. Audio is cut at 30 seconds. It has not been run on macOS or on an Arm computer.

## 1.0.27 (2026-12-09)

- **Desktop Qt glass and browser Wall match by default.** The pinned Qt glass, the new Wall menu, and the browser Wall's
  matching menu and states are now on by default (`0` switches any piece back off). When PySide6 or `libxcb-cursor0` is
  missing on Linux, the glass falls back cleanly to the Tk glass. **Priority (Speech | Tasks)** now sits directly under
  **Face (Tiles | Low | Med | High)** in both menus, and the type bar matches the open camera shot on both the Qt glass
  and the browser Wall.
- **Control Panel tabs, Qwen 4 default Ops preset, and pack downloads.** Ops and Crew stay on the Core tab with Qwen 4
  as the default Ops preset when running solo. **Render** has its own Control Panel tab that opens the Render page, and
  the **Krew** tab shows which brain connection it uses. Download buttons keep their busy state across refreshes and
  display clear error reasons when refused.
- **Render checks local ComfyUI and release tags.** Render names a ComfyUI installation already on this computer and
  shows when it is behind the latest release tag without downloading on its own.
- **Smooth quiet readings and reliability fixes.** Paragraph cuts now run only as a catch-up fallback under load, never
  during quiet readings. Rapid taps on the room clock are queued instead of dropped, standalone `face_first_gate` callers
  read the player state URL cleanly, and the desktop screen-lock probe (`CRISSA_HOST_UNLOCK_PROBE=1`) drops User auth on
  lock when `loginctl` is available (failing open safely elsewhere).
- **Agent-neutral interface wording.** Swept interface text across the Qt glass, menus, Wall, Setup, Control Panel,
  phone app, and tools README so custom personas and avatars read cleanly, guarded by an automated test.
- **Three-repo release stack (`crissa`, `crissa-tools`, `krew`).** Standalone `crissa-tools` 1.0.27 carries the 23 tool
  manifests and memory index schema. **Krew 1.0.27** fixes `krew init` on a fresh config so plugins stay under the
  single top-level `plugins:` key instead of writing a duplicate section.
- **Present, off by default:** seam wait when leaving Render (`HOUSE_TOOL_WORK_DOWN_SEAM`); heads-down voice-over
  reading (`EAR_BRIDGE_READ_VOICE_OVER`, `EAR_BRIDGE_READ_GLANCE_S`); hardened door request/reply framing (`CRISSA_DOOR`);
  slim Qt tile cache (`HOUSE_WALL_QT_TILE_SLIM`); tiles ghost cache (`HOUSE_FLASHHEAD_TILES_GHOST`).

## 1.0.26 (2026-12-07)

- **A pause instead of a stutter when the drawing falls behind.** When other work on the same graphics card slows the
  drawn face, Crissa takes one short silent pause at the end of a sentence (a sip of water, a swallow, a hair tuck, a
  small cough into the hand, or a still hold) while the drawing catches up, then goes on at the start of the next sentence.
  Under such load a long reply is spoken in sentence-sized pieces. If the pauses would take more than a set share of
  the speech (40 % unless you change it), that whole sentence is shown with the painted mouth instead, and the drawn
  face returns after it. Six short films ship in the default library for this. A wait inside a reply is covered by a
  silent clip, never by a spoken "hang on".
- **Priority: Speech or Tasks, in the menu.** Tasks: other work never waits for Crissa, and one slider, "Pause up to"
  (30 to 100 %), sets how much of the speech may be pauses before a sentence goes to the painted mouth. Speech (the
  default): the gate that makes other work wait while Crissa speaks is in the kit; no program in this release asks it
  yet.
- **Render is on the menu.** The Render key opens a page where a picture is made from a brief, typed or spoken to
  Crissa; every version is kept on the page with Keep, Again and Change. While the page is full screen the Wall goes
  black and Crissa is shown once, in a small fixed box under the picture. While a picture is being drawn, new lines use
  the painted mouth; the drawn face returns when the engine has stopped. Nothing is shipped or fetched by itself: the
  runner (ComfyUI, GPL-3.0) and the image model's files are fetched only at your press, after a licence tick, or found
  if they are already on the disk. A computer with no graphics card shows the row grey with the reason. The Krew key
  starts the Krew pack's board when the pack is installed and is not offered otherwise.
- **Answering the name.** The name alone gets a short "Hey." at once. A line Crissa is speaking can be stopped by
  saying the name. A thanks that ends a reading takes its page down, and so does a stop you asked for. A turn dropped
  because you kept talking no longer says a late opening line.
- **Readings.** A reading is taken from a source and read from the page; a title no longer keeps filler words ("read
  Genesis again for me" reads Genesis); symbols that used to be spelled out are read as text. A person Crissa does not
  recognise gets public things only (the weather, a reading) and nothing from this computer.
- **Typed lines.** A text box on the Wall ("Type to Crissa") sends a typed line the way a spoken one is sent, with the
  same rule about who may ask for what: no recognised face, no access to this computer.
- **Control Panel.** Two columns; a brain card showing the model Crissa runs on and the other models found on this
  computer; a log box that scrolls; rows that are off on purpose are grey.
- **Setup.** The room step waits until your town is typed, and at the door step the camera stays where you turn it.
- **Fewer faults in the drawn face.** A piece drawn ahead is kept instead of dropped; a line's last pictures are shown;
  the drawn face starts from where the picture on the Wall is after a pause; a piece that arrives late still joins;
  coming back from work, Crissa finishes the look-up pose before speaking. One recorder serves the ear instead of one
  per frame, which removes a steady load from the desktop.
- **Voice ID.** A voice-registration run that keeps no print now says so.
- **Krew 1.0.26** ships with this release: it marries a fresh Crissa install (no engine tiles or stack members beside
  Crissa's brain; panel tiles kept), and its own version file now says 1.0.26.
- **Known not to work yet.** Leaving Render returns Crissa to work at once, without letting the look-around loop reach
  its rest pose first. Keeping the camera lease under Secure is untried on a
  real camera. A load that arrives after a long piece has already begun still sends that piece to the painted mouth.
- **Present, off by default:** one script from the name to the grant (`EAR_BRIDGE_HELD_RESEND`); voice registration
  through the echo canceller (`CRISSA_VOICE_ENROL_AEC`); the stand-in picture
  engine (`CRISSA_RENDER_STUB`); the reasoning-first brain switches (`EAR_BRIDGE_SIDE_ASK_PREFIX`,
  `EAR_BRIDGE_THINK_CAP`); the deluxe voice beside the drawn face (`CRISSA_DRAWN_HEAD_POCKET=0`: keep Priority on
  Speech with it).

- **Added after the first hands-on test of 26** (each has an off switch):
  - A name and a request: "Hang on." comes after 2.0 seconds without an answer, not 2.5
    (`EAR_BRIDGE_WAKE_HANG_ON_WAIT_S`). "Read Genesis and put it on the screen" now looks for Genesis.
  - With Security On, a request from a voice or face not yet confirmed is kept while the camera looks ("Hang on.",
    then "Got it." and the answer; after 8 seconds it is answered as a guest's) (`EAR_BRIDGE_HELD_RESEND=0`). Only
    when a camera is working (`EAR_BRIDGE_HELD_NEEDS_CAMERA=0`). With Security off or ID-only, as on a laptop by
    default, nothing waits.
  - A question about a pause ("why did you stop?") is no longer taken as a request to stop; she says she was
    catching up and goes on from the start of that sentence (`EAR_BRIDGE_STOP_QUESTION=0`).
  - Words you speak in a gap between her pieces, with no interrupt word, are kept: she finishes, then answers them and
    says what she heard (`EAR_BRIDGE_SIDE_TALK_KEEP_USER=0`).
  - When unsure, she says what she understood first (`EAR_BRIDGE_SAY_BACK=0`); a clock line in her prompt stops invented
    times (`EAR_BRIDGE_CLOCK_LINE=0`); a saved town with the weather service down says so instead of asking for the
    town (`EAR_BRIDGE_WEATHER_SAVED_DOWN=0`).
  - "And", "so", "but", "well" or "oh" before her name still wakes her (`EAR_BRIDGE_WAKE_LEAD_FILLER=0`); a bare "read
    it" or "chapter one" reads the last thing she read in the conversation (`EAR_BRIDGE_READ_LAST_TITLE=0`).
  - A reopened conversation looks at you again once on your next spoken turn, and a matched voice with an out-of-date
    face waits for that look (`EAR_BRIDGE_LOOK_ON_REOPEN=0`, `EAR_BRIDGE_HELD_STALE_FACE=0`).
  - A piece asked right after a declined drawing keeps its sound for its pictures
    (`HOUSE_FLASHHEAD_DECLINE_CONTESTED_S=0`).
  - The speaker check turns green when voice and camera agree even if the face cannot tell a sex, and that cell reads
    "not read" (`CRISSA_STACK_UNREAD_SEX=0`).
  - The Wall's type box lines up with the camera bar and clears after sending
    (`HOUSE_WALL_QT_SAY_ALIGN_PIP=0`, `HOUSE_WALL_QT_SAY_CLEAR=0`); a fresh named face shows as "User (face)"
    (`HOUSE_HUD_FACE_VISOR=0`).
  - Control Panel: a part you turned off yourself is grey, not amber, and no longer turns a healthy neighbour amber
    (`CRISSA_PANEL_PARKED_GREY=0`). The brain card, on a kit with no brain switcher, greys and disables its keys, says
    so in one line and says what the model server answers (`CRISSA_PANEL_BRAIN_NOPICKER=0`).

## 1.0.25 (2026-12-04)

- **The Wall is the Qt glass on a desktop with a card.** Where Setup chose the drawn face, the Wall is a Qt window that sits
  as the desktop's background; her face window and the opened menu stay in front of everything. A laptop install keeps
  the Tk Wall, and the Tk Wall draws by itself if the Qt glass cannot start (`install.sh --no-qt` leaves PySide6 out).
- **The same controls on her opened face** wherever it is the centre: on the Wall, in Face only, and when she shows a page.
- **A document she shows appears once,** in her own page window; the Wall no longer paints a second copy under it.
- **Asked to read something, she fetches it** instead of reciting it from memory.

- **She answers her name at once.** Say her name and she answers with a short "Hey" or "Hang on" (chosen at random)
  within about a second, before she has worked out who is speaking; a name said with a request gets the same short
  answer and then the request. The only wait left is the dial you set. Who is speaking is checked alongside and only
  limits what she does, never when she answers. Her own "Hang on" never cuts her off.
- **Her tools are easier to find.** The skills loader is on: a short list of her skills is known on every turn and a
  matching skill is read when needed. Things you ask her to remember can be recalled straight away, and her own
  changelog is part of what she can look up, so "what is new in this version" is answered from this file. The
  release-docs reader takes a tagged release's documents only. The to-do tool ships switched off.
- **Fewer repeats and drops after a tool.** A reply is no longer spoken twice after a tool call, her scripted lead-in
  no longer swallows the rest of the answer, and a claim that something was saved with no save made is replaced by an
  honest line.
- **The Wayland glass.** The menu's rows act when clicked (they did nothing before), the Store row reads Website and
  opens crissa.ai, and Krew is listed only where it has a page of its own. The glass has an all-black mode and a Face
  only mode with her face in one small window (keys appear on hover, four looks, sizes, a frame, lower-left anchor). The Brave Wall page's Wall chip and
  menu line up with the same controls.
- **Setup asks your town** so her weather row shows your weather.
- **A smaller install.** The mediapipe package is gone (the drawn face never ran it), and krew's source no longer
  carries machine paths.
- **Off by default:** the stop-dissolve of the drawn square, demo mode in your own voice, the to-do tool, the card pop
  on the opened render, and the door team.

## 1.0.24 (2026-12-04)

- **The drawn face installs again.** PyPI removed a package version its installer pinned (mediapipe 0.10.9; the drawn
  face's code loads that package but does not run it while she speaks); the kit now carries that wheel and installs it from the kit. New installs of 1.0.23 on a computer
  with a card get the painted mouth until they update.
- **A request said over her line stops her, and is answered once.** When you ask for something new while she speaks
  ("what time is it", "look up the weather"), she stops herself and your request runs as your own turn, wherever she
  is in a sentence. Her brain now chooses only stop, pause or ignore; in 1.0.23 it could also choose to finish the
  line and answer after it, and early in a sentence it often did (`EAR_BRIDGE_OVER_LINE_NO_CONTINUE=0` brings that
  back). The quick line her brain
  used to say first is no longer spoken: asked the time, it could give a made-up clock time before the real answer.
  A pause ("hang on") still gets its short reply. `EAR_BRIDGE_OVER_LINE_SAY_DISPATCH=1` brings the old line back.
- **A reply that repeats itself is ended, and the turn still gets an answer.** A reply that says the same one to
  three sentences three times in a row, or writes a tool call as bracketed text, is stopped at its first copy; she is
  then asked once more for the same turn, and if that fails too she says one plain line that she could not get that
  answer (`EAR_BRIDGE_RUNAWAY_GUARD=0` turns all of this off; `EAR_BRIDGE_RUNAWAY_RETRY=0` keeps only the stop).
- **A reading cut early carries on.** When a reading is interrupted before her brain has sent all of it and she then
  picks it back up, she reads the part that had arrived and carries on past it, instead of ending there.

## 1.0.23 (2026-12-02)

The first public release since 1.0.7. Versions 1.0.8 to 1.0.22 were built and tested but not published; everything
they added is here.

- **Her face drawn live.** On an NVIDIA card with room, Setup times SoulX-FlashHead on your card and, where it
  passes, fetches it (about 7 GB, checked by sha256): her whole face is then drawn from her voice while she speaks.
  Every other computer keeps the painted mouth. Measured figures are in the README's specs.
- **Pocket beside the drawn head.** With the drawn head her voice is Pocket TTS on the processor, so the card only
  draws her face. Chatterbox-Turbo is her voice only with the painted mouth on an NVIDIA card.
- **Her looks.** The pack carries the desk Crissa and Crissa Mobile; the older office library is no longer shipped.
- **Warm starts, made at Setup.** Right after the machine check picks the drawn head, Setup draws the first moments
  of every start picture once and keeps them (66 pictures in 50 s on the reference desktop). They change how the
  first second of a line looks; they do not make her first word come sooner (measured 2026-12-03).
- **The quiet wait is a dial.** She answers after one second of quiet once you stop (it was two). The Control
  Panel's Ears and mouth lane has a dial from 1 to 3 seconds for people who pause longer as they speak.
- **Long answers and readings, piece by piece.** Each piece of a reply is named before its sound exists; the next is
  drawn while the one before is heard; the first line after a restart is drawn.
- **She reads what she shows.** Asked to read a page she put up, she reads that text; her brain no longer writes it
  out again. A page she fetches goes on her screen and is read from there.
- **Stalls instead of glitches.** When her face needs a moment, she plays a short film of her own (a glance, a
  smile) and is back the moment you speak. She works heads-down through every tool call, and asks before stopping
  her work when you speak to her.
- **Words said by their context.** "Read" and "live" are said right for their sentence.
- **Lip sync holds its setting.** The lead between her voice and her lips no longer follows the Wall's display lag,
  which drifted under a busy card; `CRISSA_LIPSYNC_GLASS_FOLLOW=1` restores the follow.
- **Her knowledge.** One local index over her docs, her memories and, only after you say yes in Setup, your folders.
- **Licence.** The source code is now under the Apache License 2.0, with a NOTICE naming Crissa (1.0.0 to 1.0.7 were
  MIT). Her films, pictures and voices stay under `MEDIA-LICENSE.md`.
- **Docs.** Install, architecture, configuration (generated from the shipped files), troubleshooting and plugins
  pages, and this changelog. The README's brain table shows our suggested setup beside two other brains, measured on
  one card, so you can choose your own.

Known not to work: see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) (she sometimes reads out a tool call; the
cure is built and off).

## 1.0.7 (2026-11-02)

- She knows what she runs on: a small local knowledge index over her own docs and memories.
- All OS Off stops the whole install; All OS On brings back what was running.
- A clean first word on the Pocket voice.
- Steadier lips at bows and turns; her own face shows on the pauses.
- Crissa Mobile's mouth re-made on the desk's rules.
- krew 1.0.7: local memory, vector search and web search, a skill builder and a tool builder.

## 1.0.6 (2026-11-01)

- Looks from the Store install, checked against the Store's seal; one tap changes her look.
- A bought look wears its own tune and its own mouths; her phone follows her look.
- Remove a look.

## 1.0.5 (2026-10-31)

- Choose your camera in Setup, with a quick camera check; fixed cameras watch the door too.
- Choose her look.

## 1.0.4 (2026-10-31)

- Secure ends when you walk in.
- Her chin stays her own while she talks.
- krew on a cloud brain works on the first call.

## 1.0.3 (2026-10-31)

- "Hey Crissa" is answered where she is; Secure sees the door.
- A changed look draws fresh; krew installs in one go.

## 1.0.2 (2026-10-30)

- New mouth shapes on both looks; the camera stays on you while you talk.
- She keeps your screen tidy; your first "Hey Crissa" is heard.

## 1.0.1 (2026-10-29)

- Her new desk; Choose skin; a steadier mouth.
- Setup measures your room and runs on the first start; the Control Panel is laid out by lanes; one menu on both
  Walls; she starts after a reboot.
- Her voice at your speakers' level; krew connects.

## 1.0.0 (2026-10-24)

The first public release: Setup with Lila, Voice ID, the Wall on your desktop, her voice picked for your computer,
documents beside her, your phone.
