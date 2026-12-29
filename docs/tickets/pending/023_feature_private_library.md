# 023 — Private library skills for household Chat

Status: In progress
Deployment: Pending
Acceptance: Pending
Approval: 2026-12-28 owner approved private skill integration and media priorities

## Outcome

At 4ff8554 household models cannot execute personal skills. Make
add-movie, add-show and add-book usable through typed Chat operations
independent of model. Only explicitly granted members with the matching
connected app can use these operations. Keep acquisition logic and
operator configuration in the private workspace. No shell, secrets or
private scripts in the public client. Preserve existing files.

## Verification

1. Member-scoped Chat dispatch (5 points). Delegation: subagent.
   Test explicit adds, safe searches, job status, missing details, denied
   members, disabled apps, model proposals, repeated requests and all
   seven model choices in isolated household tests.
2. Private queue and protected delivery (5 points). Delegation: subagent.
   Validate typed arguments in the private worker. Verify serialization,
   interrupted jobs, deduplication, no overwrite, error redaction and
   successful delivery evidence using disposable pipeline fixtures.
3. Activate the socket and grant only after the gates (3 points).
   Check the installation with read-only probes. Disable the grant and
   socket for rollback. Never acquire real content as a test.

Run the repository checks against 4ff8554. No changes to Terminal,
model plans, the public search route or GitHub review requirements.

## Ledger

The household worker already isolates the selected harness and guards
app calls. Keep long-running jobs separate from the HTTP request and
distinguish accepted work from verified availability.
