# Troubleshooting

What is known about this release, and what to do. Every item below was seen on the reference desktop during the
release's own tests; the numbers are from those tests.

## First, where to look

- `~/.crissa/logs/`: one log per part of Crissa. `launcher.log` says what started and why a part stopped;
  `bridge.log` follows each of your turns to the brain and back.
- `.venv/bin/python scripts/crissa.py --plan`: what would start, and every switch it read.
- The Control Panel (from the Wall's menu): each part's state, and a restart button for each.

## Known issues in this release

**Crissa sometimes reads out Crissa's tool calls.** The record of what Crissa's tools did, kept inside Crissa's own earlier words, can
be copied by the brain into a later answer, and then it is spoken. The cure is in the code and off in this release:
`EAR_BRIDGE_HISTORY_TOOL_MARK=1` (in `~/.crissa/tuning.local.json` or the environment) moves that record out of Crissa's
words. It waits for more testing before it is turned on by default.

**After a short page fetch Crissa may not look down.** When Crissa fetches a page that arrives within a few seconds of the
lead-in, Crissa can play a short stall film instead of looking down to Crissa's work. Nothing is lost; Crissa answers as usual.

**The face can fall behind while other work shares Crissa's graphics card.** With a local brain or other work on the same
card, the drawing of a long answer can run behind the voice. Crissa takes a short silent pause at the end of a sentence
while it catches up. If pauses would pass the share you set (40 % by default; Priority: Tasks, "Pause up to" in the
menu), that sentence is shown with the painted mouth instead.

**Leaving Render** returns Crissa to work at once, without letting Crissa's look-around loop reach its rest pose first.

**Keeping the camera lease under Secure** is untried on a real camera.

**A load that arrives after a long piece has already begun** still sends that piece to the painted mouth.

## Common questions

**The Wall is the plain Tk picture, not the Qt glass.** Hover the Wall button in the Control Panel: it ends with "Drawing now: Qt glass" or "Tk Wall" and the reason. The Wall log (`~/.crissa/logs/wall.log`) says the same in one line: PySide6
is not installed (`./install.sh` without `--no-qt` installs it into `.venv`), or `libxcb-cursor0` is missing (Qt's X11
plugin needs it: `sudo apt install libxcb-cursor0`, then restart Crissa). A tiles install (a computer with no card) keeps the Tk
Wall by default; `HOUSE_WALL_QT=1` turns the Qt glass on there. Setup's first start is always the Tk Wall. Crissa works the same
either way. `HOUSE_WALL_QT=0` goes back to the Tk Wall.

**Crissa does not answer.** Open Connect (the Wall's menu, or Setup) and press Test. The address must be the chat
endpoint's base (`.../v1`) or the full `.../chat/completions`; the model name must be one the server serves. Then see
`~/.crissa/logs/bridge.log`.

**Crissa answers before I have finished.** As shipped Crissa answers after one second of quiet. If you pause longer in
the middle of a sentence, raise the **quiet wait** dial in the Control Panel (Ears and mouth, 1 to 3 seconds). It
takes effect without a restart.

**Setup chose the painted mouth on a computer with a card.** Setup's card says why. The drawn head needs at least
12 GB of the card's memory free while the test runs (a local brain on the same card counts against it) and the test
must draw a chunk in 0.95 s or less (15 GB free for the light decoder). You can name the face by hand with
`CRISSA_MOUTH_TIER=flashhead` ([CONFIGURATION.md](CONFIGURATION.md)); on a card that cannot keep up, Crissa's lines then
fall back to the painted mouth.

**Setup says the drawn head's parts are not in this kit.** The download is incomplete, or this is a clone whose
library was not fetched for this version. Download the release again and check its `.sha256`.

**The first start of the drawn head is slow.** Its first start prepares the model on your card for several minutes.
Crissa's painted mouth speaks until it is ready; Setup says so on its card.

**A port is taken.** The launcher refuses to start over another service (exit 3). Start Crissa beside it with
`--port-offset 100`, or move one port with `CRISSA_PORT_<NAME>`; the table is in [CONFIGURATION.md](CONFIGURATION.md#ports).

**No camera.** Crissa runs without one: Setup skips the face photos and Crissa knows you by your voice.

**How much of the card Crissa uses.** The drawn head holds about 11 GB of card memory. With a local brain on the same
card, the two together used about 48 GB of a 96 GB card on the reference desktop. See
[ARCHITECTURE.md](ARCHITECTURE.md#the-card-budget).

## Reporting a problem

Open an issue on this repository with the version (`VERSION` in the install folder), what you said, what Crissa did,
and the end of `launcher.log` and `bridge.log`. Please read the logs first: they can hold what you said to Crissa.

## The Render page and the newest ComfyUI

The Render page has a choice, "Use the newest ComfyUI (not tested by the kit)". It is ticked unless you untick it (or set `CRISSA_RENDER_NEWEST_RUNNER=0`).

- **Pull** with no runner yet builds the newest ComfyUI release first. It is used only if it builds and passes the kit's five checks on this computer. If not, the version the kit tested is installed and the page says, for example, "ComfyUI v0.49.0 did not pass the kit's checks (...), so the tested version v0.48.1 was installed." With no network the newest release cannot be found, and the tested version is installed straight away.
- **Update** with a runner installed says "ComfyUI v0.49.0 is out" and takes it only when you press. The new version is built beside the working one and tested first; the working one is never touched before the new one has passed. The new one counts as working after its first finished picture, and goes back by itself if that fails. A version that failed here is not taken again by itself.
- The kit has not tested the newest version. It holds the tested torch family and installs the release's own plain package list, with no hashes to check, so the page says "not tested by the kit" wherever it names that version.
- Untick the choice and the page offers "Go back to the tested version"; nothing is switched until you press it.
- Nothing here happens by itself, and a kit update never does it.
