#!/usr/bin/env python3
"""Read-only: list every tool name this install offers that has NO permissions declaration, and what CRISSA_TOOL_GATE=enforce would do to it in Office.
Run it before arming the gate. Exit 1 if any name is undeclared, 0 if none. No outcall, no write.
  python3 scripts/tools-gate-undeclared.py            names = every manifest name + the tools the bridge offers with THIS environment
  python3 scripts/tools-gate-undeclared.py --names a,b,c   check these names (plus nothing else)
A name is declared by its manifest (modules/tools/<id>/tool.json, <state home>/tools.d) or, for a local / added tool, by `tool_permissions` in
<state home>/tools/settings.json (the block's shape is the manifest's; `office` is derived, never typed)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "modules" / "tools"))
import tool_gate as G  # noqa: E402


def state_home() -> Path:
    if os.environ.get("CRISSA_HOME"):
        return Path(os.environ["CRISSA_HOME"])
    try:
        sys.path.insert(0, str(ROOT / "modules" / "ear"))
        from crissa_bridge.home import HOME  # noqa: E402
        return Path(HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def offered_names(perms: dict) -> list:
    names = set(perms)
    try:
        sys.path.insert(0, str(ROOT / "modules" / "ear"))
        from crissa_bridge import display_call
        for t in display_call.tools() or []:
            n = ((t or {}).get("function") or {}).get("name")
            if isinstance(n, str):
                names.add(n)
    except Exception as e:  # noqa: BLE001
        print("(the bridge's tool list could not be read here: %s; manifest names only)" % type(e).__name__, file=sys.stderr)
    return sorted(names)


def main(argv) -> int:
    home = state_home()
    perms = G.merge_local(G.load_manifests([ROOT / "modules" / "tools", home / "tools.d"]), G.read_local(home))
    if "--names" in argv:
        names = sorted({n.strip() for n in argv[argv.index("--names") + 1].split(",") if n.strip()})
    else:
        names = offered_names(perms)
    bad = [n for n in names if not isinstance(perms.get(n), dict)]
    for n in bad:
        print("%s: undeclared; under enforce in Office it is REFUSED (not offered, not run), a document open or not. Declare it under "
              "tool_permissions in %s" % (n, G.local_settings_path(home)))
    print("%d offered, %d undeclared" % (len(names), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
