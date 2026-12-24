# Working on Crissa

## From a clone

The repository holds the code only. The library (films, mouth pictures, voice clips) is a release download, fetched
for the version you name and checked by sha256:

    git clone <this repository> crissa && cd crissa
    scripts/get-library.sh <version>
    ./install.sh
    .venv/bin/python scripts/crissa.py

The first start walks Setup, as in [INSTALL.md](INSTALL.md), including the drawn head's check on a card.
`CRISSA_LIBRARY_URL` names another download address.

## Tests

    uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt pytest   # uv: ~/.local/bin
    .venv/bin/python scripts/run-tests.py

Each test file runs in its own process (some modules load under two names, and one process for everything lets one
file's import shadow another's); `.venv/bin/python -m pytest tests/<file>` runs one file.

Tests that need the library (or a file only the reference install carries) are listed in `tests/ci-skip.txt` and
skipped; with the library in place, `--no-ci-skip` runs them too.

## Before you push

    git config core.hooksPath .githooks

The pre-push hook runs `scripts/scrub.py`, which refuses keys, private paths and the private words this project
keeps out of its history. CI runs the same scrub and the tests on every push.

## The docs

The pages in `docs/` and the README are kept current by a check that runs with every release cut: it refuses a
release whose configuration page misses a shipped switch, whose changelog has no entry for the version, whose docs
index misses a page, or whose measured numbers are older than the release's own record test. The configuration page,
the README's specs and brain tables and `docs/brain-ab.svg` are generated from data; edit the data, not the page.

**What this card can run.** One table lists what each feature needs of the card: `config/crissa-card-memory.json` (the card memory that must be free, the most a feature holds while running where that is known, the files' size on disk kept apart, and what happens when the card is too small). A figure nobody has measured says "not measured" and is never estimated. The README's "What this card can run" table is written from that file: after changing the file, run `python3 scripts/card-memory-docs.py --write`; `--check` fails when the README is out of step. Tests hold the table equal to the mouth, voice, render and tested-pulls files.
