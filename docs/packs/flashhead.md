# Crissa drawn head module (GPU) pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional drawn head for an NVIDIA GPU with room (the GPU mouth tier): FlashHead draws her face from one still
of her own library and her voice while she speaks; her stored tiles remain the floor on every other machine. Init picks the
tier and installs it (`lib/crissa_flashhead_install.py`): its environment is built from a pinned lock
(`config/flashhead-locks/`, `scripts/flashhead-env-setup.py`; uv), its weights are fetched from pinned revisions and checked
by sha256 (`config/flashhead-weights.json`, `scripts/flashhead-weights.py`: FlashHead-1.3B Pro, the Wan 2.1 VAE,
wav2vec2-base-960h, TAEHV; about 7 GB), then one chunk is timed on this card. The service is
`scripts/flashhead-service.py`, loopback only. The carried upstream code keeps its own licences
(`third_party/soulx-flashhead`, Apache-2.0, without its fast variant's LTX code; `third_party/taehv`, MIT;
`docs/licences/FLASHHEAD-NOTICE.md`). It carries no weights, no picture and no library: a library brings its own
`flashhead.json`.

Built from ref `4c092984ccb341983d3204be5ecdf7d5de52e611` by `scripts/crissa-export.py`.
