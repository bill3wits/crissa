"""Crissa voice module: speech-to-text for the Wall (cut from the house's rail-stt, 2026-10-01)."""

import os as _os

# NOTHING PHONES OUT BY ITSELF (S45): onnxruntime's own uploader is told no, before this package or anything it imports loads the
# library. Only the User's CRISSA_LIBRARY_TELEMETRY=1 lets it report.
if _os.environ.get("CRISSA_LIBRARY_TELEMETRY", "0").strip() != "1":
    _os.environ["ORT_DISABLE_TELEMETRY"] = "1"

