# Crissa ear module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional ear module, `modules/ear`: the house's ear, whole (`modules/ear/README.md`). Who is
speaking, what they said, whether it was for her, and her reply: `scripts/crissa-stt.py` (the microphone's turns
with a speaker stamp: VAD, the onset hold, voice identity against the voice bank, the owner's floor, the media gate,
`/v1/turns`, `/stt`, `/v1/mic`, `/health`) and `scripts/crissa-bridge.py` (a turn becomes a question to the
connected agent: the wake grammar, the hear gate, voice-ID authorize, a guest's plain reply, her own voice coming
back, the thinking file the Wall's pulse reads, `/health`). The install builds its own env from a hash lock; the
speech-to-text model is the voice module's (`crissa-asr.py`). It carries no voice bank, no recording and nobody's voice.

Built from ref `e1641d97abdf532329e83f2f7d8e031138937daf` by `scripts/crissa-export.py`.
