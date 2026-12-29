# 023 — Private library skills for household Chat

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-28 owner approved private skill integration and media priorities

## Outcome

At 4ff8554 household models cannot execute personal skills. Make
add-movie, add-show and add-book usable through typed Chat operations
independent of model. Only explicitly granted members with the matching
app enabled can use these operations. The owner approved a second
member on 2026-12-29 with access to requests and their own results
independent of personal activity feeds. Keep acquisition logic and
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

2026-12-28 · Phase 1 · builder: subagent (1 agent). Before the change
a direct add reached a model. The new Chat tests check each of seven
model selections through a disposable socket, malformed and negative
requests, cross-member denials, service settings, attachments and retries.
The combined test suite passed 130 household tests.

2026-12-28 · Phase 2 · builder: subagent (1 agent). The private worker
passed 189 offline tests covering media, catalog, socket and delivery
behavior. A cross-repository check connected Chat to the worker and
a stand-in delivery executable. Six jobs ran exactly once, with verified,
partial, search and unknown replies. Live media acquisitions, client
playback and conditional remote catalog updates remain untested.

2026-12-28 · Phase 3 · builder: inline (operator configuration and
verification). The full combined gate passed 409 core tests, 11 JS tests,
130 household tests, both browser engines, 54 PWA journeys and the
Terminal fixture. The optional live completion trial was skipped.
The final membership check was reformatted for lint. A fresh export
passed all 130 household tests and the six socket jobs again. Systemd
unit verification and a transient service preflight passed.

The household modules in 4e38f2c are active. The installed service
accepted only the granted member. With isolated account stores, seven
model selections and three kinds of status request per member yielded
21 allowed and 21 denied checks. The installed queue recorded zero
real jobs. Try “Check my movie download” or a search for a known title.

2026-12-29 · Household extension · builder: inline. Added explicit
multi-member grants to Chat and the private worker. A request-only
member can submit jobs without personal feeds. Existing app switches,
feed freshness and operation grants still apply. The queue scopes
status, retries and deduplication to the member. Offline checks passed
132 household tests, 11 JS tests and 190 private worker and delivery
tests. Two fixture members completed 12 searches and adds through the
socket with a simulated provider. All 12 cross-member lookups failed
as intended. No live acquisitions were used.

The web modules in 5d8083f are active. Chromium and WebKit passed.
Isolated account stores using the installed worker and live socket
passed 42 read-only Chat checks across two grants, seven model choices
and three job types. The worker denied an unlisted member. The live
queue remained empty. Owner acceptance is pending.
