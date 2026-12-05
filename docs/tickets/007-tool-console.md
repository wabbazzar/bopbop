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
patch. The initial investigation made no corrective runtime change; the implementation
update below records the subsequent authorized work.

Current causes:

- Inference sees every selected tool schema in one request.
- Suggestions must already pass complete argument validation; partial intent is
  discarded. The UI collapses missing input and no matching capability into the
  same “no valid match” state.
- The installed movie tool searches release candidates and requires a year.
  There is no declared title-discovery tool to resolve a title into movie records.
  A better prompt alone cannot supply that missing capability.

Next slice, subsequently authorized by the user:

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

## Longer-term goal: contributing capabilities

The user authorized adding a future goal in which BopBop understands its own
pack/tool contribution process: recognize a missing capability, inspect the
protocol and examples, propose a small tool with declarations and tests, and
present reviewable evidence. Feasibility with the current local model is unknown.
A different quantized model may improve it; evaluate that with the same tasks
rather than treating model size or a single successful demo as proof.

Progression: diagnose capability gaps → draft a tool proposal → implement in an
isolated checkout → run contract tests and an authorized live check → human
review before installation. Contribution proposals must not mutate the live
registry or grant themselves execution authority. Keep training/development
examples separate from fresh contribution evaluations. Assess correctness,
unsupported claims, integration effort, latency, and resource usage. A useful
improvement cycle would add tested capabilities and reusable evaluations together.

Current authorization is to proceed with the shared draft/resolution foundation;
self-authored tools and model replacement remain later experiments.


## Draft/resolution slice: implementation and test ride

The user authorized this broader slice after the failed movie request. The
console now retains missing/invalid fields, collects one field at a time, and
shows value provenance. Ready calls still require explicit confirmation and
results still bypass model narration. Optional pack-declared resolvers offer
separate calls; selected observed records fill drafts without executing them.
The pack contract and controls are in [pack tools](../pack-tools.md).

Try the original `search movies for lost eden`: Enter opens the year field;
Esc returns to the request. If the year is known, entering it fills the draft;
inspect the call and confirm separately. There is no installed movie-title
resolver yet. A missing capability is not repaired by inventing an identifier.

For a real resolver test, type `check a project’s health`. Select the incomplete
project-health draft, confirm the offered inventory lookup, browse returned
projects with arrows, and select one to fill the draft. Confirm the health call
separately. The field records the selected result's source and observation time.

Real native-model and PTY runs reproduced the original failure, retained its
title with a missing year, completed a Matrix release search after explicit year
entry, and used actual Ice inventory records to fill and execute a health call.
No movie download was requested. A returned health report is not a claim that
the selected project is healthy; the original report supplies that evidence.

The console's catalog limit is now 128, with short-description discovery above
12 tools and detailed-schema loading for at most six selected names. Existing
agent and per-pack limits remain 24. A 100-tool unit case verifies the routing
contract; real-model quality at that scale is still unmeasured. Current live
checks used the eight actually installed tools, not simulated service success.

Focused tests cover retained partial input/defaults, field validation, every
lookup/selection/execution boundary, source validation, no replacement after a
request edit, stale completed-card clearing, and catalog limits/discovery.
Private captures and test logs are kept outside the repository. Final verification: **313 passed, 1 skipped**, with the existing Starlette/httpx
warning. The eighteen draft/console checks also passed from an isolated copy of
the staged files. Repeated live PTY runs verified missing-field entry, protected
release search, inventory selection, health execution, and clearing completed
draft cards. Warm suggestions in that ride took about 1.2–1.6 seconds; this is
not a large-catalog performance claim. The slice is ready for another user test
ride; self-contribution remains a later experiment.


## Correction: search does not need movie identity first

The user requested removing year as a search prerequisite. The restriction was
present in the underlying movie script and was carried into BopBop's adapter;
it was not required by the search backend. Earlier missing-year demonstrations
above describe the prior implementation, not the current search behavior.

Year is now optional in `movie_search`. Unspecified optional user-only filters
are omitted rather than guessed or turned into missing required fields. The
protected workflow accepts title-only `--dry-run`/`--candidates` requests;
download and repair operations retain their identified-year requirement.
`search movies for lost eden` should produce a ready call with title and limit,
without a year prompt. Generic missing-field and explicit-resolution features
remain useful for tools that actually require those values.


Verified with the real local model and protected wrapper: the exact request
`search movies for lost eden` produced a ready title/limit call with no year;
search exited successfully and returned two source candidates. Their relevance
is not established by that success. No download was requested. The underlying
media suite passed 78 tests, including yearless search and retained download/
repair identity checks. BopBop verification: **313 passed, 1 skipped**, with the
existing Starlette/httpx warning. Pack validation and staged whitespace/leak
checks passed.
