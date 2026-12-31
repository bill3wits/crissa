# How Crissa works

One source for this page, the site's architecture page and the README's "How Crissa works" section (the text between
the README markers). Every number is read from Crissa's own logs by the gate report, with its date.

<!-- README:begin -->
You speak; the **ear** hears you; the **bridge** runs your turn, privacy gates, and tools; **your local brain** (or any
OpenAI-compatible server) thinks; **the voice** speaks each piece; **the face** moves in time with the voice; and the
**Wall** shows it all alongside interactive planning canvases, documents, and controls.

| part | what it does | where it runs |
|---|---|---|
| ear & STT | listens (TEN VAD + voice ID), transcribes speech (Cohere ASR) | CPU (`:8190`, `:8096`) |
| presence & camera | identifies who is in the room, ring-buffer vision, Single/Double Secure lock | CPU (`:8219`, `:8192`) |
| bridge | turn-taking, over-line judge, sentence yield, Office privacy gate, tool execution | CPU (`:8194`) |
| brain (Ops + optional Crew) | OpenAI-compatible chat API (default Qwen4 35B-A3B NVFP4; optional second Crew brain) | GPU (`:8000`, `:8005`) or cloud |
| voice & lip aligner | the processor (Pocket) RAM-locked with Keep-Warm, or the card (Chatterbox-Turbo) + aligner | CPU (`:8188`, `:8195`) or GPU (`:8186`) |
| face | SoulX-FlashHead drawn head (warm starts + wake acknowledgements) or painted mouth | GPU (`:8392`) or CPU |
| player & Wall | Qt glass window, Blackboard canvas, Letter/Reader/Slide sheets, Impress control | CPU (`:8100`) |
| Control Panel & Knowledge DB | brain/VRAM fit manager, switch rollback, hybrid FTS + vector local index | CPU (`:8097`, `:8227`) |
<!-- README:end -->

## Current Architecture (2.0.x / Build 32, updated 2026-12-30)

All core services run locally on loopback (`127.0.0.1`). A single port offset (`CRISSA_PORT_OFFSET`) shifts the full
stack so another install can run beside it without conflicts.

### End-to-end talking round trip

    microphone -> ear (8190: TEN VAD + voice print)
               -> speech-to-text (8096: Cohere ASR)
               -> presence & face ID (8219) + camera grabber (8192: zero-copy RAM ring buffer, Secure lamp)
               -> ear bridge (8194: turn-taking, over-line judge, sentence yield, Office privacy gate, tools)
               -> local brain Ops (8000: default Qwen4 35B-A3B NVFP4 on SGLang, 1M context)
                  [optional Krew Crew brain on 8005: Qwen 3.8 27B / Inkling-2-Mini / Nemotron 30B]
               -> voice (Pocket CPU 8188, MemorySwapMax=0 RAM-locked + Keep-Warm, 64 ms warm first-audio;
                         or Chatterbox-Turbo GPU 8186 with painted mouth)
               -> lip aligner (8195)
               -> drawn face (8392: SoulX-FlashHead 1.3B, warm starts + pre-baked wake acknowledgements)
               -> conductor player (8100) -> Qt Wall glass (crissa-wall)

- **Thinking policy:** thinking is enabled for local document jobs and disabled for fast spoken turns.
- **Warm wake acknowledgements (2026-12-30):** pre-baked stored wake acknowledgements on the desk pose clock **385 ms**
  live wake-to-first-audio across 5 equal-chance phrases on the reference desktop.
- **Voice warm latency (2026-12-30):** Pocket TTS on CPU is RAM-locked (`MemorySwapMax=0`) with active Keep-Warm and
  measured **64 ms** warm first-audio latency.

### Interactive visual and workspace tools (separate from LibreOffice)

- **Blackboard (`:8100/blackboard`):** native dark spatial planning and ideating canvas with zones, draggable cards and
  nodes, solid/dashed arrows, Crissa's animated virtual pointer (`wiggle`, `circle`, and `tap` gestures, never touches
  the OS cursor), persistent chalk markers (`circle`, `underline`, `strike`, `highlight`, `callout`), two-way drag and
  click feedback into the next turn, 16:9 slide deck mode, HTML artifact graduation, and pure-Python `.odp` export.
- **Working Board:** lightweight numbered text checklist carried in every turn until cleared.
- **Display Sheet:** Letter (portrait), Reader (landscape two-column with margin comments), and Slide (16:9) layouts.
- **LibreOffice Impress Live Control (`impress_drive`):** separate local loopback UNO driver restricted to
  `outputs/*.odp`, yielding immediately on "Stop", "Hands off", or any mouse or keyboard touch.

