"""The brain hop for an add-on pack's own work: when the kit's stack starts it, and with what (build 28, R5).

scripts/face-first-forwarder.py listens on the kit's `forwarder` port, forwards to Ops, and holds a request only while Crissa is on the
air and the Priority setting says Speech (lib/face_first_gate.py reads that setting at every request); on Tasks it is a plain
pass-through; it fails open. It is for the pack's work ONLY: Crissa's own turns use her connection file in the state home, which this
module never reads or writes, and they never go through it.

wanted(home) is True only while an add-on pack is installed whose own installed profile configs name the forwarder's address
(CRISSA_FORWARDER=0 keeps it off). No pack is named here. child(...) is the launcher's child row, the same shape as every other
small service's (scripts/crissa.py kids); the launcher starts and stops it with the stack. Nothing here starts anything itself.
"""
from __future__ import annotations

import os
from pathlib import Path

NAME = "forwarder"
SCRIPT = "face-first-forwarder.py"
_OFF = ("0", "off", "false", "no")


def switch_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FORWARDER", "1")).strip().lower() not in _OFF


def upstream(env=None) -> str:
    """Ops, as the kit's own local brain url names it, without the /v1 (the forwarder passes request paths through)."""
    try:
        import crissa_agent  # noqa: PLC0415
        url = str(crissa_agent.KINDS["local"]["url"])
    except Exception:  # noqa: BLE001
        return ""
    return url[:-3] if url.endswith("/v1") else url.rstrip("/")


def wanted(home=None, env=None, installed=None, ports=None) -> bool:
    """True when an add-on pack is installed and its installed configs carry the forwarder's address."""
    try:
        if not switch_on(env):
            return False
        import crissa_brain_state as bs  # noqa: PLC0415
        import crissa_plugins  # noqa: PLC0415
        import crissa_ports  # noqa: PLC0415
        if home is None:
            import crissa_home  # noqa: PLC0415
            home = crissa_home.HOME
        rows = crissa_plugins.installed(home) if installed is None else installed
        if not rows:
            return False
        port = int((ports or {}).get(NAME) or crissa_ports.port(NAME, env if env is not None else None))
        root = bs.pack_root(home, env)
        return bool(root) and (bs.uses_address(root, "127.0.0.1:%d" % port) or bs.uses_address(root, "localhost:%d" % port))
    except Exception:  # noqa: BLE001
        return False


def child(py, root, ports: dict, common: dict, home=None, env=None, installed=None):
    """The launcher's child row for the forwarder, or None when no pack that uses it is installed."""
    up = upstream(env)
    script = Path(root) / "scripts" / SCRIPT
    if not up or not script.is_file() or not wanted(home, env, installed, ports):
        return None
    return {"name": NAME, "port": ports[NAME],
            "argv": [str(py), str(script), "--port", str(ports[NAME]), "--upstream", up, "--lane-all-other"],
            "env": dict(common, HOUSE_FACE_FIRST_FORWARDER="1", HOUSE_FACE_FIRST="1")}
