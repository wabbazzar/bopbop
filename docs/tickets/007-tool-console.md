# 007 — Tool console

Status: first local slice implemented, 2026-12-05; user test ride pending.
This is the next active product milestone. Existing runtime features remain
available while this direction is built and test-driven.

## Destination

BopBop is a small tool copilot: describe an intention or begin typing, inspect
one or two proposed calls, select or edit one, execute it, and see its result.
The user approved the terminal concept video delivered on Signal on 2026-12-05.
The video was a simulation, not an implementation or performance measurement.
This ticket preserves its behavior without depending on the private video file.

The model helps formulate a call. The harness validates it. The user chooses
what executes. The interface renders returned evidence directly. A generated
answer is not required between a tool result and the user.

## Interaction contract

- One persistent prompt accepts natural language or a partial tool call.
- After a short typing pause, show at most two relevant suggestions drawn from
  the enabled tool registry. Show a plain-language label, exact tool name and
  arguments, and tool-declared effects. Do not generate claims of safety.
- Up/Down selects a suggestion; Tab places its call in the prompt for editing;
  Enter executes the selected valid call or a complete valid edited call.
  Enter on unresolved prose requests suggestions; it never executes a guessed
  call implicitly. Esc dismisses suggestions without executing anything.
- Editing invalidates the previous selection. Ignore out-of-date suggestion
  responses; a late response must never replace the call being confirmed.
- Missing required arguments remain visibly incomplete. Invalid or unavailable
  tools cannot be selected for execution. No reasonable match means no match,
  with a useful tool-browsing path, rather than invented capability.
- The user sees execution state, cancellation, and the returned result. Each
  confirmation dispatches once. No automatic follow-up calls, retries of writes,
  or post-result model turn. Further work requires another selection.
- Keep a consistent visible key guide. Long inputs and results wrap; results
  remain scrollable and copyable. Preserve ordinary shell/editor behavior.

## Result contract

Structured tools may provide deterministic views owned by their declarations
and renderer code. Otherwise render the returned JSON/text, with access to the
original evidence. Shell calls display output, exit status, and truncation.
Render terminal control sequences as inert text.

Counts, statuses, units, observation timestamps, and completeness come from
returned fields. Missing means not supplied; partial means partial. Do not
invent time windows, totals, successful effects, or freshness. A transport error
or cancellation is not proof that a side effect did not happen. Label uncertain
outcomes honestly and offer a separately selected readback where supported.

This prevents model fabrication in the reporting path; it does not prove the
underlying tool or collector is correct. Preserve source and collection time.
Friendly tool labels must not imply capabilities or guarantees the tool lacks.

## First working slice and test ride

Build the complete loop in the local terminal using existing registry,
validation, dispatch, cancellation, and event plumbing. The suggestion request
returns candidate data only and has no tool-execution authority. Keep model
work in the engine, not in terminal widgets. The existing autonomous turn loop
must not execute a suggestion request as a normal tool-calling conversation.

Start with real read-only installed tools, including operations queries and
movie discovery where the installed workflow supports them. The concept's
`movie_search` and `movie_library` names were illustrative: inspect and expose
actual declared capabilities, never pretend those names already exist.
If a workflow needs a typed tool wrapper, keep it in its owning pack and retain
its installed protections. Do not parse arbitrary model prose into shell code.

Test ride:

1. Type “what failed?” and see up to two valid interpretations. Choose the
   current operations snapshot. Check that the displayed fields match the
   actual response and that an absent reporting window stays absent.
2. Begin a movie query, select a real search/list capability, edit its arguments,
   and execute. Display its actual output; do not start a download as part of
   search. Use configured installed capabilities, not fixture success replies.
3. Type rapidly, switch selection, dismiss, and edit. Verify that stale
   suggestions never execute and the visible call is exactly the dispatched one.
4. Try an unavailable capability, an incomplete call, a tool failure, and a
   truncated result. Verify clear states and no fabricated result or retry.

Record suggestion latency and correctness on fresh user intents; the mockup's
animation timing is not a latency target or measurement. Verify zero tool
side effects during suggestion, no dispatch on dismiss, exactly one dispatch
per confirmation, and factual fidelity of deterministic output rendering.
Use unit/PTY checks for boundaries and real installed workflows for usefulness.
Save private live evidence outside source control; report failures as failures.

Complete this slice, commit it, and offer a short user test ride before expanding
scope. Incorporate feedback in this ticket before the next milestone.

## Later scope and priorities

After the first test ride, expand to useful write tools with visible arguments
and declared effects, then better tool discovery and result-specific actions.
A suggested next action is another candidate, never automatic execution.
Signal/browser adaptations can follow the validated local interaction.

Broad autonomous home-assistant experiments and additional chat narration are
no longer the primary product roadmap. Existing coding-agent, Signal, shell,
and Vim workflows are not removed by this decision. Do not redesign every
interface or migrate existing conversations as part of the first slice.

## Ownership and references