### Local document and deliverable engine

Finance, Legal, and Medical office skills run locally with `list_documents`, `read_document`, and `fill_template`
(`.xlsx`, `.docx`, `.md`, `.txt`, `.csv`, `.html`), exact local `calculate`, deterministic `review_deliverable`
verification enforcing DRAFT vs CHECKED gates, background jobs, and the Desk tray (briefs, drafts, morning page).

### Privacy, security, and controlled outcalls

- **Home vs Office mode (fail-closed):** opening a local document in Office mode pauses outside tools, writes
  shape-only logs (no raw document prose), and clears clipboard and temporary holders on close.
- **Single Secure vs Double Secure lock:** Crissa does not toggle, activate, or accept passwords for Double Secure.
- **Room Vision v2 (`look`):** reads frame bursts from the RAM ring buffer with local OCR and gated gimbal movement
  that obeys Secure mode.
- **Zero third-party telemetry:** `ORT_DISABLE_TELEMETRY=1` and offline Hugging Face caches keep runtime libraries quiet.

### Control Panel (`:8097`) and Knowledge DB (`:8227`)

- **Control Panel (`:8097`):** self-contained **Core** (`Ops :8000`) and **Krew** (`Crew :8005`) tabs with live
  per-row VRAM fit math (`nvidia-smi` + `card-memory` table), Ops KV shrink and restore, Dual-Mode planning
  (`2x Qwen 3.8 27B`, `2x Inkling-2-Mini`), Easy/Dev brain and switch editors with deterministic rollback, and the
  dynamic model registry.
- **Knowledge DB (`:8227`):** hybrid SQLite FTS plus local vector embeddings (`intfloat/multilingual-e5-small`) indexing
  kit docs, manuals, memory, Krew docs, and active Ops/Crew model READMEs, with semver no-downgrade release checks and
  automatic loopback refresh hooks.

### Current service ports (loopback `127.0.0.1` only)

| service | port | role |
|---|---|---|
| Ops local brain | 8000 | default SGLang brain (`Qwen4 35B-A3B NVFP4`) |
| forwarder | 8001 | optional add-on pack hop |
| Crew local brain | 8005 | optional Krew second brain |
| Speech-to-text (ASR) | 8096 | Cohere ASR on CPU |
| Control Panel | 8097 | Core/Krew tabs, VRAM fit, switch editors, rollback |
| home feed | 8099 | Wall home feed |
| conductor player | 8100 | Wall window, `/blackboard`, media/player API |
| browser debug | 8183 | Crissa-managed browser loopback port |
| ComfyUI (Render) | 8184 | optional local image/video runner |
| Multilingual voice | 8185 | optional non-English GPU voice |
| Chatterbox-Turbo | 8186 | GPU voice (paired with painted mouth) |
| Audio8 | 8187 | CPU announcer (non-kit) |
| Pocket TTS | 8188 | CPU voice (RAM-locked + Keep-Warm) |
| Kokoro TTS | 8189 | resident fallback CPU voice |
| Ear (STT turns) | 8190 | TEN VAD + voice print turns |
| camera grabber | 8192 | zero-copy RAM ring buffer, snapshots, PTZ |
| background door | 8193 | gated background brain door |
| ear bridge | 8194 | turn-taking, over-line judge, tools, privacy gate |
| lip aligner | 8195 | word timing alignment |
| enroll | 8196 | registration coach |
| oracle | 8197 | face check and door feed |
| Presence | 8219 | room presence, face ID, Single/Double Secure lamp |
| phone bridge | 8226 | optional companion link |
| Knowledge DB | 8227 | hybrid SQLite FTS + local vector index |
| drawn head | 8392 | SoulX-FlashHead 1.3B live face service |

