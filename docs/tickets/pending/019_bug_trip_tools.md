# 019 — Reliable trip reads and connected app discovery

Status: Verified
Deployment: Deployed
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

2026-12-28 · Phase 1 · builder: subagent (1 agent per read family).
The BopThere regression failed at af975ab across seven model selections
with a forced malformed proposal. A missing title now requests clarification.
The named lookup excludes unrelated trips. A separate live model-only
comparison using synthetic trips succeeded for Gemma, Claude, Codex and
Llama. Local Qwen, local GPT-OSS and hosted GPT-OSS did not call a tool.
The public Chat comparison originally interpreted “the longer trip” as
a name. Chat now compares inclusive dates locally across all seven
selections. No provider policy changed.

The [app audit](../../research/household-connections.md#follow-up-inventory-2026-12-28)
identifies the remaining opportunities. Added creator-scoped recent,
pinned and tag views and Quizly activity through the original apps.
The four Memos and four Quizly tests failed first and passed after.
The real MCP and study digest ran against disposable data. The operation
review separates blank, missing or unexpected fields and invalid values.
Try “When is my next trip?”, “Show my pinned memos” and “What's my Quizly streak?”

8f34f71 and 3539d71 shipped with the household service at 3539d71.
All 118 household tests passed on the packaged code. Both account
configurations passed the synthetic trip comparison through the installed
Chat route with all seven model choices and inference blocked. Read-only
checks with temporary Chat stores returned empty results for live trip
lookups and a bounded partial Memos page. No live app writes occurred.
