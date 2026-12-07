# Crissa knowledge module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional knowledge module, `modules/knowledge`: what she knows, indexed on this computer
(`modules/knowledge/README.md`). One local index (SQLite full-text search plus small vectors from one CPU model, fetched
once at install and checked by sha256) over her own documentation, the camera's documentation and this camera's report,
this install's files, krew's docs when krew is installed, and - after you approve a scan in Setup - the folders of yours
you tick (nothing hidden, no secrets). Her `recall` tool reads it first and names the file. Nothing leaves this machine
but fetches of public documentation (our repositories' files at your release, the camera vendor's pages), each through
the egress switch. The install builds its own env from a hash lock (`modules/knowledge/scripts/crissa-knowledge.py --install`; ./install.sh runs it). It carries
no index, no model and nothing of anyone's files.

Built from ref `6be3973a57fb5887eb296330aa3a01c9d7fe6f69` by `scripts/crissa-export.py`.