One offset (`CRISSA_PORT_OFFSET`) shifts the kit-managed ports together. See [CONFIGURATION.md](CONFIGURATION.md#ports)
for the generated table.

### Current GPU card budget (RTX PRO 6000 Blackwell Workstation Edition, 96 GB)

Figures come from `card-memory.json` (measured holds add a 2.0 GiB margin for `free_gb_needed`) and `2026-12-30`
measurements. Entries without a measured run are labeled explicitly.

| component | held VRAM | free needed | measured / notes |
|---|---|---|---|
| Drawn head (`SoulX-FlashHead 1.3B`, full 448 px) | 11.8 GiB (cap 11.0 GiB; earlier run 10.9 GB) | 12 GB gate | 2026-12-30 stack measurement (earlier 2026-11-24 single run: 10.9 GB) |
| Drawn head (light decoder) | 14.0 GiB cap | 15 GB gate | not measured |
| Ops default: `Qwen4 35B-A3B NVFP4` (SGLang, 1M ctx) | 38.1 GiB (39,027 MiB) | 40.1 GiB | measured 2026-12-23 alone (6 at once, 335,680-token pool) |
| `Qwen 3.8 27B` dense (SGLang, 131k ctx) | 41.3 GiB (42,329 MiB) | 43.3 GiB | measured 2026-12-23 alone (8 at once, 312,093-token pool) |
| `Inkling-2-Mini` (SGLang, 131k ctx, on trial) | 40.3 GiB (41,252 MiB) | 42.3 GiB | measured 2026-12-23 alone (4 at once, 262,144-token capped pool) |
| `Nemotron 3.5 Lightning 30B` (131k ctx) | 37.2 GiB (38,066 MiB) | 39.2 GiB | one sample 2026-12-26 beside drawn head stack |
| `Muse Glimmer 1.5 30B` (1M ctx, not offered) | 53.8 GiB (55,141 MiB) | 55.8 GiB | one sample 2026-12-26 beside drawn head stack |
| Chatterbox-Turbo (GPU voice, painted mouth) | 4.5 GB cap (3.7 GiB peak) | 6 GB gate | measured 2026-10-06 |
| Pocket TTS (CPU voice, RAM-locked) | 0 GB VRAM | 0 GB | CPU + ~4 GB RAM; 64 ms warm first-audio (2026-12-30) |
| Render: SDXL / Qwen-Image / Wan 2.2 still | 7.5 / 29.2 / 21.3 GB added | 14 / 34 / 44 GB gate | measured 2026-12-05 and 2026-12-10; gates keep 4 GB headroom |
| Two brains together (e.g. Ops + Crew) | sum of holds + 2 GiB margin | live solver | Dual-Mode planned in CP; exact combined peaks unmeasured |

## Historical turn trace, measured (2026-11-28, Build 23, reading from Genesis, drawn head, Pocket)
Times are from the moment the bridge sent the turn to the agent (t = 0). The full turn was 3.8 minutes of speech in
eleven pieces, 100 % of it drawn.

| t (s) | what happened |
|---|---|
| just before 0 | a second sentence arrives ("Please read from Genesis one.") while the first reply is being written: the whole turn is sent again (every added word re-sends the turn) |
| 0 | the turn goes to the agent |
| 1.3 | the bridge already has the lead-in ready ("Putting that up on the screen for you.") |
| 0 - 6.2 | the agent writes the display tool call, with the chapter's text in it |
| 6.7 | the second round starts; the agent's first words come 0.12 s later |
| 7.6 | the lead-in goes to the voice |
| **9.3** | **Crissa's first word is heard** (the lead-in, drawn) |
| 11.6 | the first reading piece (749 characters) goes to the voice; it plays from about 13 s |
| 13 - 230 | six reading pieces of 443-749 characters, each 26-44 s of sound; between pieces 1.10-1.33 s of quiet |

What each piece measured (the gate report, 11:37-11:41):
- every chunk of 1.12 s of picture drawn in 0.88-0.91 s (median per piece); the worst, 1.07 s, the first chunk of the
  first long piece. While a piece is drawn, the drawing alone runs the card at its power limit (100 % busy, about
  580 of 600 W, read off the card during this reading), so 0.88-0.91 s is the card's full speed at this size;
- the voice (Pocket, on the processor) made its sound at 3.6-3.8 times real time;
- the drawing ran ahead of the voice by only 0.12-0.24 s at its thinnest after the first chunk, because every piece
  started cold;
- the drawing of each piece finished 4.3-8.4 s before its sound ended, and the card then waited: the next piece's
  drawing was refused while a piece was on the air ("busy") and started only once that one had been heard;
- the start of each drawn piece sat within 0.18-0.34 s of its sound (4-8 film frames).

What this turn says:
- **The card keeps up.** With the voice on the processor, the drawing is faster than real time on its own.
- **The waits are in the hand-offs:**
  - the agent writing the chapter out again (6 s);
  - a piece's drawing waiting for the one before it to be heard (4-8 s of idle card per piece);
  - a quiet gap of about 1.2 s between pieces.

## Build 23, in plain words (what it ships)
1. **A piece is announced by name before its sound exists.**
   - The bridge names every piece of a reply (`r<turn>-p<order>`), and the name stays the same for the piece's whole
     life.
   - the voice tells the drawing side "this piece is coming, this long".
   - The player opens the piece by that name, not when sound happens to arrive. A missing beat of sound can no longer
     close a piece that is still playing; that fault turned whole pieces to the painted face on 2026-11-28.
   - A piece whose voice comes late (the voice makes one piece at a time) keeps its name and its drawing.
2. **A queue of one, across the pieces of a reply.**
   - While one piece is being heard, the drawing service draws the next one (a third is refused).
   - It says when that piece will go on the air in its own clock: the end of the piece before, plus a short gap.
   - the voice waits for that time and starts the piece there, so picture and sound start together.
   - Each piece is still its own line: no piece is joined onto the one before.
3. **One road for the sound.** An announced piece's sound travels only through the drawing side's prepare road (in
   batches, retried), not also through the painter's mailbox. If an announce fails, the piece falls back to the older
   way, with the two safety fixes kept on:
   - an empty read of sound no longer closes a piece;
   - a late timing post no longer wipes the piece.
4. **The first line after a restart is drawn.** The drawing slot is made when the player starts, not at the first
   line.
5. **The voice beside the drawn head is Pocket, on the processor,** so the card only draws.
6. **Crissa's start pictures.**
   - The drawn head starts each piece from a still of Crissa's own loop. Those stills are now levelled (the mouth was 3
     degrees off).
   - None of them has the eyes closed (a piece that started on a blink kept the eyes shut).
