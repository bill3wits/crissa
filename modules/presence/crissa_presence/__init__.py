"""Room presence rail — schema + service. No Crissa imports."""

import os as _os

# NOTHING PHONES OUT BY ITSELF (S45): onnxruntime's own uploader is told no, before this package or anything it imports loads the
# library. Only the User's CRISSA_LIBRARY_TELEMETRY=1 lets it report.
if _os.environ.get("CRISSA_LIBRARY_TELEMETRY", "0").strip() != "1":
    _os.environ["ORT_DISABLE_TELEMETRY"] = "1"

__version__ = "0.0.1"
SCHEMA = "room_presence/v1"

# THE CAMERA SWITCH (2026-10-10): with the camera off (CRISSA_NO_CAMERA=1, the launcher's --no-camera, or
# RAIL_PRESENCE_CAMERA=off) no request from any process that loads this package reaches a camera address. The
# explicit no-ops (camera.py's "off" mode, the service's door aim and grabber posts) answer first; this is the
# backstop for the rest of the copied rail. With a camera on, nothing is wrapped.
from . import ports as _ports  # noqa: E402

_ports.guard_camera()
