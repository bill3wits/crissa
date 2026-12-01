# Crissa knowledge module (optional)

What she knows, kept on this computer: one local index over her own documentation, the camera's, this install's
files, krew's docs when krew is installed, and - after you approve a scan in Setup - the folders of yours you tick.
The light Wall install skips it; nothing here is needed to watch her or talk to her. With it, her `recall` tool
reads this index first and her answers name the file they came from.

**Everything runs locally.** The index is SQLite (full-text search) plus small vectors from one CPU model. Nothing
leaves this machine but these fetches of public documentation, each through the egress switch (kill-search refuses
them): our public repositories' tags and files at your release, the camera vendor's pages, and the model files once
at install.

## Sources, and when each is read again

| source  | what                                                                       | refresh                         |
|---------|----------------------------------------------------------------------------|---------------------------------|
| kit     | this install's README, docs, every module's README, the configs            | hourly, and when the version changes |
| release | our READMEs and docs from the public repos at your version's tag           | daily: one request for the tags |
| camera  | the camera vendor's documentation pages, and this camera's own report      | at Setup, then monthly          |
| files   | your folders (Documents and Desktop by default), text files only           | the schedule you chose          |
| memory  | what you asked her to remember, documents you gave her, her day summaries  | every ten minutes               |
| krew    | with krew installed: its docs, its services list; its own index read live  | every ten minutes               |

Your files: nothing is read until you tick the folders in Setup (Your files) or run `scan --approve`. Hidden files and
folders are never read; neither is anything that looks like a secret (`.env` files, keys, certificates, key rings,
password stores, credentials, tokens, a file whose first bytes look like key material), browser profiles or package
caches. Text files only, each under 2 MB, at most 5000 a scan. The index keeps the text of the passages and the path;
nothing is copied.

## Run

    python3 modules/knowledge/scripts/crissa-knowledge.py --install            # once: the env and the embedding model
    python3 modules/knowledge/scripts/crissa-knowledge.py                      # serve on the port table's knowledge port
    python3 modules/knowledge/scripts/crissa-knowledge.py build [--force]      # read every source now
    python3 modules/knowledge/scripts/crissa-knowledge.py query "how do I turn the microphone on"
    python3 modules/knowledge/scripts/crissa-knowledge.py scan --approve [--folders ~/Documents,~/Notes] [--every-days 7]
    python3 modules/knowledge/scripts/crissa-knowledge.py status
    python3 modules/knowledge/scripts/crissa-knowledge.py measure [--agent]    # the 20 questions per source

The launcher (`scripts/crissa.py`) starts it as the lane `knowledge` once it is installed; the Control Panel shows the
lane with one line (how many documents, how many sources, and that nothing leaves the machine); All OS Off stops it
with the rest and Turn On All Services brings it back. Off: `CRISSA_KNOWLEDGE=0`.

## The model

`locks/embedding.json` names the one embedding model (intfloat/multilingual-e5-small, 384 numbers, CPU) at a pinned
revision, its two files with their sha256, and the prefixes it wants. krew uses the same model, so a vector from
either side compares, and a krew that is installed is read as one more index (same tables, same query) - not copied.
Without the model files or their runtime the index still builds and answers on keywords alone, and `status` says so.

## State

    <state home>/knowledge/index.db       the index
    <state home>/knowledge/state.json     when each source was read, and how it went
    <state home>/knowledge/status.json    the Control Panel's line
    <state home>/knowledge/scan.json      your files approval: folders, schedule
    <state home>/knowledge/cache/         fetched public documentation (release files, vendor pages)
    <state home>/knowledge/env            the module's own Python env (from locks/knowledge-<target>-py312.txt)
    <state home>/knowledge.d/*.json       an add-on's manifest: folders of its own to index, an index of its own to read
