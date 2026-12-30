"""rail-stt — standalone speech-to-text. No fleet / Crissa imports."""

import os as _os

# NOTHING PHONES OUT BY ITSELF (S45): onnxruntime's own uploader is told no, before this package or anything it imports loads the
# library. Only the User's CRISSA_LIBRARY_TELEMETRY=1 lets it report.
if _os.environ.get("CRISSA_LIBRARY_TELEMETRY", "0").strip() != "1":
    _os.environ["ORT_DISABLE_TELEMETRY"] = "1"

__version__ = "0.1.0"

from .pipeline import Transcriber, Transcript

__all__ = ["Transcriber", "Transcript", "__version__"]
