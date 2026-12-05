# Changelog

Every public release of Crissa, newest first. krew is released with the same version number; its changes are in
krew's own changelog.

**How this file is kept.** Each release adds one `## <version> (<date>)` entry at the top, written from that
release's own notes and its record test, before the release is cut: the docs check that runs with every cut
(`tests/test_public_docs_current.py`) refuses a cut whose version has no entry here. An entry says what a person
installing it will notice, in plain words, then what is known not to work; a number in it carries its date. Versions
that were built but never published are named, not described one by one.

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