7. **The reader.**
   - When you ask Crissa to read what Crissa has just shown, the bridge reads the shown text itself.
   - The agent only picks what to read; it does not write the chapter out again.
   - the lead-in is always said first, and only what Crissa says is spoken before the reading.
8. **A reading's budget** is 4,096 tokens per request; "go on" fetches the next part.
9. **One chunk in hand on a busy card.** A piece that would start with no picture drawn while the card is busy
   waits for one more chunk of pictures (at most 1.2 s), so the face keeps up. Pacing Crissa's agent to the voice is built
   and off: an owner may turn it on; the kit never slows the thinking on its own.
10. **Pictures in hand before a piece starts on a busy card.**
   - Any piece that starts while the card is busy waits until it has 1 to 3 chunks of pictures in hand: more for a
     longer piece. On a quiet card nothing waits.
   - While the light way of drawing is slow, the drawing stays on it for the rest of that line.
   - When the player lets go of a line, the card stops drawing it at once and turns to the next piece.
11. **A short human stall fills a wait at a boundary.**
   - When a piece must wait 1.2 to 9 s for its pictures, the voice asks the player for one stall: a short film of
     Crissa's own that starts and ends on the plate (eyes on the top of the screen), picked at random, never the same one
     twice running, at least 8 s apart.
   - The stall plays only when the library names stall films. Without them, the wait is a plain pause on the loop.
   - One stall at most inside a wait; the rest of a longer wait is spent on the plate. Shorter waits are a plain pause;
     longer waits are Crissa's normal loop, never a chain of stalls.
   - The moment the ear hears you, the stall ends and Crissa is back on the plate within half a second.
   - The stall films are made ready when the player starts, so a stall never waits for a film to be read.
   - New in 1.0.26, a pause instead of a stutter: when other work on the same card slows the drawing, a long reply is
     spoken in sentence-sized pieces and, at a sentence end, Crissa takes one silent pause clip (a sip of water, a swallow,
     a hair tuck, a small cough into the hand or a still hold) while the drawing catches up. If the pauses would take
     more than the set share of the speech (40 % unless changed in the menu), the sentence is shown with the painted
     mouth.
12. **Crissa works heads-down through every tool call.**
   - Once a tool call starts and the lead-in is said, Crissa looks down to Crissa's work. A later round of tools in the same
     answer sends Crissa down again.
   - Crissa comes up when Crissa's answer goes on the air, so a wait for the drawing after a fetch is spent working.
   - The move is a fade between Crissa's own films. A filmed look-up and back-to-work is not in this build.
13. **Spoken to while Crissa works, Crissa asks first.**
   - Crissa looks up and asks, in one short line, whether to pause the work.
   - Yes: the work stops, your words become the request, and the paused request is carried into the next turn.
   - No, or nothing: Crissa goes back to work and its answer still comes.
