# Plugins: krew, and how a plugin attaches

Crissa carries no agent framework. Everything that thinks for Crissa comes through one door, the agent you connect
([Choose the brain](../README.md#choose-the-brain)). A plugin attaches to Crissa through the four seams below; none of
them needs a change to Crissa's code.

## krew, today

Crissa works with any agent that speaks the OpenAI chat API, local or cloud. krew is a Hermes Agent plugin: it runs on its own as an operational crew, or plugs into Crissa.

krew lives in its own repository, released with the same version number as Crissa. It is the crew that works between
your turns: a front door who speaks for the crew, a coordinator, coders, a reviewer, a designer and researchers, with
their skills, a task board and the timers that work it. With krew installed beside Crissa:

- Crissa's Control Panel shows krew's services in their own section, with their state, logs and Run now / Off keys;
- krew can drive the Wall (put a page up, cue Crissa, ask Crissa a question, stop Crissa) through the player;
- krew's front door can be the brain: krew offers its endpoint, and Connect lists it under "Detected";
- Crissa's knowledge index and krew's docs index read each other (the same index format and the same small embedding
  model), so either can answer from both.

Without krew, every one of those simply reads "krew not installed" and nothing else changes. krew's own README and
docs say how to install and run it.

## The four seams

### 1. An endpoint offer (the brain)

A program on the same computer offers itself as the brain by writing one file:

    ~/.crissa/endpoints.d/<id>.json
    {"name": "My agent", "url": "http://127.0.0.1:9000/v1", "model": "my-model",
     "session_header": "X-My-Session-Id", "system_prompt": "",
     "key_ref": {"env": "MY_AGENT_KEY"}}

Connect and Setup list it as "Detected"; nothing changes until the person picks it. A key is never copied: `key_ref`
names where it lives (`{"env": "VAR"}`, or `{"file": "/abs/path", "name": "VAR"}` for a `VAR=value` line), and it is
read only when a question is sent. `session_header` gives the agent a stable id per conversation, for an agent that
keeps its own memory. `"system_prompt": ""` means the agent brings its own personality: Crissa sends it no system
message.

### 2. A Control Panel add-on (its tiles)

A plugin writes one manifest into `~/.crissa/panel.d/` (every `*.json` there is one add-on):

    {"schema": "crissa-panel-addon/v1", "id": "my-addon", "title": "My add-on",
     "tiles": [{"unit": "my-addon.service", "label": "My add-on - what it is", "port": 9000},
               {"label": "Its page", "href": "http://127.0.0.1:9000/"}]}

Tile kinds, by the keys present: `status` (a JSON report file's `level` and `headline`), `match` (one tile per
service unit matching a pattern), `unit` (a full tile: state, journal, Restart / Start / Stop), `link` (a page). A
manifest that cannot be read, or a tile that breaks a rule, is listed as an error and skipped: the panel never fails
because of an add-on. krew's repository has the full contract (`docs/PANEL-CONTRACT.md`).

### 3. The player (driving the Wall)

the player listens on `127.0.0.1:8100` (see [CONFIGURATION.md](CONFIGURATION.md#ports)). A plugin on the same
computer can read Crissa's state, put a page on the screen, cue a film and ask Crissa to say a line through its `/v1/`
routes, the way krew's Wall plugin does. Loopback only: nothing of Crissa's listens on another address.

### 4. Crissa's knowledge (what Crissa can recall)

Crissa's knowledge lane (`127.0.0.1:8227`: `/v1/query`, `/v1/read`, `/v1/status`) answers questions over Crissa's index. An
installed krew's docs index is read live beside Crissa's. Its sources, and what it never reads, are in
[docs/packs/knowledge.md](packs/knowledge.md).

## One list of what is installed

The Control Panel's Crissa Kit tab lists every installed plug-in, one row each ("Name 1.0: 3 panel tiles, 23 tools,
documents, a board."), built only from the files a plug-in leaves: its panel manifest (seam 2), its tool manifests in
`~/.crissa/tools.d/<id>/tool.json` and its knowledge manifest in `~/.crissa/knowledge.d/<id>.json` (seam 4). A plug-in
that names a board (a tile for a `*dashboard.service` unit with a page) gets that board started when the person
double-clicks the program icon, and the menu's pack key offers a choice when there is more than one. A plug-in cannot
add new tool code to the agent. A pack appears on the Download list when the kit's release file pins it
(`config/knowledge-release.json`, `packs`): the download is checked against its tag and checksum, unpacked, and never run.

## A pack with its own brain

A pack may bring a brain of its own (today: the Krew pack's Crew). The Control Panel's button for it decides, and there
are only two ways:

- **Its own brain**, when there is room on the card for a second brain beside what is loaded. The press starts it, or
  finds it already answering. The room is the brain's size plus a safety margin of 2 GB, and the memory the drawn head
  still needs when it is not loaded yet. A size the kit does not know counts as no room.
- **The brain already running**, when there is not. Nothing is started but the pack's board; the pack's chain already
  steps down to the brain Crissa uses.

If no brain answers and nothing fits, the press says so and does nothing ("none").

Where to change it: the card decides, and the pack's tab only shows the answer and a **Check again** key (it starts
nothing). To make room, unload a brain on the Core tab and check again; to give the pack its own brain, free the card
and press the pack's button.

What decides it lives in the pack's own panel manifest: `"brain": {"unit", "endpoint", "model_env"}` names the pack's brain
and `"needs": {"hardware": ["nvidia"]}` says it needs a graphics card. The pack then has no tile and no tab on a computer
without that card, and a pack that is not installed has none anywhere. The Kit tab's Download list stays, except that a pack
which needs a card is not offered on a computer with none.

This button is the one place the kit starts a pack's brain. The desktop icon, the menu's key and every other road still
refuse it, and no road ever starts a twin of the camera or recognizer, or a gateway. A press while Crissa is speaking, or while
a brain is still loading, is refused and starts nothing.

## Writing your own

- Keep it on loopback, and name ports from [the port table](CONFIGURATION.md#ports) (`CRISSA_PORT_OFFSET` moves them
  all).
- Write only inside your own home and the two folders above; Crissa never runs code from them, Crissa only reads them.
- If your add-on is built on Crissa, the [NOTICE](../NOTICE) asks you to keep its notice.
