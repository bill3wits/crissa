# Crissa id module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional id module, `modules/id`: Init, the first-boot routine the Wall walks (the house's 13 steps,
`config/init-sequence.json`, served by the player on `/v1/init` with `CRISSA_INIT=1`; Init v2 behind
`HOUSE_INIT_V2`), and enrolment: the `house-enroll` CLI, the Register routine, face capture and the voice session,
the coach page (`modules/id/README.md`). Faces are MediaPipe Face Landmarker + AuraFace (both Apache-2.0, the
oracle module's files), voices WeSpeaker on the CPU; the install builds its own env from a hash lock. The identity
store is minted empty under `~/.crissa/identity`. It carries no model, no picture, no record and nobody's face or voice.

Built from ref `e1641d97abdf532329e83f2f7d8e031138937daf` by `scripts/crissa-export.py`.
