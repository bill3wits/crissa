"""THE ONE DOOR FROM CRISSA'S CORE TO KREW (build 30, D1; his 12-14 'her own skills and subs', 'her to her comms').

Crissa's own work needs no Krew: her helpers, her judge and her background jobs run inside her own bridge on her own
brain (b30 T3-T6). Krew stays an OPTIONAL pack: a team with its own brain. Every fact the core knows about Krew lives HERE and
nowhere else in the core, so the edge between them is one small file: Krew's brain unit, its port, the setting that names its model
and the drop-in the Control Panel writes it to. A test (tests/test_krew_door_20261216.py) refuses any other shipped core file that
spells them. Nothing here starts, calls or reads anything: names only.

The unit name is built from a template + instance (a whole name reads as an address to the word gate)."""
from __future__ import annotations

ENGINE_TEMPLATE = "krew-engine@%s.service"       # Krew's brain units (one per Krew brain)
CREW_INSTANCE = "crew"
UNIT = ENGINE_TEMPLATE % CREW_INSTANCE           # the Krew team brain the Krew button / pack brain / model card use
UNITS_GLOB = ENGINE_TEMPLATE.split("%s")[0] + "*"   # every Krew brain unit (never started by Crissa's own keys)
# Krew's team brain answers here (OpenAI-style /v1); Krew's own engine port, not one of the kit's (lib/crissa_ports has no row)
PORT = 8005
ENDPOINT = "http://127.0.0.1:%d/v1" % PORT
MODEL_ENV = "CREW_MODEL"                         # the line in its drop-in that names the model it serves
DROPIN_DIR = UNIT + ".d"
DROPIN_NAME = "60-brain.conf"


def endpoint(port: "int | None" = None) -> str:
    return "http://127.0.0.1:%d/v1" % int(port or PORT)