- `bin/bopbop-local.py`: model requests and engine execution boundary.
- `bin/bopbop_packs.py`: installed declarations and pack dispatch/validation.
- `bin/bopbop_tool_ui.py`: shared tool references and call parsing.
- `bin/bopbop_tui.py`, `bin/bopbop_prompt.py`: terminal interaction/rendering.
- `bin/bopbop_worker.py`: execution lifecycle and cancellation.
- [Architecture](../architecture.md), [pack tools](../pack-tools.md), and
  [development](../development.md): existing ownership and verification rules.
- [Live evaluation findings](../research/home-assistant-evaluation.md): why
  successful retrieval plus model narration failed the reliability requirement.


## First-slice implementation and evidence

Launch `bopbop console`. It uses selected installed native packs, with no
workspace shell/write tools in its candidate catalog. Existing chat remains
available. Up/Down chooses, Tab edits `/call TOOL {JSON}`, Enter confirms, and
Esc dismisses. Direct calls cannot append `::` model questions. F2 browses tools,
F3 inspects results, F6 focuses a scrollable/copyable reader, and F10 opens the
normal shell. Reopen the console after code changes; refresh handover is deferred.

Real PTY rides used native `gpt-oss:20b`, the installed Ice API, and the protected
media wrapper. They selected and executed an operations report, listed the
actual movie library, and searched real release candidates. No download was
requested. Warm suggestions took approximately 1–2 seconds on this host; the
first probe took about 20 seconds. These are observations, not guarantees.
Private terminal captures and model probes live outside the repository.

An initial scheduled-unit request selected incidents. Clarifying the tool's
report-parameter documentation corrected the explicit unit request; ambiguous
“what failed?” now offered incidents and operations for the user to choose.
A missing movie year was initially invented; `require_user_fields` now rejects
that candidate independently of the model. Six subsequent live intent probes
returned appropriate status/VPN/unit tools, no match for weather or yearless
search, and an unfiltered library call for `movie mat`. That last suggestion is
valid but weak: the prefix is not a verified title match. No broad accuracy
claim is made from this small development set.

Result rendering bypasses model narration. Actual terminal checks cover
selection, Tab editing, double Enter, dismissal, stale responses after edits,
invalid calls, cancellation, handler failure, partial output, and inert terminal
control text. Unit tests also cover candidate-only requests, user-supplied values,
pack-only dispatch, and declaration validation. Final full suite: **305 passed,
1 skipped**, with the existing Starlette/httpx warning. An earlier run failed the
Vim refresh save assertion; its isolated recheck and the subsequent full run
passed without a refresh-code change. The ten console checks also passed from
an isolated copy of the staged files. Pack validation, shell syntax, whitespace,
and staged leak checks passed. The next checkpoint is the user test ride, not
automatic expansion.

## Test-ride feedback: incomplete intents and a larger catalog

The user tried `search movies for lost eden` and received no useful action.
A real-model reproduction returned an empty candidate list. The user requested
that this failure drive a broader design review, rather than a year-specific
patch. No corrective runtime change has been made for this feedback yet.

Current causes:

- Inference sees every selected tool schema in one request.
- Suggestions must already pass complete argument validation; partial intent is
  discarded. The UI collapses missing input and no matching capability into the
  same “no valid match” state.
- The installed movie tool searches release candidates and requires a year.
  There is no declared title-discovery tool to resolve a title into movie records.
  A better prompt alone cannot supply that missing capability.

Proposed next slice, pending discussion:

1. Find a small set of capabilities from a searchable catalog, then inspect their
   detailed schemas. Keep explicit browsing and query refinement available when
   retrieval misses. Measure recall as well as latency as the catalog grows.
2. Preserve a structured draft: intended tool, supplied arguments, missing fields,
   and the provenance of each value (user input, selected tool evidence, or an
   explicit declared default). A complete valid call is one state of this draft.
3. Distinguish ready, needs input, needs a lookup/choice, unavailable capability,
   and inference failure. Do not collapse these into an empty suggestion list.
4. Let packs declare field help, defaults, and supported resolver relationships.
   A resolver is an actual enabled tool, selected and executed by the user.
   Its observed results may populate a draft after the user chooses a record.
   Never manufacture resolver results or silently run prerequisite calls.
5. Render drafts and results deterministically. Model guesses identify potential
   capabilities; tool schemas and verified evidence govern execution/readiness.

For the reported example, title discovery would accept the user's words without
requiring them to know a year. A returned movie record could supply a title/year
for release search after selection. Until a title resolver exists, show the
matched release-search capability and the missing year explicitly. This is a
proposal, not a claim that title discovery is already installed.

Evaluate this across different tool families and larger catalogs: paraphrases,
partial requests, ambiguous entities, declared defaults, unavailable tools,
lookup failures, stale evidence, and ready calls. Report tool retrieval,
argument correctness, useful recovery, latency, and unintended execution
separately. Preserve the simple select/execute/direct-result interaction.
