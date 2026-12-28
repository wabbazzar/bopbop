# 020 — Recall verified app changes after a new conversation

Status: In progress
Deployment: Pending
Acceptance: Pending
Approval: 2026-12-28 owner approval for persistent reference memory

## Outcome

The prompt window cannot reliably identify a previous app change.
Use existing scoped receipts in `chat.operations` for explicit recall.
Preserve the 35-day ceiling and recheck current app state. Never add
private app values to ordinary Chat or public search.

## Verification

One phase, 5 points. Delegation: subagent. Implement explicit recall
across new Chat and model changes via the household dispatcher and
existing adapters. Check two accounts, deleted records, revoked grants,
expired receipts, drafts, unknown results and a changed mapping.
Use disposable app fixtures in `server/household/test_tools.py` and
`python3 scripts/verify.py --base af975ab`. Disable the affected app
operation to roll back. No automatic sharing or new content archive.

## Ledger

Plan: start with app-backed note and memo references. Test the retrieved
record against the authoritative app and leave unrelated context out.
