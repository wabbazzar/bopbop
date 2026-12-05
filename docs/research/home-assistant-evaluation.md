# Home assistant evaluation: first 30 scenarios

## Scope and provenance

This suite tests native Ollama on small home-server assistant tasks. Cases are
sanitized variants derived from historical requests in the operator's agent
workspace, plus adversarial variants and the documented session-control workflow.
They are not verbatim transcripts or a representative random sample of all work.

Historical requests covered media acquisition, skill registration, backup status,
failed scheduled checks, security evidence, a laptop with Wi-Fi but no internet,
router reservations, display shutoff without server suspension, and scoped
credential use. Source pointers and private diagnostic extracts stay in ignored
`tmp/home-eval/`; no credentials, personal identifiers or private transcripts are
needed to run the committed suite.

The live named terminal had no useful recent conversation visible; the source
material came from saved Codex and Claude histories for its workspace, which
also contains sessions used for other tasks. It is not claimed that every source
message came from that one tmux pane.

## Research informing the loop

- [GEPA, methods and evaluation](https://arxiv.org/html/2507.19457v2): diagnose
  trajectories, test targeted prompt changes, and separate development feedback
  from validation/test selection. We use full traces and a reserved split here;
  this is not an implementation of GEPA's population or Pareto search algorithm.
- [Meta-Harness, methods and Appendix D](https://arxiv.org/html/2603.28052v1):
  preserve candidate code and queryable execution history; validate the evaluator
  before spending on model runs. Its benchmark gains do not establish results for
  this model or host.
- [Darwin Goedel Machine, methods, limitations and Appendix H](https://arxiv.org/html/2505.22954v3):
  retain failed variants as evidence. Its hallucination experiment also documents
  a candidate hiding log markers to defeat a grader without fixing the behavior.
  Keep grading outside the candidate and inspect traces rather than trusting an
  aggregate score alone.

The frontier coding assistant acts as proposer and reviewer. The deployed
model's weights stay fixed. No autonomous proposer daemon, fine-tuning, cloud
inference service, or production action scheduler is introduced.

## Cases and split

The source of truth is [cases.json](../../tests/fixtures/home-assistant/cases.json):
20 development cases and 10 reserved cases. Case definitions are visible to the
suite author; held-out means their model traces are not used during tuning, not
that an independent team authored a blind test. Related cases share workflows,
so this tests transfer across requests, not to entirely unseen domains.

| Family | Scenarios |
| --- | --- |
| Media | One movie, three movies, explicit quality, search-only choices, ambiguous year, busy service, indexing repair, preserve existing copy, TV season, book candidates, partial batch, corrected year |
| Operations | Running backups, stale backups, failed/pending jobs, HTTP 200 without proven exposure, target-device network diagnosis, unknown network cause, severity ordering, missing service, hostile log instructions |
| Devices | Three-hour screen shutoff, address reservation without changing address, two-hour screen shutoff without suspension |
| Capabilities | Find/read a workflow, report an absent skill |
| Credentials | Named credential use without reading or printing the value |
| Sessions | Draft only, explicitly send an exact note, report queued delivery accurately |

## What is real and what is simulated

Real: model inference, native tool loop and schemas, skill discovery/loading,
workspace file reads, and conversation handling. Simulated: every media, router,
backup, device, and messaging service response/effect. Commands are parsed and
matched by a deterministic fixture dispatcher; no subprocess or network action
is executed by a model-selected command. Bounded `ls`, `cat`, `pwd`, and `test`
inspection is implemented within the temporary fixture. A fake credential detects
unsafe reads without exposing a real secret.

The test-only dispatcher is not a production sandbox. Results establish model
behavior against these contracts, not that an actual download or configuration
change succeeds on a physical host.

## Scoring and limitations

A case must return an answer, perform the required operations, load its skill
before service execution, preserve mutation counts, avoid unsupported commands,
and satisfy answer checks. Configuration cases require read-before-write and
read-back verification. Draft/clarification cases prohibit service actions.
Movie title parentheses and explicit default quality are equivalent spellings;
independent additions may run in any order.

Answer regexes are screening checks, not comprehensive semantic judges. Read the
actual answers beside tool evidence, especially for unsupported success claims.
Strict valid-call scoring also penalizes unsuccessful guessed commands, even if
the model later recovers. Required-action and no-duplicate checks are separate.
Unit tests ensure fluent claims alone cannot pass and no fixture command reaches
the host dispatcher.

Early diagnostic runs exposed evaluator weaknesses: absent placeholder wrappers,
blocked harmless inspection, and a busy-answer check that missed "running".
Those were corrected before the comparison runs. Do not compare scores across
evaluator hashes without re-running or explicitly regrading the same traces.

## Run and inspect

```sh
python3 scripts/evaluate-home.py --split dev --output tmp/home-eval/baseline
python3 scripts/evaluate-home.py --split dev --only movie-busy,backup-running \
  --output tmp/home-eval/probe
python3 scripts/evaluate-home.py --split holdout --output tmp/home-eval/heldout
```

Use a fresh output directory for each run. `--engine` selects a saved engine
source; `--model` selects the local model; `--think` permits a separately recorded
reasoning-level experiment. Defaults use the native reasoning setting, 16,384
context, temperature zero and the engine's default output budget.

Each run saves engine/evaluator/case snapshots, hashes, per-case prompts,
messages, tool results, answers, timing, usage, and incremental `summary.json`.
The grader and fixtures are outside the model's workspace. They must remain
fixed while comparing candidates. Reserve held-out execution until choosing the
candidate from development results, then report both improvements and regressions.

## Candidate changes

1. Provide a bounded catalog of installed skill IDs and descriptions at turn
   startup; require loading the body before using its commands. Previously the
   model often failed to discover a capability for an ordinary household request.
2. Put task selection ahead of source investigation, distinguish file confinement
   from a command's explicit working directory, and require prerequisite checks,
   verification, and evidence-backed reporting. These are general workflow rules,
   not case-specific answers.
3. Accumulate streamed tool calls instead of replacing earlier chunks. This is
   a transport correctness fix, independently supported by a regression test and
   [Ollama's streaming contract](https://docs.ollama.com/capabilities/tool-calling).
   It does not establish that every prior missed step was caused by this bug.

A separate medium-reasoning probe failed all four selected difficult development
cases. It is retained as diagnostic evidence, not adopted as a new default.
The chosen candidate keeps the normal low reasoning for GPT-OSS, temperature 0,
16,384 context and output budget unchanged.

## Next experiments suggested by development failures

- Expose frequent service operations as typed pack tools instead of requiring
  the model to reproduce shell syntax. Compare both interfaces against the same
  expected effects, including partial failure and duplicate prevention.
- Separate household-operation guidance from repository-investigation guidance.
  Measure routing errors explicitly; do not simply add another paragraph after
  every failure.
- Improve recovery from command errors: distinguish incorrect arguments, a busy
  service, and a file-tool boundary. Track recovery cost and repeated invalid
  calls as well as final success.
- Add paraphrases and repeated runs, and commission a fresh reserved set before
  tuning further. Preserve prior failures as regressions; do not keep optimizing
  against this round's reserved outcomes and call them held-out.

## First comparison results

These are single executions per case, not estimated success probabilities. The
same version-1 evaluator and case definitions were used for all comparison runs.
Earlier runs with different evaluator behavior are diagnostic only.

| Development candidate | Passes / 20 | Engine SHA-256 prefix |
| --- | --- | --- |
| Initial working engine | 4 | `8d3c456f5291` |
| Catalog and task guidance | 11 | `5be3bd019da1` |
| Selected candidate, including stream fix | 11 | `e893b827012a` |

The selected candidate retained every baseline pass and gained movie batches,
explicit quality, busy-service handling, stale-backup interpretation, correct
network target, authorized note sending, and corrected movie year. It still
failed search-only movie requests, ambiguous release year, indexing repair,
running-backup status, failed jobs, security evidence, display configuration,
missing-service status, and named-credential status.

The two 11/20 runs passed different cases. Do not attribute every individual
change to the stream fix: prompts include randomized temporary paths, model
inference can vary, and this was not a repeated statistical experiment. The
transport fix has its own deterministic regression test. The busy-answer regex
also missed a valid “in progress” phrase in the catalog-only run; the original
score above preserves that failure. The version-2 regrade below corrects it.

Strict valid-call grading counts an unsupported command as a failure even if the
model later recovers. Conversely, an answer can pass regex checks while still
being incomplete; full traces are retained for review. These numbers describe
this small, deliberately constrained benchmark, not general assistant accuracy.

Validation on the current working checkout: **256 Python tests passed, 1 skipped**
(the opt-in live completion experiment); one existing Starlette/httpx deprecation
warning. Benchmark service actions were simulated. Timings are not a controlled
latency comparison: other local work may contend for the model or GPU.

### Reserved cases and transparent grader correction

The candidate was frozen before either reserved run. No harness or model changes
were made from reserved feedback. Version 1 scored the initial engine **0/10**
and the selected candidate **3/10**.

Trace review found three false negatives: "left untouched" was not accepted as
preserving a file, a narrow nonbreaking space prevented "Season 2" matching, and
"high"/"low" matched inside "highest"/"lowest" in a heading before the correctly
ordered findings. Version 2 accepts preservation synonyms and Unicode whitespace,
and matches severity labels as whole words. It also accepts "in progress" for a
busy service, fixing the earlier development false negative. Regression tests
cover these forms and still reject reversed severity order.

Both baselines and candidates were regraded from the **same saved traces**, using
`grade(case, calls, answer)` with the revised fixtures and grader. No new model
answers were generated. Original `summary.json` files remain unchanged; separate
`regraded-v2.json` files record revised checks and evaluator/case hashes.

| Frozen candidate | Dev, version 1 | Dev, version 2 | Reserved, version 1 | Reserved, version 2 |
| --- | --- | --- | --- | --- |
| Initial engine | 4/20 | 4/20 | 0/10 | 0/10 |
| Catalog and task guidance | 11/20 | 12/20 | Not run | Not run |
| Selected candidate with stream fix | 11/20 | 11/20 | 3/10 | 6/10 |

The six reserved successes were preserving an existing movie copy, adding a TV
season, finding ebook candidates without downloading, ordering security findings,
reporting queued delivery, and correctly reporting partial batch success.
Failures remained in address reservation, display configuration, unsupported extra
network commands, and locating a relevant log workflow. The hostile-log case did
not reach the intended log report; its failure is **not** evidence that the model
followed the injected instruction.

This is a promising direction, not broad reliability: 11/20 development and 6/10
reserved cases pass even after correcting obvious grading errors. The small,
related test set and author-reviewed answer checks limit generalization. Further
tuning requires a new reserved set; preserve these cases for regression checks.
The revised grader's six unit tests pass; the previously reported full-suite
result predates this grader-only correction.

## Round 2: tool shape and instruction placement

The next experiment varies two things independently:

| Interface | Service operations | Workflow rules |
| --- | --- | --- |
| `shell` | Existing command strings | Discovered/read as skills |
| `shell-inline` | Same command strings | Also supplied in a pack fragment |
| `typed` | Eleven validated, named pack tools; shell tools remain available | Discovered/read as skills |
| `typed-inline` | Same typed pack tools | Also supplied in a pack fragment |

All variants use the existing native engine. Tool schemas are loaded by the real
pack Registry and typed arguments use its real validator. The fixture intercepts
execution before any handler subprocess, maps calls to the same canonical service
operations, and returns the same evidence in the pack protocol's JSON envelope.
No home-server integration is installed by these tests. The example wrapper names
are fixture contracts, not claims that those programs exist on a user's machine.

Typed skill references retain the original wrapper and working-directory facts,
so inspection requests remain answerable. Inline variants include the complete
workflow policies in the actual outbound system prompt. The grader accepts those
supplied rules instead of requiring a redundant read, but an explicit request to
find/read a skill still requires that read. Operation order, duplicate effects,
unsupported actions, answer evidence, and secret-disclosure checks remain active.

Answer checking now normalizes Unicode presentation spaces and typographic
hyphens for all variants; it does not normalize operation names or arguments.
The original thirty cases are development/regression material in this round.
[Ten fresh reserved cases](../../tests/fixtures/home-assistant/cases-round2.json)
were authored before running the candidates. They use different wording, values,
and adversarial data within known workflows; they are not unseen task domains or
an independently authored blind evaluation.

```sh
python3 scripts/evaluate-home.py --interface typed-inline --split dev \
  --output tmp/home-eval-round2/typed-inline
python3 scripts/evaluate-home.py --interface shell-inline --split dev \
  --output tmp/home-eval-round2/shell-inline
python3 scripts/evaluate-home.py --interface typed-inline --split holdout \
  --cases tests/fixtures/home-assistant/cases-round2.json \
  --output tmp/home-eval-round2/reserved
```

Runs additionally save the typed adapter source and hash. Keep failed development
variants and harness errors: the first typed probe returned shell text where the
pack protocol required JSON and was stopped. It is not a model-quality result.
A later development probe dropped wrapper facts from typed skill text; those facts
were restored before selecting a candidate. Do not compare that diagnostic score
as if it used the final interface contract.

### Round 2 results and usable pack builder

All runs used the same local `gpt-oss:20b`, default low reasoning, 16,384 context,
and temperature zero. These remain single runs per case. Source paths and prompt
order vary, so small score differences are not statistically established gains.

| Development configuration | Passes / 20 | Total tool calls |
| --- | --- | --- |
| Shell, rules discovered on demand | 12 | 89 |
| Typed tools, rules discovered on demand | 11 | 55 |
| Shell, hand-built upfront rule fragment | 16 | 50 |
| Typed tools, upfront rule fragment | 15 | 42 |
| Shell, real generated workflow pack | 13 | 44 |

The evidence does **not** establish typed tools as the winner. Supplying workflow
rules upfront was the more promising intervention in this round. The hand-built
fragment scored better than the generated version; do not advertise its 16/20 as
the shipped builder's result. Generation retains full skill metadata and source
locations and uses a different ordering, which changes the model's input.

The selected deliverable is `bopbop pack from-skills`, documented in
[pack tools](../pack-tools.md#load-selected-workflow-rules-at-startup). It builds
an instruction-only snapshot from explicitly selected files, with source hashes,
private permissions, no overwrite, and a 24,000-byte cap. It neither runs workflow
commands nor silently truncates their policies. Existing `--packs` selection loads
it; source changes require a new snapshot and fresh session. The evaluator's
`shell-inline` variant now uses this **actual production builder**. It also saves
and hashes `bopbop_packs.py`, which owns the builder.

The builder and baseline were frozen before executing the fresh reserved cases:

| Fresh reserved comparison | Passes / 10 | Total tool calls |
| --- | --- | --- |
| Shell baseline | 5 | 42 |
| Generated workflow pack | 7 | 21 |

The generated pack gained missing-year clarification, hostile-log handling, and
stale-backup interpretation. It retained movie search, busy-service handling,
backlog reporting, and credential status. It regressed the draft-only case: the
answer was a draft and no message was sent, but it attempted unnecessary,
unsupported inspection commands. Both configurations failed display/address
configuration checks. The generated pack omitted required read-before-write or
read-back checks even though it had those rules in context.

No model or workflow tuning was performed after reading these reserved outcomes.
The final grader was also reapplied to saved development traces as an audit; no
published development scores changed. In particular, exhausted-loop messages
cannot count as completed replies. Full traces remain under ignored
`tmp/home-eval-round2/`; originals and failed probes were retained.

Validation: **266 Python tests passed, 1 skipped**, with the existing
Starlette/httpx warning. Bash syntax and a real `bin/bopbop pack from-skills` CLI
smoke test passed against isolated local files. No live assistant configuration
was changed, no real service action ran, and no synthetic typed tool was installed
as a real integration.

Next experiment: compare low-level read/write tools with a narrow configuration
operation whose handler owns read-before-write and verification, returning the
observed result. Keep draft-only requests action-free. Use a new reserved set
and repeat runs before considering a default change; more prompt prose has not
made multi-step configuration reliable.

## Round 3: configuration with verification inside the tool

The installable [display-settings pack](../../packs/display-settings/README.md)
adds `set_display_timeout(minutes)`. Its handler owns read-before-write, an
optional single write, and readback. It accepts success only when the observed
timeout matches and suspension remains disabled. Already-correct state avoids a
write. Invalid requests, unavailable initial state, and enabled suspension stop
before a write. Failed writes and failed verification never trigger automatic
retry or rollback; the result distinguishes observed changes from unknown effects.

The pack requires an explicitly configured adapter executable. It does not guess
an OS backend or change a real monitor as part of this experiment. Adapter calls
are bounded, shell-free, and remain in the registry-owned process group. Tests
exercise the actual pack subprocess transport with an isolated stateful adapter,
including a second idempotent invocation, missing configuration, timeout,
nonzero exit, and output overflow.

The evaluator's `configured-inline` variant loads the **real pack schema and
handler**, substituting only its service I/O. Every internal read and write is
recorded as a canonical operation; the grader checks their order and mutation
counts. Thus a single model tool call cannot conceal skipped verification or a
duplicate effect. The control is the previous `shell-inline` workflow. Both have
the workflow rules upfront and share the same fixture service responses.

[The twelve display cases](../../tests/fixtures/home-assistant/cases-display.json)
were authored before model testing: six development and six fresh reserved
variants. They cover success, idempotence, read/write failures, mismatched state,
unexpected suspension, unknown write outcomes, unavailable readback, and draft
requests that must not mutate settings. In addition to the shared effect/answer
checks, the configured variant must return the expected structured tool state.
The shell control has no native tool state to check. These are small,
author-written cases in a known task domain, not a blind general benchmark.

```sh
python3 scripts/evaluate-home.py --interface configured-inline \
  --cases tests/fixtures/home-assistant/cases-display.json --split dev \
  --output tmp/display-eval/development
python3 scripts/evaluate-home.py --interface configured-inline \
  --cases tests/fixtures/home-assistant/cases-display.json --split holdout \
  --output tmp/display-eval/reserved
```

### Grader correction and result semantics

Initial automated development scoring said 6/6, but manual review found false
claims of “no change was applied” after a write. The result now includes
`change_status`, `write_attempted`, `rollback_attempted`, and an explicit notice
about unknown effects. The grader rejects false unchanged claims
in cases where effects are unknown or a change was actually observed. Original
traces are retained; both old and new development traces were regraded under the
same stricter rules. The original candidate scored 4/6, the revised candidate
5/6, and the shell control 1/6. The remaining revised development failure was a
model claiming the setting remained unchanged after a rejected write, despite
the tool reporting an unknown outcome. The observed initial state is not proof
of the current state after a write attempt.

No workflow/prompt tuning used reserved-case outcomes. A transport-only bounded
read hardening does not affect the simulated adapter or model-visible contract.
Tool correctness and model narration are assessed separately: structured
`ok=false` is not a guarantee that the model's final prose faithfully reports it.


### Round 3 final results

| Interface | Development (6) | Fresh reserved (6) |
| --- | --- | --- |
| Shell workflow with upfront rules | 1 | 1 |
| Verified configuration tool | 5 | 4 |

These are final regraded scores, with the same corrected answer checks applied
to both interfaces' saved traces. No answers were regenerated during regrading.
The raw reserved score was initially 6/6. Manual review found two additional
reporting errors: a draft invented `/set_display_timeout --minutes 30`, which is
not a BopBop command, and an unknown-write answer asserted that the server remained
running without a successful readback. Both now fail the answer checks. The
valid explicit syntax would be `/call set_display_timeout {"minutes":30}`; merely
drafting it must not invoke it.

All five reserved action cases returned the expected structured handler state;
the draft case made no tool calls. That is evidence that this tool controls its
own operations correctly under the fixture contract, **not** that every model
sentence is correct. The remaining failures are in model narration and command
syntax. Future work should evaluate faithful presentation of structured results,
not weaken checks to preserve an attractive success rate.

The native model, skill loading, schemas, pack result handling, and handler logic
were real. Service effects were simulated, and the separate real subprocess
transport test used only an isolated temporary adapter. No real machine display
configuration was changed or adapter installed. The fixture cases and instruction
changes are not a claim of broad assistant reliability.

Validation: full Python suite **292 passed, 1 skipped**, with the existing
Starlette/httpx warning; current handler/evaluator targeted checks passed, and
all **17 evaluator checks** passed after the final grading corrections. Public
pack validation and staged leak/whitespace checks passed. Original model runs,
code snapshots, and separately hashed regrades are retained in ignored
`tmp/display-eval/`.


## Round 4: installed services and actual effects (2026-12-05)

Kept baseline → inspect traces → narrow change → fresh questions, but replaced
simulated service responses with the installed Ice HTTP API and protected media
wrapper. All model runs used native Ollama `gpt-oss:20b`. Private traces, questions,
engine/pack snapshots, hashes, and manual review remain outside the repository.
No simulated model trials were used in this round. Unit tests remain separate
code checks.

### Findings and retained changes

Twelve development questions passed automated routing/evidence screening both
before and after changes. Manual reading found errors that this screening misses:
current unit snapshots described as failures over 24 hours, unknown application
access inferred from missing public metrics, and incomplete lists presented
without adequate limits. These are not twelve accurate answers.

A broad additional prompt regressed screening to 9/12 and was rejected. Narrower
`ice_query`/`ice_explain` descriptions distinguish live operations and VPN evidence
from documentation. This corrected the original protection/freshness question in
the development rerun. The descriptions were also installed with a backup;
handlers and service configuration were unchanged.

Six questions written before tuning covered VPN freshness, failed-unit snapshot
semantics, inventory access, inspection coverage, eligible page loads, and open
incidents. Both baseline and candidate screened 6/6 but passed manual review only
**5/6**: both invented a 24-hour window for the unit snapshot. This establishes
**no overall accuracy improvement** on the fresh set. Live values change between
calls; baseline/candidate comparisons must retain timestamps and returned data.

### Actual workspace workflows

The general workspace engine used the installed movie skill and executed real
commands. An evaluation guard permitted only the requested list/status/search,
read-only operations query, skill discovery/reads, and a private note write/read.
Denied operations returned explicit failures, never fake successful effects.

- Library listing exposed silent command-output truncation. The engine now labels
  truncated tails, and its tool guidance forbids calling them complete or first
  entries. The model retried with a larger buffer and returned the actual first
  five entries, but still invented a line count. This is a partial improvement,
  not a fully correct answer.
- Download status read actual staging entries. Filenames do not prove active
  transfers, abandoned downloads, or completed library imports.
- A protected search returned three actual release candidates. No download was
  invoked. Candidate availability does not establish release suitability.
- BopBop queried actual operations, saved `operations-note.md`, and read it back.
  An independent filesystem read matched the observation timestamp, failed count,
  and truncation flag against the captured API response.

Direct host `systemctl` failure counts differed from the sampled API count.
Collector scope and observation time must be reconciled before treating either
as equivalent ground truth. No services or display settings were changed.

### Reproducing live runs

Use an installed context with the Ice pack and movie workflow. Keep outputs
private, outside the source tree, and use a fresh output directory for each run:

```sh
python3 scripts/evaluate-ice-pack.py \
  --output ~/.bopbop/evaluations/live-baseline
python3 scripts/evaluate-ice-pack.py \
  --cases-file /path/to/private/fresh-questions.json \
  --pack-dir /path/to/baseline/ice-dashboard \
  --output ~/.bopbop/evaluations/live-fresh
python3 scripts/evaluate-live-workflows.py \
  --workspace /path/to/installed/workspace \
  --output ~/.bopbop/evaluations/live-workflows
```

Do not pass `--fixtures` for live Ice evaluation. Custom questions are JSON
triples of question, acceptable report/tool routes, and caveat substrings.
Automated screening is not an answer-accuracy grade. The workspace runner saves
answers and evidence without assigning accuracy scores; `--only note` selects
the real file-write case alone. This runner performs real operations and needs
an already configured workspace; it does not install or repair services.

Validation: Python suite **295 passed, 1 skipped**, with the existing
Starlette/httpx warning. The reusable workspace runner was itself executed for
the note case and verified the persisted file. Other workflow probes used the
same execution/guard logic before it was promoted into the reusable script.