14. **The spoken stall (built, off in this release).** The scripted lines ("Hang on for me.", "Okay, thanks.") can be
   short films of Crissa with their own sound: the player plays them back to back with a stall at the plate's seams, and the
   voice side plays each film's sound at its first moving frame, with no drawn mouth over it. It is switched off until
   the films have been made and passed; the kit's stall plays silent as in item 11.
15. **Words said by their context.** A word written the same but said two ways ("read", "live") is respelled for
   the voice by a small table of rules in `config/speak-homographs.json`; the screen and Crissa's memory keep the real word.
16. **A warm start for the drawn head (on).** The quiet lead of each start picture is drawn once and kept on disk
   (`<state home>/flashhead/warm-starts/<library>/`), so every line's first pictures already have motion behind them and
   nothing more is drawn at a line's start. Setup makes them right after it settles on the drawn head (before the voice
   is chosen), so Crissa's first words start warm; if that step cannot finish, the drawing service makes them while idle
   after its first start. Off for one computer: `"warm_start": false` in `<state home>/flashhead/service.json`.
17. **The quiet wait, and its dial.** The mouth opens only after you have been quiet for the quiet wait (`turn.final_s`
   in `config/crissa-talk.json`): 1.0 s as shipped, set between 1.0 and 3.0 s in the Control Panel (Ears and mouth), live
   without a restart. Crissa's agent already starts on your words during the wait; only the voice waits. The floor is 1.0 s
   because the ear hears you start again 0.3 to 0.5 s late, so a comma or a breath inside your sentence is never answered;
   if you pause longer to think, Crissa may begin, and your first word stops Crissa. Crissa's first word is counted from the end of
   this wait.
18. **Where the lips start against the voice.** The mouth is drawn 208.333 ms ahead of the sound
   (`CRISSA_LIPSYNC_DEFAULT_MS`, five film frames) on a computer that has no `<state home>/lip-sync.json` of its own; the
   menu's Lip sync item changes it for one computer. The lead stays where it is set for the whole reply: it no longer
   follows the Wall's display lag (`CRISSA_LIPSYNC_GLASS_FOLLOW=0`), which under load had carried the lips well ahead of
   the voice inside one reading.
19. **The desk Wall repaints only the drawn square while Crissa speaks** (`HOUSE_WALL_HEAD_REGION=1`). The Wall keeps the
   letters of each loop frame it has drawn. When the drawn head speaks over a loop frame, the Wall reuses that frame's
   letters and draws again only the cells Crissa's square can reach, the way a painted mouth tile is patched, and checks a
   sample of those frames against a whole drawing (a difference turns the shortcut off). On the reference desktop the
   Wall then drew about 24 frames a second while Crissa spoke, where a whole fresh drawing of every frame gave 17 to 20.
   Off (`0`), every speaking frame is drawn whole.
20. **Spoken to while Crissa speaks.** Crissa's name or a stop word cuts Crissa at once. Other words said over Crissa's line go to the
   brain with what Crissa has said so far, and it answers with one choice: stop (a new request or a question, which then
   runs as your own turn with Crissa's tools), pause (a hold or a correction: Crissa stops and asks), or ignore (talk in the
   room, or "keep going"); a listener's "uh huh" is ignored without asking. The choice to finish Crissa's line and answer
   after it is withdrawn (`EAR_BRIDGE_OVER_LINE_NO_CONTINUE=0` brings it back, as 1.0.23 had it). When Crissa stops itself for a request,
   the quick line the brain writes with that choice is not spoken: the request's own answer follows
   (`EAR_BRIDGE_OVER_LINE_SAY_DISPATCH=0`; `1` says it first, as 1.0.23 did). A pause keeps its line.

## The two faces, and what each needs
- **Painted**: any Linux x86-64 computer; no graphics card. It is the face wherever Setup's check does not pick
  the drawn head.
- **Drawn**: picked by Setup's check on an NVIDIA card with room (Setup times it on the card first, then draws Crissa's
  warm starts, about a minute); the voice then runs on the processor (Pocket), so the card only draws. Measured on an NVIDIA RTX PRO 6000 Blackwell Workstation
  Edition: 0.88-0.91 s to draw each 1.12 s of picture (2026-11-28, a 3.8-minute reading, every piece drawn).

