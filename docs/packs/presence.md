# Crissa presence module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional presence module, `modules/presence`: the house's presence rail, extracted whole
(`modules/presence/README.md`): who is in the room (`scripts/crissa-presence.py`: /v1/presence, the visit lamp,
Secure and Guest, the door watch, visitors, Register's camera token, the room sweep), the room camera's one owner
(`scripts/crissa-camera.py`: snapshot, mjpeg, ring buffer, PTZ) and the registration panel (`scripts/crissa-enroll.py`).
Faces are MediaPipe Face Landmarker + AuraFace (both Apache-2.0), fetched on first use; the install builds its own
env from a hash lock. It carries no model, no picture, no record and nobody's face.

Built from ref `e1641d97abdf532329e83f2f7d8e031138937daf` by `scripts/crissa-export.py`.
