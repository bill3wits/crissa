# Plugins: krew, and how a plugin attaches

Crissa carries no agent framework. Everything that thinks for her comes through one door, the agent you connect
([Choose her brain](../README.md#choose-her-brain)). A plugin attaches to her through the four seams below; none of
them needs a change to her code.

## krew, today

Crissa works with any agent that speaks the OpenAI chat API, local or cloud. krew is a Hermes Agent plugin: it runs on its own as an operational crew, or plugs into Crissa.

krew lives in its own repository, released with the same version number as Crissa. It is the crew that works between
your turns: a front door who speaks for the crew, a coordinator, coders, a reviewer, a designer and researchers, with
their skills, a task board and the timers that work it. With krew installed beside her:

- her Control Panel shows krew's services in their own section, with their state, logs and Run now / Off keys;
- krew can drive her Wall (put a page up, cue her, ask her a question, stop her) through her player;
- krew's front door can be her brain: krew offers its endpoint, and Connect lists it under "Detected";
- her knowledge index and krew's docs index read each other (the same index format and the same small embedding
  model), so either can answer from both.

Without krew, every one of those simply reads "krew not installed" and nothing else changes. krew's own README and
docs say how to install and run it.

## The four seams

### 1. An endpoint offer (her brain)

A program on the same computer offers itself as her brain by writing one file:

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

### 3. Her player (driving the Wall)

Her player listens on `127.0.0.1:8100` (see [CONFIGURATION.md](CONFIGURATION.md#ports)). A plugin on the same
computer can read her state, put a page on her screen, cue a film and ask her to say a line through its `/v1/`
routes, the way krew's Wall plugin does. Loopback only: nothing of hers listens on another address.

### 4. Her knowledge (what she can recall)

Her knowledge lane (`127.0.0.1:8227`: `/v1/query`, `/v1/read`, `/v1/status`) answers questions over her index. An
installed krew's docs index is read live beside hers. Its sources, and what it never reads, are in
[docs/packs/knowledge.md](packs/knowledge.md).

## Writing your own

- Keep it on loopback, and name ports from [the port table](CONFIGURATION.md#ports) (`CRISSA_PORT_OFFSET` moves them
  all).
- Write only inside your own home and the two folders above; Crissa never runs code from them, she only reads them.
- If your add-on is built on Crissa, the [NOTICE](../NOTICE) asks you to keep its notice.
