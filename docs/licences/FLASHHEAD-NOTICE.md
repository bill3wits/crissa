# The drawn head (FlashHead): what is carried and fetched, and under which licence

Carried for the GPU mouth tier (K5, 2026-11-25). Only the high-quality route (Pro + the Wan 2.1 VAE) is used; the fast
variant's files (Model_Lite, VAE_LTX, Open-RAIL-M) and its LTX code are never carried or fetched.

| part | where | licence |
|---|---|---|
| SoulX-FlashHead code (`flash_head/`, without `ltx_video/`), commit 9bc03de0 | carried: third_party/soulx-flashhead (its LICENSE) | Apache-2.0 |
| FlashHead-1.3B Pro weights, rev 74d81686 | fetched by scripts/flashhead-weights.py (sha256 checked) | Apache-2.0 (model card, component 1) |
| Wan 2.1 VAE (VAE_Wan) | fetched, sha256 checked | Apache-2.0 (component 2) |
| wav2vec2-base-960h, rev 22aad52d | fetched, sha256 checked | Apache-2.0 |
| TAEHV small decoder: taehv.py (commit 011dfc21) and taew2_1.pth (commit 1a88a7dc) | code carried: third_party/taehv (its LICENSE); weights fetched, sha256 checked | MIT, Copyright (c) 2025 Ollin Boer Bohan |
| torch, torchao, triton and the rest of the service's environment | built from the lock config/flashhead-locks/ (never copied) | each package's own (BSD-style and similar; listed in the lock) |

The model card's header says `license: other` because the upstream archive mixes Apache-2.0 and Open-RAIL-M parts; its
own text: "If you only use Pro variant (VAE_WAN), the whole workflow is under Apache-2.0". The authors ask for a citation
(arXiv 2602.07449): a courtesy, not a term. Provenance with every pin: third_party/PROVENANCE-flashhead.json,
config/flashhead-weights.json.
