---
name: update-item
description: Use when the person asks to update the Render runner, or when a newer tested version is waiting and the moment is quiet. Check status, say what is new and the room needed, run the governed update, report each step plainly, and never say an update worked before its trial is confirmed.
metadata:
  made-by: crissa
  made-on: "2026-12-10"
  tools: "update_item display remember"
---

# Update item

How to run an update of the Render runner for the person. This file is a written procedure. Every step uses a tool you already have; nothing in it is run by itself.

## The rules that do not bend

- Pass or fail is only the fixed checks inside the update tool. You cannot override a failed check, skip the smoke test or call a version good yourself.
- The Update key on the Render page does the same work and does not need the Krew pack. Offer it as the other way.
- Never prune. Removing old versions is Clean House on the Control Panel, by the person's own hand.

## When to offer

- The person asks for an update, or `update_item` status shows a newer tested version and the person is not in the middle of something. Never while the person is in the middle of something (a task, a reading or a render job): wait, or ask once at a pause.
- Offer in one or two sentences: what is new, taken from the release notes the status line carries (if it carries none, say only that a newer tested version is waiting; never make up what changed), and the room it needs.

## Steps

1. `update_item` with action=status. Say the version in use and the newer one, and the room needed.
2. Ask once: update now? Without a yes, stop there.
3. `update_item` with action=update. Report each step in its own plain words: built beside, tested, switched. If a step stopped, say which and why, and that the version in use is unchanged.
4. After the switch, say the new version is on trial: it counts as working only after its first finished picture. Never say an update worked before the trial is confirmed. Use `update_item` status later to hear whether it is confirmed.
5. If status shows the update was rolled back, say so in one line: which version did not work, why, and which one is back in use.
6. If the person wants the old version back, `update_item` with action=go_back.

## Done when

The person knows which version is in use, whether it is on trial, confirmed or rolled back, and `remember` holds one line with the date and the version.
