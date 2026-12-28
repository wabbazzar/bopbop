# 021 — Surface meaningful changes in personal briefs

Status: In progress
Deployment: Pending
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
