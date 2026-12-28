# 021 — Surface meaningful changes in personal briefs

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-28 owner approval for event-driven assistance

## Outcome

Morning and evening briefs should call out changes since the prior
edition. Use the existing bounded inputs and member-specific changes.
Keep the two editions as the only proactive surfaces. No polling an LLM,
automatic writes to apps, external notifications or model switches.

## Verification

One phase, 5 points. Delegation: subagent. Use the existing `daily.py`
and `transcript.py` brief path. Verify duplicate delivery, rescheduling,
cancellation, revocation, missing sources, owner separation and deletion.
Roll back to the previous brief generator without replaying events.
Run `python3 scripts/verify.py --base af975ab` including household tests.

## Ledger

Plan: compare bounded calendar revisions across editions, verify the
latest records, and use task telemetry to identify avoidable calls.

2026-12-28 · Phase 1 · builder: subagent (1 agent). A timer fixture
initially missed a moved event. All eight calendar tests in
`server/household/test_brief_changes.py` passed after implementation.
The comparison runs in the existing archive transaction. Two editions
within two days suffice. The identity projection requires updating both
Google and web workers. Try a morning and an evening brief around
a calendar change. Missing events are reported without assuming a cause.

c1f3ff6 shipped in 3539d71. Both linked calendar reads recorded a
baseline in disposable Chat stores against the installed workers. The
scheduled service remains enabled. Natural changes across two real
editions and owner acceptance remain separate checks.
