#!/usr/bin/env python3
"""Write (or --check) the `permissions` block of every modules/tools/<id>/tool.json from ONE table, `office` and
`export_face` DERIVED (modules/tools/tool_gate.derive_office / derive_export_face; b30 12-17 the fresh face for exports). Idempotent. A tool that changes what it can do changes its row here and runs this.
  python3 scripts/tools-manifest-permissions.py          write
  python3 scripts/tools-manifest-permissions.py --check  exit 1 if a manifest differs from the table"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "modules" / "tools"))
import tool_gate as G  # noqa: E402

# R reads_local, W writes_local, O calls_out, L calls_local_service, S shows, M spends; extras as keys
# b30 12-17: sends_file = the call sends a file or document off this machine (rule 2: always a fresh face; no tool yet);
# export_face_args = like office_args, for that check only
T = {
    "add_document": dict(R=1, W=1, O=1, L=0, S=0, M=0, opens_document=True, opens_when="path"),
    # the file skill (b29-file-skill): its OWN code keeps to the Share / the open matter folder / the outputs and wants the panel's face-checked yes in Office
    "append_to_file": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True, sends_file=True, export_where="outside_outputs"),   # b30 12-18: a write OUTSIDE outputs/ is an export and needs a fresh face
    "ask_helpers": dict(R=1, W=0, O=0, L=1, S=0, M=0, opens_document=True),    # b30 T3/T4: helpers read on this machine's brain only
    # b30 T5/T6 (declared in T9): the job queue writes only its own records under the state home; a job's steps carry their own rules
    "start_background_job": dict(R=0, W=1, O=0, L=1, S=1, M=0, writes_confined=True),
    "job_status": dict(R=0, W=0, O=0, L=0, S=0, M=0),
    "cancel_job": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True),
    "approve_deliverable": dict(R=1, W=1, O=0, L=0, S=0, M=0, writes_confined=True, opens_document=True, approves_for_person=True),   # b31 12-25 (S22 B): the call IS a person's approval; its manifest says so (CRISSA_APPROVAL_NAMES_RISK)
    "blackboard": dict(R=0, W=1, O=0, L=1, S=1, M=0, writes_confined=True, sends_file=True, export_face_args={"arg": "action", "values": ["export_deck"]}),   # b30 12-18: only a deck export needs the fresh face
    "board": dict(R=0, W=1, O=0, L=0, S=1, M=0, writes_confined=True),
    "mail": dict(R=0, W=1, O=1, L=0, S=0, M=0),                  # b31 slice 1: IMAP/SMTP over TLS to the User's own mail host; writes only its call log
    "mail_send": dict(R=0, W=1, O=1, L=0, S=0, M=0, sends_file=True),   # b30 12-23: a send is its own tool; ALWAYS a fresh face (sends_file), plus the User's key per draft
    "make_folder": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True),
    "write_file": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True, sends_file=True, export_where="outside_outputs"),   # b30 12-18: as append_to_file
    "calculate": dict(R=0, W=0, O=0, L=0, S=0, M=0),
    "display": dict(R=0, W=0, O=1, L=1, S=1, M=0, office_args={"arg": "what", "values": ["page", "lookup", "artifact"], "infer": {"html": "artifact", "url": "page", "query": "lookup"}}),   # b30 12-18: an artifact page is its own value (its scripts are off, and paused in Office with a document)
    "creative": dict(R=0, W=0, O=0, L=1, S=1, M=0),                                  # files a creative brief on the Render page's inbox; nothing is drawn until the User uses it there
    "project": dict(R=1, W=1, O=0, L=0, S=1, M=0, writes_confined=True),             # the project folders (PLAN.md, notes) inside the Share; shows the current project on the work page
    "desk": dict(R=1, W=1, O=0, L=1, S=1, M=0, writes_confined=True, lock_on_read="own_text"),   # b31 12-24: only `show` hands text over and it records the page itself (desk_round._page_is_a_document); a call that does, stops, keeps or sets the night starts no lock, else Office refused its own do; reads the tray, writes briefs / drafts / the page in its own Desk folder; the brain on loopback; outbound paused for the pass; S: its steps and its page go on the work page (b31 12-24)
    "desk-round": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "doc-to-deliverable": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "file-brief": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "mail-round": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),         # b30 12-23: a written routine; the mail tools it names ask for themselves
    "fill_template": dict(R=1, W=1, O=0, L=0, S=0, M=0, writes_confined=True, opens_document=True),
    "impress_drive": dict(R=1, W=1, O=0, L=1, S=1, M=0, writes_confined=True),            # b30 G3 (CRISSA_DESKTOP_CONTROL, dark): Choice B Office-allowed, outputs/ confined, loopback UNO only
    "make_practice_deal": dict(R=0, W=1, O=0, L=0, S=0, M=0, writes_confined=True),     # b30: Home only by its own check
    "light-board": dict(R=0, W=0, O=0, L=0, S=0, M=0, delegates=True),
    "list_documents": dict(R=1, W=0, O=0, L=0, S=0, M=0, lock_on_read="never"),     # names only: the 12-13 ruling, 'list_documents alone opens nothing'
    "look": dict(R=1, W=0, O=0, L=1, S=0, M=0, lock_on_read="own_text", senses_room=True),   # b31 12-27: one still frame from the camera service; paused in Office with a document open; a held-up paper read by OCR is local text (fix 3)
    "read_document": dict(R=1, W=0, O=0, L=0, S=0, M=0, opens_document=True),
    # b31: the tool itself starts the Office lock when its result carries the User's own text (own_tools.own_source); the kit's own pages start nothing
    "read_source": dict(R=1, W=0, O=0, L=1, S=0, M=0, lock_on_read="own_text"),
    "recall": dict(R=1, W=0, O=0, L=1, S=0, M=0, lock_on_read="own_text"),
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
    for k in ("writes_confined", "opens_document", "delegates", "sends_file", "approves_for_person", "senses_room"):
        if row.get(k):
            p[k] = True
    if row.get("export_where"):
        p["export_where"] = row["export_where"]
    if row.get("opens_when"):
        p["opens_when"] = row["opens_when"]
    if row.get("lock_on_read"):
        p["lock_on_read"] = row["lock_on_read"]
    p["office"] = G.derive_office(p)
    if row.get("office_args"):
        p["office_args"] = row["office_args"]
    p["export_face"] = G.derive_export_face(p)
    if row.get("export_face_args"):
        p["export_face_args"] = row["export_face_args"]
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
