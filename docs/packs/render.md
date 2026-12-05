# Crissa render module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional render module, `modules/render`: local generation on your own ComfyUI. The GPU mode
switch (`render` flags the card and starts Comfy, `normal` / `off` stop it), one still from a recipe and a
prompt, a written list of render orders, and what Comfy draws right now for the feed's stage.
`modules/render/README.md` says how to run it; `--configure --comfy-dir <folder>` names your Comfy, `--install`
makes its one-package env. With no NVIDIA GPU the module says so and every Render key stays greyed. It carries
no model, no workflow and no recipe.

Built from ref `91e3d200bdb38f141ca430a1dc76a7c222b44dd1` by `scripts/crissa-export.py`.
