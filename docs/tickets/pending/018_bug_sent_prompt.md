# 018 — Keep sent messages out of the next prompt

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-28 owner request to fix desktop Chat first

## Outcome

At af975ab the desktop browser sent one message with Enter. Replacing
the saved response with JSON HTTP 502 left the same text in Message.
Reload showed one committed turn. A reset after save performed one
history check and left Message empty. Enter and click on ordinary
success each sent once. The failure is in the household client's
`deliver` and `send` catch paths. They can skip recovery for a JSON
error and restore the submission even after a conflict refresh.
The existing disconnect test expected automatic restoration.

## Verification

One phase, 3 points. Delegation: subagent. In `src/household/+page.svelte`
check the original turn ID on ambiguous failures, keep recovery explicit
for unconfirmed drafts and preserve later edits. Never replay a send.
Cover error after save, stale revision, lost request and later typing
through the built app in `tests/household.mjs`. Use desktop Chromium,
WebKit, phone layouts and adjacent controls. Keep attachments private.
Run `python3 scripts/verify.py --base af975ab` including the shared tests.
The previous bundle and worker are the rollback pair.

## Ledger

Plan: reproduce before editing, prove committed and unconfirmed outcomes
separately, then check the staged release. Owner device testing is separate.

2026-12-28 · Phase 1 · builder: subagent (1 agent). At af975ab Chromium
received a JSON 502 after one saved POST and repopulated Message. The
same probe now performs one turn check and leaves the prompt empty.
Chromium and WebKit verified confirmed delivery, unconfirmed recovery,
attachments and later typing. The isolated verification command exited
zero with 401 core passes, one opt-in Ollama skip, 11 JS tests, 94 household
tests, 54 PWA journeys and the Terminal fixture. To try it, send with
Enter and immediately type the next message. Only the new text should stay.

The fresh build from 8af458d passed the household browser fixture.
After activation, the public HTML, Chat module and service worker
matched the tested bundle. An anonymous profile request returned 401.
