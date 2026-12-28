# 019 — Reliable trip reads and connected app discovery

Status: In progress
Deployment: Pending
Acceptance: Pending
Approval: 2026-12-28 owner approval of tool reliability and app expansion

## Outcome

The review recorded a successful BopThere summary followed by invalid
find arguments. The review excludes argument values. At af975ab, forced
proposals after the summary with a blank or missing query failed across
seven selections. A title and the wildcard both succeeded. Avoid relying
on the model to infer an undocumented wildcard. Expand useful reads
through existing app operations. Never broaden a malformed lookup.

## Verification

One phase, 5 points. Delegation: subagent. Extend `connected.py` and
`test_tools.py` to cover trip questions and explicit listing, malformed
proposals and missing data. Check all seven selections, one member at a
time. Preserve disconnection, title scope, private IDs and partial lists.
Check the model-visible tool descriptions against the adapters.
Run the household and policy gates with `python3 scripts/verify.py --base af975ab`.
Rollback through per-operation settings. Do not change provider policy.

## Ledger

Plan: compare repeated and rejected reads, check existing tools before
adding new implementations, then exercise the exact public Chat entry point.
