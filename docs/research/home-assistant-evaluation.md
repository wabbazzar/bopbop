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
workspace file reads, and conversation history. Simulated: every media, router,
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
