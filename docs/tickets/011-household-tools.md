# 011 — Shared household tools and execution telemetry

## Shared dispatcher deployed

The [dispatcher](../pwa.md#household-tool-pilot) enforces member
scope, versioned arguments, explicit intent, retry handling and verified
receipts. All seven [installed model routes](../research/household-connections.md#pilot-results)
completed a synthetic two-step comparison. The [follow-up check](../research/household-connections.md#removing-an-unnecessary-model-call)
reduced the explanation to one read and one inference request. Direct
comparison bypasses inference. Reads were checked for each linked account before enabling
explicit actions. OpenRouter and app advice include measured cost when
reported. Plan prices are unknown. Failure injection and write retries
used isolated fixtures. All seven selections passed a denial matrix for
twelve private app connections and a malicious command embedded in a
workout. New operations require a trusted adapter.

## User outcome

“Compare my last two workouts” returns a comparison grounded in two
sessions, a specific limitation or a request for missing information.
“How many days have I trained?” can still return immediately. The
[baseline](../research/household-connections.md) explains why both can
receive the same answer on the legacy route.

## Work in order

1. Implement the [contract](../personal-assistant.md#proposed-first-version-of-the-contract)
   with fixture apps. Discover trusted connections by stable app ID,
   list authorized capabilities and load the current schema and help on
   demand. Refresh compatible changes. Reject incompatible ones with a
   useful reason. Derive Chat help and model instructions from the same
   declarations. Keep existing CLI tools and the private gateway separate.
2. Make the server responsible for identity, input and output validation,
   authorization, deadlines, approval, retry keys and verified receipts.
   Recheck on every call. Persist write intent before dispatch. Separate
   a recovered Chat request from a retried app operation. Prove this with a
   disposable write adapter before enabling any real changes.
3. In the same change as first dispatch, extend household review metrics.
   Link calls by an opaque task ID. Record app, operation, schema version,
   route, model, duration, size, retries, clarification, correction, outcome
   and verification. Capture usage and cost where available. Mark unknown
   values explicitly. Keep the personal activity log separate. Use existing
   review expiry for initial measurements. Test cleanup and aggregation.
4. Route only fully answerable questions to direct rules. On a miss,
   support a bounded sequence of proposals and results through the existing
   inference workers. Extend local and cloud validation together. Track
   repeated calls, time and context limits. Stop on a loop, cancellation,
   exhausted budget or decision. Preserve the last verified result.
5. Start with the workout comparison fixture and one simple count. Switch
   each migrated operation independently. An unsupported request must
   explain the gap. Never retry a failed write through the old route.

## Acceptance

- Two members request the same record ID. Each gets only their own data.
  A disabled connection, a changed account, stale schema, malformed input,
  unexpected authority field or instruction embedded in evidence cannot
  trigger a call beyond the user's authority. A disconnect during a turn
  blocks subsequent disclosure. Check cached results and old approvals.
- Two fixture sessions contain several rows each. The comparison cites the
  correct dates and change. Test a partial page, one session, no sessions
  and unknown units. The count uses no inference. A summary alone cannot
  pass the comparison. Unsupported and incomplete outcomes stay distinct.
- An explicit personal append succeeds once. A preview saves nothing.
  Destruction, spending and unsolicited sending require approval. Exercise
  approval substitution, duplicate delivery, timeouts before and after
  commit, process restart and retry. The member can inspect what happened.
- On a private result turn, exclude unrelated data and disable public
  search. A later public query cannot inherit private results. Keep plan
  logins separate from OpenRouter. Block unverified retention routes and
  silent provider changes. Keep the selected Chat model and visible thread.
- Run synthetic direct, multi-step, denied, ambiguous, unavailable, retry
  and malicious-content cases on every enabled selection. Capture outbound
  requests in fixtures. Separately run live inference against disposable
  apps and synthetic records. Report model, route, expected versus observed
  operation, verified result, latency, calls, cost and skips. A wrong member
  or unauthorized effect blocks rollout. Recheck images, search, history
  and current brief recall with the [household checks](../pwa.md#household-app).
- One successful task after three calls and a correction counts once with
  the extra work visible. A failed lookup with HTTP 200 counts as a failure
  to answer. Verify that raw questions, app values, prompts, URLs, tokens,
  personal identifiers and record IDs never enter routine metrics.

## Release and rollback

Compare on fixtures first. On a controlled read-only rollout compare
answers and latency against the baseline. Enable the new path per operation
only after its acceptance checks pass. Switching it off restores legacy
reads and keeps unresolved receipts available for reconciliation.
