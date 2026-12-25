# 017 — Verification and release isolation

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-25 owner request for all six development recommendations

## Outcome

An agent can change Terminal without replacing a running build during
development. A regression in direct typing must be visible even if the
editable Draft still works. Separate implementation, rollout and test rides.

## Verification

1. Gate selection and ticket lifecycle (3 points). Reject ambiguous status,
   duplicate IDs, unapproved Ready work and premature completion.
2. Release isolation and monitoring (5 points). Exercise the committed
   browser bundle, failed cutover, rollback and drift. Verify the service.
3. Terminal journeys (3 points). Check default input, repeated replacements,
   direct typing after insertion, reconnects, attachments and navigation.
4. Model evaluation (3 points). Reject incompatible or incomplete traces
   and identify newly failing cases. Compare repeated local runs and a
   small private holdout. Keep real device acceptance separate.

## Ledger

The original direct-input regression test failed on the earlier bundle.
On the corrected release candidate the WebKit and Chromium fixture passed
including three reconnects without replay. The local model repeated 26/27
on the public file tasks. An exact identifier contained a nonbreaking
hyphen. The separate holdout pilot passed 4/4. No model default changed.
For the test ride, dictate directly on a phone, correct a word, insert once
and reconnect. Confirm the phrase appears once and ordinary typing resumes.

The private Terminal now runs the isolated local release c23ba06.
Its process directory and served files matched. The rollback target is
5c89018. Both include the direct-input tests. A failed keyboard resize
check blocked an intermediate candidate. Waiting for the actual full
viewport before simulating the keyboard fixed the test timing. The
independent 15-minute user timer passed its first check. Other services
kept their installations.

Shipyard skill links and gate configuration were checked locally.
The read-only GitHub workflow runs on approval and weekly once published.
Hosted execution remains unverified. The unattended Shipyard writer is
disabled because its failure path can push unfinished work. Owner
acceptance and the physical phone check remain pending.
