#!/usr/bin/env python3
"""Write (or --check) the `permissions` block of every modules/tools/<id>/tool.json from ONE table, `office` DERIVED
(modules/tools/tool_gate.derive_office). Idempotent. A tool that changes what it can do changes its row here and runs this.
  python3 scripts/tools-manifest-permissions.py          write
  python3 scripts/tools-manifest-permissions.py --check  exit 1 if a manifest differs from the table"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "modules" / "tools"))
import tool_gate as G  # noqa: E402

# R reads_local, W writes_local, O calls_out, L calls_local_service, S shows, M spends; extras as keys
T = {
    "add_document": dict(R=1, W=1, O=1, L=0, S=0, M=0, opens_document=True, opens_when="path"),
    # the file skill (b29-file-skill): its OWN code keeps to the Share / the open matter folder / the outputs and wants the panel's face-checked yes in Office
    "append_to_file": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True),
    "board": dict(R=0, W=1, O=0, L=0, S=1, M=0, writes_confined=True),
    "make_folder": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True),
    "write_file": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True),
    "calculate": dict(R=0, W=0, O=0, L=0, S=0, M=0),
    "display": dict(R=0, W=0, O=1, L=1, S=1, M=0, office_args={"arg": "what", "values": ["page", "lookup"], "infer": {"url": "page", "query": "lookup"}}),
    "doc-to-deliverable": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "file-brief": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "fill_template": dict(R=1, W=1, O=0, L=0, S=0, M=0, writes_confined=True, opens_document=True),
    "light-board": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "list_documents": dict(R=1, W=0, O=0, L=0, S=0, M=0),
    "read_document": dict(R=1, W=0, O=0, L=0, S=0, M=0, opens_document=True),
    "read_source": dict(R=1, W=0, O=0, L=1, S=0, M=0),
    "recall": dict(R=1, W=0, O=0, L=1, S=0, M=0),
    "remember": dict(R=0, W=1, O=0, L=0, S=0, M=0),
    "render": dict(R=0, W=0, O=1, L=1, S=1, M=0),                 # ASSUMED outside: what the runner does with a brief was not read
    "review_deliverable": dict(R=1, W=1, O=0, L=1, S=1, M=0, writes_confined=True, opens_document=True),
    "self_tools": dict(R=0, W=0, O=0, L=0, S=0, M=0),
    "skill": dict(R=0, W=1, O=0, L=0, S=1, M=0, office_args={"arg": "action", "values": ["save", "delete"]}),
    "team": dict(R=0, W=1, O=1, L=1, S=0, M=0, office_args={"arg": "verb", "values": ["file"]}),
    "todo": dict(R=0, W=1, O=0, L=0, S=0, M=0, office_args={"arg": "verb", "values": ["add", "done"]}),
    "update-item": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "update_item": dict(R=0, W=1, O=1, L=1, S=0, M=0, office_args={"arg": "action", "values": ["update"]}),
    "wall_announce": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_ask": dict(R=0, W=0, O=1, L=1, S=0, M=0),               # ASSUMED outside: the connected agent may be a cloud brain
    "wall_comms": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_cue": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_home": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_keys": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_speak": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_state": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "wall_stop": dict(R=0, W=0, O=0, L=1, S=0, M=0),
    "web_read": dict(R=0, W=0, O=1, L=0, S=0, M=0),
    "web_read_deep": dict(R=0, W=0, O=1, L=1, S=0, M=0),
    "web_search": dict(R=0, W=0, O=1, L=1, S=0, M=0),
}


def block(row: dict) -> dict:
    p = {"reads_local": bool(row["R"]), "writes_local": bool(row["W"]), "calls_out": bool(row["O"]),
         "calls_local_service": bool(row["L"]), "shows": bool(row["S"]), "spends": bool(row["M"])}
    for k in ("writes_confined", "opens_document", "delegates"):
        if row.get(k):
            p[k] = True
    if row.get("opens_when"):
        p["opens_when"] = row["opens_when"]
    p["office"] = G.derive_office(p)
    if row.get("office_args"):
        p["office_args"] = row["office_args"]
    return p


def main(check: bool) -> int:
    bad = 0
    for tid, row in sorted(T.items()):
        f = ROOT / "modules" / "tools" / tid / "tool.json"
        if not f.is_file():
            print("MISSING manifest:", tid)
            bad += 1
            continue
        m = json.loads(f.read_text(encoding="utf-8"))
        want = block(row)
        if m.get("permissions") != want:
            bad += 1
            if check:
                print("differs:", tid)
            else:
                m["permissions"] = want
                f.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print("wrote:", tid, want["office"])
    seen = {p.parent.name for p in (ROOT / "modules" / "tools").glob("*/tool.json")}
    for tid in sorted(seen - set(T)):
        print("NOT IN THE TABLE:", tid)
        bad += 1
    return 1 if (bad and check) or (seen - set(T)) else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
