---
name: file-brief
description: Use when he asks for a brief, a summary or the key terms of a document in his files, such as a lease, a contract or a report. Find it, read it, show a one-page brief, and keep one memory line.
metadata:
  made-by: crissa
  made-on: "2026-12-04"
  tools: "recall read_source display remember"
---

# File brief

A short brief of one document he already keeps in his files, built only from what the document says.
This file is a written procedure. Every step uses a tool you already have; nothing in it is run by itself.

## When to use

- He asks for a brief, a summary, the key terms or "what does it say" about a named document.
- He means a document in his files or one you were given, not a web page.

## Steps

At most two tool rounds, then your answer.

1. Say one short spoken line that you are looking for it. Never read these steps aloud.
2. Round one: if he names the file (for example "the sample lease", "the Harbor Street lease"), call `recall` once with its name AND the words a brief needs (for a lease: "lease rent term notice landlord"), so the passage of the file comes back and not the folder's listing; the ref it prints for a file (not a `folder:` ref) is what you read. Then in the SAME round call `read_source` with that ref when you already have it. Never read a `folder:` ref and never call `web_read`.
3. Round two (only if the passage was cut off): `read_source` on the same ref, part 1.
4. Then answer. Your FIRST sentence is spoken and the rest goes on his screen, so the first sentence must hold the most important fact itself (for a lease: the rent and the term), never a repeat of the lead-in such as "looking it up". After it add the two or three facts he most needs in one or two sentences and name the file (the parties, the money, the dates, the notice and renewal terms, whatever he must do; use only what the file says, "not stated" otherwise). Never end a turn on the lead-in alone.
5. `display` a brief only if he asks for it on the screen. `remember` a line only if he asks you to.

## Done when

He has heard the key facts with the file's name, in no more than two tool rounds.