### Size of the drawn square
The kit draws 448 pixels. On the reference card 512 also drew in time on a quiet card (0.883 s for each 1.12 s,
2026-11-29); there is no switch for it yet.

### What Setup chooses, in order
1. The voice this computer can run.
2. The face. On an NVIDIA card with room, Setup times one chunk of the drawn head on the card. If it passes it fetches
   the drawn head's files (about 7 GB, every file checked by sha256), times it again (the full decoder can win), and
   draws Crissa's warm starts (about a minute). Otherwise it says why and Crissa wears the painted mouth.
3. The voice beside the face: with the drawn head, Pocket on the processor, so the card only draws. A voice block you
   wrote yourself is never replaced.

The choice is kept in `<state home>/mouth-tier.json`. The bars of each face and each voice are generated from the
kit's own tables in [CONFIGURATION.md](CONFIGURATION.md).

### The voice and the face go together
Two pairs: the drawn head with Pocket on the processor, or the painted mouth with Chatterbox-Turbo on the card (on a
computer without a card, the painted mouth with Pocket). In this release the pair is chosen once, at Setup. If one
line's pictures are not ready, that line falls to the painted mouth and keeps Pocket; changing both together at a
line's start is planned.

## Crissa's services, one port each (Build 23 baseline, superseded by table above)
Every part runs on this computer and talks over loopback; one offset moves them all (`CRISSA_PORT_OFFSET`).
The player and the window 8100; the microphone's turns 8190; speech to text 8096; the bridge 8194; the voice:
Pocket 8188 (processor) or Chatterbox-Turbo 8186 (graphics card); the drawn head 8392; Crissa's knowledge 8227;
the Control Panel 8097. The launcher starts each as its own child and restarts one that stops or stops answering;
the launcher itself runs as a user service, so it comes back after a crash and at login. The whole port table is in
[CONFIGURATION.md](CONFIGURATION.md#ports).

One turn, end to end, by service:

    microphone -> the ear (8190: when you speak, what you said, whose voice)
               -> speech to text (8096)
               -> the bridge (8194: the end of your turn, your agent, Crissa's tools, the pieces to speak)
               -> your agent (wherever you put it; any OpenAI chat-completions server)
               -> the voice (Pocket 8188 or Chatterbox-Turbo 8186), one piece at a time
               -> the face: the drawn head (8392, on the card) or the painted mouth (in the player)
               -> the player (8100) -> the Wall on your desktop

Beside that chain: Crissa's knowledge (8227) answers Crissa's recall tool, the face check and presence know who is in the room,
and the Control Panel (8097) shows every part with a restart key.

## The card budget (Build 23 baseline, 2026-11-24 to 2026-11-28)
What each part holds on an NVIDIA card, measured on the reference desktop (one NVIDIA RTX PRO 6000 Blackwell
Workstation Edition, 96 GB):

| part | card memory | measured |
|---|---|---|
| the drawn head (full decoder, 448 px) | about 11 GB (10.9 GB) | 2026-11-24 |
| the drawn head and a local brain (Qwen3.8-27B, NVIDIA's NVFP4 build, on SGLang) together | about 48 GB of 96 GB | 2026-11-28 |
| Chatterbox-Turbo, Crissa's card voice with the painted mouth | 4.6 GB | 2026-10-24 (release 1.0.0) |
| Pocket, the voice beside the drawn head | none: it runs on the processor | |

While a piece is drawn, the drawing alone runs that card at its power limit (about 580 of 600 W, 2026-11-28). The
drawn head's bar in Setup is 12 GB of the card free at the moment of its test (15 GB for the light decoder without
the timed test). Smaller cards are not measured.

## Limits today
- Linux only. English only.
- The drawn head is measured on one card only.
- Crissa's first word can take several seconds when the agent first calls a tool: on 2026-11-28 it came 9.3 s after the
  turn was sent, for a reading that needed a tool call.
- A long reading is several pieces with a short quiet between them, not one unbroken voice.
- While Crissa's agent writes a long answer on the same card, the pictures drawn at that moment (the lead-in before a
  reading) come slower than real time: up to 1.5 s for each 1.12 s of picture on 2026-11-29.
- A long answer of Crissa's own can pause about 2 s before its second piece (at most 2.4 s measured, 2026-11-28 and 29).

## Where each part is described
`docs/packs/`: the Wall (`wall.md`), the voice, the ear, the drawn head, the face check; THIRD-PARTY-NOTICES.md for
every outside part and the services Crissa's tools call. Every page: [the docs index](README.md).
