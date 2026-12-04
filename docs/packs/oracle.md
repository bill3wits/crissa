# Crissa oracle module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional oracle module, `modules/oracle`: the clock's face check (FF) and the door feed
(`scripts/crissa-oracle.py`), on MediaPipe Face Landmarker and, optionally, the AuraFace recognition
model (both Apache-2.0, fetched on first use). `modules/oracle/README.md` says how to run it. It carries
no model, no picture and nobody's face. A skeleton: the identity check is not yet proved.

Built from ref `e1641d97abdf532329e83f2f7d8e031138937daf` by `scripts/crissa-export.py`.
