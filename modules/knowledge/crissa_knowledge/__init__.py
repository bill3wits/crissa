"""The knowledge module (2026-11-01, the User: "ship a small vector db and memory module for crissa Wall standalone that
maybe gets replaced with plugin ... store all our Readmes and make them update when we do ... the firmware for camera,
filesystem for repo files and their local system as well after scan ... EVERYthing we run is local").

One local index under the state home (<state home>/knowledge/index.db): SQLite FTS5 always, plus CPU embeddings from
the one model in locks/embedding.json (fetched once at install, checked by sha256, loaded offline after). The schema,
the chunking and the query are krew's docs index's (its plugins/krew-docs/docs_index.py), so a krew that is installed
is read as one more index, not copied.

Sources (crissa_knowledge.sources), each with its own refresh:
  kit       the install's own files: README, docs, every module's README, the configs    at start and after an update
  release   our READMEs and docs from the public repos at the installed version's tag    daily: one GET of the tags
  camera    the camera's documentation and firmware notes, the vendor's public pages,
            and this camera's own report (what the grabber and the kernel say)           at Setup, then monthly
  files     the User's own folders, AFTER the scan they approve in Setup; nothing hidden,
            no secrets                                                                    on the schedule they chose
  memory    what she was asked to remember, the documents she was given, her days        every few minutes
  krew      with krew installed: its own index (the agent framework's docs, the skills,
            krew's docs and profiles) and its services list                                read live, never copied

Nothing leaves the machine but those fetches of public documentation (the release tags and files, the vendor's pages,
the model files at install), each through the egress switch (lib/crissa_egress). Off: CRISSA_KNOWLEDGE=0. On the
house the module is dark (is_house) unless CRISSA_KNOWLEDGE=1.
"""

import os as _os

# NOTHING PHONES OUT BY ITSELF (S45): onnxruntime's own uploader is told no, before this package or anything it imports loads the
# library. Only the User's CRISSA_LIBRARY_TELEMETRY=1 lets it report.
if _os.environ.get("CRISSA_LIBRARY_TELEMETRY", "0").strip() != "1":
    _os.environ["ORT_DISABLE_TELEMETRY"] = "1"

