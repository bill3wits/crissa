"""The drawn head's own health answer, read for the menu (12-20). One short GET on the kit's port table; any failure is None.
Callers run it off the paint thread (the glass menu on a worker thread, the browser route with a short timeout and a keep)."""
from __future__ import annotations

import json
import urllib.request


def read(env=None, timeout: float = 1.5):
    """The /health dict of the drawn head, or None."""
    try:
        import crissa_ports
        with urllib.request.urlopen(crissa_ports.url("flashhead", env).rstrip("/") + "/health", timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001  no answer = no mark
        return None


def size_now(health):
    """The size drawn now ("size_now") as an int, or None."""
    try:
        v = health.get("size_now") if isinstance(health, dict) else None
        return int(v) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None
