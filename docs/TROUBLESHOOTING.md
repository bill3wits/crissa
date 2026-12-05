# Troubleshooting

What is known about this release, and what to do. Every item below was seen on the reference desktop during the
release's own tests; the numbers are from those tests.

## First, where to look

- `~/.crissa/logs/`: one log per part of her. `launcher.log` says what started and why a part stopped;
  `bridge.log` follows each of your turns to her brain and back.
- `.venv/bin/python scripts/crissa.py --plan`: what would start, and every switch it read.
- The Control Panel (from her Wall's menu): each part's state, and a restart button for each.

## Known issues in this release

**She sometimes reads out her tool calls.** The record of what her tools did, kept inside her own earlier words, can
be copied by her brain into a later answer, and then it is spoken. The cure is in the code and off in this release:
`EAR_BRIDGE_HISTORY_TOOL_MARK=1` (in `~/.crissa/tuning.local.json` or the environment) moves that record out of her
words. It waits for more testing before it is turned on by default.

**After a short page fetch she may not look down.** When she fetches a page that arrives within a few seconds of her
lead-in, she can play a short stall film instead of looking down to her work. Nothing is lost; she answers as usual.

**A stall can lengthen a pause a little.** A stall film fills a wait for her pictures; in one case of the release
test it made the pause 0.34 s longer than a plain pause would have been.

**Pauses between the pieces of a long answer.** A long answer is spoken in pieces, with a short quiet between them:
about 1 to 2 s, at most 2.8 s measured.

**Her face can fall behind while her brain writes on the same card.** With a local brain on the same graphics card,
a chunk of her face drawn while the brain is writing a long answer can take longer than the 1.12 s it shows (1.08 s
was the worst in the release test; up to 1.5 s was seen while testing). She holds or plays a stall film until her
pictures are ready; a line that still cannot be drawn is painted instead (and keeps Pocket's voice).

## Common questions

**The Wall is the plain Tk picture, not the Qt glass.** Hover the Wall button in the Control Panel: it ends with "Drawing now: Qt glass" or "Tk Wall" and the reason. The Wall log (`~/.crissa/logs/wall.log`) says the same in one line: PySide6
is not installed (`./install.sh` without `--no-qt` installs it into `.venv`), or `libxcb-cursor0` is missing (Qt's X11
plugin needs it: `sudo apt install libxcb-cursor0`, then restart her). A tiles install (a computer with no card) keeps the Tk
Wall by default; `HOUSE_WALL_QT=1` turns the Qt glass on there. Setup's first start is always the Tk Wall. She works the same
either way. `HOUSE_WALL_QT=0` goes back to the Tk Wall.

**She does not answer.** Open Connect (the Wall's menu, or Setup) and press Test. The address must be the chat
endpoint's base (`.../v1`) or the full `.../chat/completions`; the model name must be one the server serves. Then see
`~/.crissa/logs/bridge.log`.

**She answers before I have finished.** As shipped she answers after one second of quiet. If you pause longer in
the middle of a sentence, raise the **quiet wait** dial in the Control Panel (Ears and mouth, 1 to 3 seconds). It
takes effect without a restart.

**Setup chose the painted mouth on a computer with a card.** Setup's card says why. The drawn head needs at least
12 GB of the card's memory free while the test runs (a local brain on the same card counts against it) and the test
must draw a chunk in 0.95 s or less (15 GB free for the light decoder). You can name the face by hand with
`CRISSA_MOUTH_TIER=flashhead` ([CONFIGURATION.md](CONFIGURATION.md)); on a card that cannot keep up, her lines then
fall back to the painted mouth.

**Setup says the drawn head's parts are not in this kit.** The download is incomplete, or this is a clone whose
library was not fetched for this version. Download the release again and check its `.sha256`.

**The first start of the drawn head is slow.** Its first start prepares the model on your card for several minutes.
Her painted mouth speaks until it is ready; Setup says so on its card.

**A port is taken.** The launcher refuses to start over another service (exit 3). Start her beside it with
`--port-offset 100`, or move one port with `CRISSA_PORT_<NAME>`; the table is in [CONFIGURATION.md](CONFIGURATION.md#ports).

**No camera.** She runs without one: Setup skips the face photos and she knows you by your voice.

**How much of the card she uses.** The drawn head holds about 11 GB of card memory. With a local brain on the same
card, the two together used about 48 GB of a 96 GB card on the reference desktop. See
[ARCHITECTURE.md](ARCHITECTURE.md#the-card-budget).

## Reporting a problem

Open an issue on this repository with the version (`VERSION` in the install folder), what you said, what she did,
and the end of `launcher.log` and `bridge.log`. Please read the logs first: they can hold what you said to her.
