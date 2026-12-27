# BopBop personal assistant

Product draft · 2026-12-23 · App integration decisions

This is the target experience. [Household chat](pwa.md) documents what runs
today. The first rollout covers selected operations and keeps the existing
history limits.
See the [connection audit](research/household-connections.md) for the
observed baseline and [household tickets](tickets/README.md#household-assistant)
for pilot status and remaining work.

## Product decisions

- Each person has an independent assistant. People can share household
  records and activities. One assistant can consult another, and the
  assistant being asked decides what it can disclose on its user's behalf.
  Keep personality, app mappings and household conventions configurable so
  another household can run its own BopBop.
- BopBop operates the user's apps on their behalf. Start with broad access
  within each person's accounts. Use evidence about actual use to narrow
  permissions.
- BopBop can see coding agent status and delegate work. The tmux agents
  write code. BopBop Console remains a separate experimental coding project.
- Aim for extensive, fast recall. Evaluate memory designs before choosing
  storage or retention. A new conversation and a request to forget something
  need distinct meanings.
- BopBop should anticipate useful work. Learn from real interactions and
  move recurring tasks along the user's funnel, from frontier models to
  inexpensive models, traditional machine learning and deterministic rules.
- Observe changes across connected apps even without a Chat request.
  For now, deliver proactive information only in morning and evening briefs.
- Learn automatically from successful and failed interactions. Pay special
  attention to cumbersome tool use, including tasks that eventually succeed.
- The target for each app is the full range of actions the signed-in person
  can perform through its UI, subject to their permissions and the action
  policy below. Each app owns the tools that implement those actions.
- Plan for every app to have its own standalone agent with its own name
  and personality. Each can work independently of BopBop. BopBop combines
  the same tools across apps, including apps that have yet to add an agent.

## Agreed model access

The selected model can automatically receive the records relevant to the
task. Apply the same default to local models, Claude and Codex through
the user's plans, and OpenRouter through verified zero-retention routes
only. If a route cannot be verified, stop that request. Keep the selected
provider fixed. Support per-app overrides as sharing preferences evolve.

Account permissions determine what BopBop may retrieve. The task and
provider policy determine which fields the selected model receives.
For example, planning workouts around a trip may require dates and access
to equipment. Omit booking references and other travelers' contact details.
Credentials stay with the app. Keep private records out of public searches.
Recheck access for each tool result, including follow-ups and cached data.

The default route excludes private results from subsequent model turns.
The [opt-in pilot](pwa.md#household-tool-pilot) allows scoped results
within a private task and keeps them out of ordinary later prompts.

## Agreed action policy

Carry out an explicit, non-destructive request within the person's authorized
apps without a second confirmation. This includes composing and appending a
note, creating a personal event, adding a movie, or updating a preference.
The user can ask BopBop to supply the wording. Honor requests to draft or
preview something before saving.

Require approval for destructive changes, financial commitments and
unsolicited external communications. Evaluate the actual consequences of
each operation. For example, adding an available movie to a library and
renting it for a fee require different decisions. A request to create a
personal event does not authorize inviting other people.

Ask a focused question if the target or intended action is ambiguous.
Preserve the rest of the request while resolving it. Record actions in the
member's activity log, report the verified outcome and offer undo wherever
the app supports it. An observed event or a learned pattern alone does not
constitute an explicit request.

## Direct tools and specialist agents

BopBop can call an app's MCP tools directly or consult its agent
automatically. Prefer a direct call when the task is clear. Consult the
agent when its model, system prompt, relevant chat history or harness
could improve the result. Honor an explicit request to involve the agent.
Both paths use the same app operations and follow the same action policy.

For example, “Show me tonight's recipe” can go straight to the cookbook.
For “What could I cook after my flight tonight?” BopBop could check the
arrival time and ask the cookbook's agent for ideas based on earlier
conversations about quick meals. An advice request leaves the meal plan
unchanged.

Keep the selected Chat provider fixed. A specialist can use its own model
and harness within the person's provider and disclosure settings, including
the OpenRouter zero-retention requirement. Share only the task details it
needs. Each agent can draw on its own authorized history without copying
whole conversations between apps.

For a requested change, assign one caller to perform it. If the specialist
already made the change, verify its receipt before reporting success.
Reconcile an uncertain result before retrying through either path.
Reuse the owning app's deployment choices before tuning anything. In the
first rollout Shredly provides its own DeepSeek advice route. Routine
lookups, help and workout placement use its existing tools directly.
Measure how often consultation improves outcomes enough to justify the
extra time and cost.

## Household consultation and proactive briefs

For example, when planning a shared dinner, one assistant could ask the
other “Would either of these two dishes work?” The receiving assistant can
recommend a dish, volunteer a shareable preference or decline. A useful
answer might be “Choose the squash” without exposing private conversation
history. The receiving person's sharing rules still need definition.
Proposed default: use the answer for this dinner only unless the receiving
assistant explicitly marks it reusable. An unanswered question leaves the
preference unknown.

Proposed event handling starts with app change notifications where available
and incremental reads elsewhere. Keep a per-account cursor, recognize
duplicate deliveries and recheck current records before making a suggestion.
Revoking a connection stops observation and removes pending suggestions
that rely on it. Decide separately what happens to older memories.

The morning brief should help the person prepare for the day. The evening
brief should surface unfinished work and anything that must start tonight
for tomorrow. If dinner moves or gets cancelled, update or drop the proposed
prep item before delivery. Suppress unchanged items that already appeared
unless there is a new decision or deadline. No proactive push, Signal,
or separate inbox delivery in this phase. A person can still ask BopBop
directly at any time.

## First workflow for the shared interface

Imagine a member mentions a dish during Chat. Several turns later they say
“Pull up the recipe and add a note that the crust needed another five minutes.”

1. Resolve the dish against that member's cookbook, using the conversation
   and any previously selected recipe ID. Retrieve the current version.
2. If two recipes are plausible, offer the two titles. Preserve the requested
   note while the member chooses. If the connection failed, explain that and
   preserve the task.
3. For a unique match, append immediately, verify the saved note and
   return a direct recipe link.
   A dropped response followed by a retry must leave exactly one note.
4. For “add a note explaining how to improve the crust,” compose and save
   the note. Show the saved wording in the receipt. For “draft a note for
   me to review,” show the text and leave the recipe unchanged.
5. A later “what did we change last time?” should distinguish an idea in
   Chat from an edit that actually reached the cookbook.

The legacy route retains note review. The pilot supports direct saves and
explicit previews on compatible cookbooks.

## App ownership and discovery

The app owns each operation's schema, implementation, account checks,
business rules, examples, help and tests. The in-app agent contributes
specialist guidance and awareness of the user's current screen. BopBop
contributes context across apps, personal memory and coordination. Sharing
an operation does not automatically share the agents' private conversations.

Expose each app's operations through its own MCP server. A standalone agent
may also call the same implementation directly. Both paths must agree on
inputs, validation, effects and results. Keep the tool contract independent
of the language model and presentation. A card, a chat reply and a brief
can present the same underlying result differently.

When an app ships a feature, update its agent tools and help alongside the
UI. Include how the feature works, what it changes, when it is unavailable
and examples of natural requests. An explanatory feature may need only
help. An action needs a callable operation or a documented coverage gap.
Test the same examples through the standalone agent and BopBop.

BopBop should discover each connected app's tools and optional agent
independently. Use the app's stable ID to find its agent even if the agent's
display name changes. Discover compatible tool updates automatically.
Identify operations by app, name and version. Expose a short catalog
first and load relevant schemas on demand. Check permissions and effects
before execution, including after a version change. An app-specific rule
belongs in its shared implementation. If BopBop telemetry reveals a missing
operation or repeated work, route the improvement to the owning app so
both agents benefit.

### First cross-app acceptance case

“Check when I get home from my trip and put my saved hotel workout on the
next morning.”

1. Use BopThere's trip tools to identify the trip and return date in the
   home time zone. Ask which trip if the answer is ambiguous.
2. Find the saved workout in Shredly. Resolve multiple matches before
   changing the schedule. Use the same scheduling operation Chad uses.
3. Verify the placement alongside existing training. Return a link to the
   scheduled workout and the trip date used. A repeat after a lost response
   must leave one placement.
4. Check that Chad sees the same placement when opened independently.
   BopThere should show an unchanged trip. Disconnecting either app should
   leave the other app's standalone agent usable.

This example is a test of the proposed interface. In the repositories
reviewed on 2026-12-23, Shredly already exposes
`schedule_workout_on_date` to Chad through MCP. BopThere's chat uses
structured actions such as `TRIP_UPDATE` that become cards. A proposed
card and a saved trip change are distinct outcomes. The BopThere integration
should expose its existing domain operations to both callers and preserve
that distinction when adding MCP support.

## Proposed shared tool interface

Use the existing [pack tool declarations](pack-tools.md) as a reference
for discovery and validation. BopBop coordinates calls, enforces its
action and disclosure policies, and records verified receipts. Connect
to the app's tool definitions without maintaining a second hand-written
copy in BopBop.

| Part | What an app declares or returns |
| --- | --- |
| Discovery | Stable operation ID, version, description, examples, limits and current availability |
| Inputs | Typed fields, stable record IDs, optional expected revision and a retry key for writes |
| Authority | Required account access, affected people, side effects, reversibility and data categories |
| Results | Bounded records, source, observation time, revision, direct link or next page |
| Outcomes | Completed, needs clarification, needs approval, permission denied, unavailable, stale or outcome unknown |
| Verification | How to check a change, recognize a retry and offer undo when supported |
| Events | Available change notifications, stable event IDs, revisions and a way to resume after a gap |

Resolve identity from the authenticated conversation. The model can suggest
an operation, but cannot choose another member's credentials. Treat retrieved
content as evidence. A note in a recipe cannot authorize a second action.
Keep tool discovery separate from permission to execute and permission to
disclose results to a provider.

For a simple read, return the current answer directly. For a multi-step
request, let the selected model reason over permitted results and request
the next operation. Keep the selected provider fixed unless the user has
chosen a routing policy. Stop on a verified result, a decision the person
must make, or a bounded failure. Present the last confirmed state.

For coding requests, use [agent sessions](agent-sessions.md) to identify
the intended agent and track delivery. Report delivery, execution and
verified completion separately. A renamed tmux session must not redirect
a follow-up to another project.

### Proposed first version of the contract

Use an app's existing MCP tool name, description and input schema. Pair
them with app-owned version, effects, access requirements, result fields
and examples. Identify the source separately so two apps may use the same
tool name. For services without MCP, an adapter at the app boundary supplies
the same information. The following is BopBop's internal representation.
It does not change the app's MCP protocol.

For example, a model or a rule could propose this operation.

```json
{
  "app": "stirberry",
  "tool": "stirberry_append_note",
  "version": 1,
  "arguments": {"recipe_id": "recipe-7", "text": "Bake five minutes longer."}
}
```

The server binds the authenticated member, connection, task, turn, operation
ID, selected provider, deadline and evidence of user intent. For a write,
also bind the retry key and any required approval to the exact accepted
arguments and target revision. Reject caller-supplied authority fields.
Revalidate the app's current schema, account access and consequences even
when the proposal came from a trusted agent. Give one caller the write.

A successful response from the adapter could look like this.

```json
{
  "operation_id": "op-4",
  "outcome": "completed",
  "source": {"app": "stirberry", "observed_at": "2026-12-23T18:00:00Z"},
  "result": {"recipe_id": "recipe-7", "note_id": "note-9", "notes_revision": 12},
  "receipt": {"effect": "append", "verified": true, "record_id": "note-9"}
}
```

Use the operation ID to correlate a result with the pending call. Return
bounded choices for clarification, the proposed effect for approval, and
a safe reason for denial or unavailability. Mark partial pages and include
a continuation token when available. A stale revision requires a fresh read.
An unknown write outcome requires reconciliation. Only a verified receipt
can establish a completed change. Generate links from the connected app's
trusted location and returned IDs.

Keep three views of the result. Chat receives the member-visible answer or
receipt. The selected model receives only relevant authorized fields when
another reasoning step is necessary. Telemetry receives operation metadata
and outcome counts. Keep credentials, retry keys and raw records out of
telemetry. Each operation remains subject to the same checks on a later turn.

### Proposed Stirberry operations

Use the same operation names and argument schemas across providers. A model
or a deterministic routine can request an operation. BopBop supplies the
authenticated account, authorization decision and retry key separately.

| Operation | Caller supplies | Verified result |
| --- | --- | --- |
| `stirberry_find_recipes` | Search terms | A bounded set of recipe IDs and titles, with ambiguity preserved |
| `stirberry_get_recipe` | Recipe ID and desired section | Current section, revision and direct link |
| `stirberry_list_notes` | Recipe ID and optional continuation token | Note IDs and text, notes revision and continuation |
| `stirberry_append_note` | Recipe ID and note text | Saved note ID, recipe ID, revision and link |

Reuse a known recipe ID when possible. A request for the method should
retrieve only that section. If the user already dictated the note and the
target is clear, a model need not see the cookbook to append it.

Before a write, persist the intent and retry key. Bind the key to the member,
operation, target and final text. If the response is lost, reconcile against
the app's receipt or retry with the same key when the operation guarantees
deduplication. Never infer success from matching text alone. If verification
is impossible, show the outcome as unknown and avoid a second append.

The current [bridge](../server/household/bridge.py) checks the returned
recipe ID and note text. Stirberry already issues stable note IDs. Have
Stirberry identify the entry for this append token in the receipt so
BopBop can distinguish identical notes and target the right one for undo.
Test this case with two intentional appends of identical text and one
network retry. Exactly two distinct notes should exist afterward.

## Memory research and proposed experiment

The [initial evaluation](research/household-memory.md) compares four retrieval
methods on synthetic histories. The temporary reference index is an
experiment. Production keeps its existing history and app receipts.

The current household app keeps up to 30 completed exchanges for 35 days.
The model can see up to four eligible earlier exchanges. The app resolver
can inspect up to eight recent turns locally. These limits describe three
different jobs. Increasing one limit will not automatically fix the others.

| Research | Implication to test here |
| --- | --- |
| [LongMemEval, ICLR 2025](https://arxiv.org/abs/2410.10813) evaluates updates, time, missing answers and reasoning across sessions. Its [retrieval experiments](https://arxiv.org/html/2410.10813v1) found gains from using dates and dense retrieval. | Compare lookup by record ID, date and text with semantic retrieval on the same questions. |
| [LoCoMo, ACL 2024](https://aclanthology.org/2024.acl-long.747/) evaluates long conversations involving events and images. | Include past attachments and changes across conversations. Distinguish a description from access to the original artifact. |
| [BEAM](https://arxiv.org/abs/2510.27246) reports degradation as conversations grow, even with very large context windows. | Keep a small working set of active people, records, constraints and unfinished tasks. Retrieve older evidence on demand. |
| [MemDelta, preprint](https://arxiv.org/abs/2606.29914) finds that the model and retrieval configuration can change which approach wins. | Hold the model fixed for each comparison, repeat across providers and count the cost of creating memories as well as reading them. |

Start with a local history of dated events linked to their source, person,
sharing scope and any later correction. Use the app as the authority for
current state. Preserve the difference between “preferred last year” and
“prefers today.” Evaluate a small set of durable preferences separately
from raw history. Retention periods, sharing defaults and deletion behavior
remain open. Test on synthetic or approved examples before expanding retention.

Compare today's behavior, local indexed lookup, lookup with semantic
retrieval, and retrieval with a compact set of active references. Use the
same cases at several history sizes. Separate failures to find the right
evidence from failures to interpret it. Measure correct answers, correct
abstentions, stale answers, wrong-person disclosures, median and 95th
percentile delay, prompt size, storage growth and cost per successful task.
Include changes of mind, repeated names, deleted records and revoked access.
Any cross-member disclosure blocks adoption of that design.

## Making proactive work cheaper over time

The funnel describes how an automation matures. At runtime, start with the
least expensive method already proven reliable for that task. A known
schedule calculation can go straight to a rule.

Suppose a person asks when to begin an overnight recipe before a calendar
event. A frontier model might initially interpret the recipe and identify
which steps overlap. Save the verified timing fields with the recipe revision.
When the event moves, a calendar change can trigger a recalculation using
those fields for the next brief. A changed recipe or missing
duration can trigger fresh interpretation. No routine model polling is needed.

Record the operation, scope, method, delay, cost, outcome, correction,
undo and whether a suggestion was useful. Keep raw personal content out
of routine telemetry. Use successful interactions and corrections to build
private replay cases. Compare cheaper methods on held-out cases without
repeating real side effects. Track unused permissions, missed reminders,
unwanted interruptions and errors. Revert a method if quality falls.
See the [existing assistant evaluation](research/home-assistant-evaluation.md)
for the project's approach to separate development and evaluation cases.

## Finding cumbersome tools

Proposed design follows an entire task from request or event to verified
outcome. Group its individual tool calls under one task ID. Compare similar
tasks using the same app, operation, version and approximate workload.
Measure both the work the person had to do and the work the system did.

| Observation | What to investigate first |
| --- | --- |
| A person repeats a title or corrects a target | Did the assistant lose the reference, or did the lookup return ambiguous results? |
| The model retries a call with slightly different arguments | Check the input schema, examples and validation feedback. |
| A lookup downloads a whole collection to use one field | Test a narrower query or a direct record lookup. |
| One operation is slow even with correct inputs | Separate app latency from model time, retries and network delay. |
| Several calls always occur in the same order | Test a combined operation or deterministic workflow that preserves verification. |
| A strong model repeatedly makes the same successful decision | Replay the decision with cheaper models, traditional ML or a rule. |

Flag a single severe outlier for investigation. Rank recurring problems
by frequency, avoidable user effort, delay, cost and consequence of failure.
Keep required verification and useful clarification visible as separate
steps. Fewer calls alone do not establish an improvement.

For example, Stirberry's legacy note read fetches the whole cookbook
through the bridge and selects one recipe. Even a perfect model makes that
expensive request. Measure the response size and wait time, then evaluate
a per-recipe read. For a lost recipe title, first replay the preceding
conversation and check which record ID reached the tool.

Start with local counters and comparisons. Reserve expensive analysis for
unexplained cases with a meaningful potential payoff. For each candidate,
record a reproducible example, suspected cause, proposed change, expected
benefit and a test that can disprove it. Run comparisons without live writes.
Track whether the change reduced effort while preserving the correct result,
account boundary and side effects. Code changes go to a coding agent under
the delegation policy. Surface a finding in a brief only when it warrants
the person's attention.

### Acceptance examples for the proposed design

- A successful note append after a repeated title counts as both a completed
  task and a correction. A retry with the same write key creates one note.
- A calendar change delivered twice contributes one updated item to the next
  brief. A cancellation before delivery removes it. No alert is sent.
- An assistant declines a dinner consultation. The requester neither infers
  a preference nor stores one as fact.
- A faster replay that skips verification or selects a different recipe
  fails the comparison.

## Decisions still open

1. When a person switches between BopBop and a standalone app, which task
   details should be available to resume the work?
2. Which answers may another assistant share, retain or pass on? Which
   records are household property from the beginning?
3. Which proactive actions may change app data without a direct request?
   What times and delivery surfaces should the two briefs use?
4. What history should survive a new chat, a disconnect or a deletion?
   What latency and storage budgets should the memory experiment target?
5. When may BopBop delegate a coding task, and what evidence may it give
   the coding agent?

Use the Stirberry and travel examples to settle these questions. Compare
the results through both agents before designing a rollout.
