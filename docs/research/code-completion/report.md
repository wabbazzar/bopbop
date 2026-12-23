# Completion inside Vim in F10

Evaluated 2026-10-16. Ticket [004](../../tickets/004-completion-model-research.md).

## Recommendation

Use **Qwen2.5-Coder 1.5B Base, Q4_K_M, through a separate local Ollama FIM
request** for a small, opt-in, explicitly invoked Vim completion feature.
Keep GPT-OSS for chat. Do not enable automatic suggestions by default yet.

The complete user-visible path did **not** meet the target established before
benchmarking: warm p95 under 500 ms including 150 ms debounce. Qwen's synthetic
HTTP results look promising, but the real Vim test measured 395 ms p95 to the
menu callback; adding the proposed debounce gives **545 ms**. Quality also needs
work: only 2/6 held-out Qwen candidates were acceptable under this fixture rubric.
This is sufficient evidence for an explicit-request prototype, not a claim of
production-quality autocomplete. [Proposed follow-up](../../tickets/006-vim-code-completion.md).

## Training and inference fit

| Model evaluated | Documented objective / format | License / local artifact | Interpretation |
| --- | --- | --- | --- |
| GPT-OSS 20B | Reasoning/agent model, Harmony conversation format; low/medium/high reasoning | Apache 2.0; installed MXFP4, 13.79 GB | Use chat API with low thinking as a baseline. The reviewed documentation does not establish a FIM training/inference contract. A prompt requesting missing code is not evidence of FIM training. |
| Qwen2.5-Coder 1.5B **Base** | Causal pretraining including FIM, distinct from instruction post-training; explicit prefix/suffix/middle tokens | Apache 2.0; Ollama Q4_K_M, 0.986 GB | Direct infilling is a documented use; use the base tag, not the default instruction model. |
| StarCoder2 3B | Causal code decoder trained with FIM; not an instruction model | BigCode OpenRAIL-M v1; Ollama Q4_0, 1.710 GB | Viable direct infilling alternative, but this quantization/serving/prompt combination performed poorly here. |

Sources reviewed: [GPT-OSS model documentation](https://developers.openai.com/api/docs/models/gpt-oss-20b)
and [Harmony training/format guide](https://developers.openai.com/cookbook/articles/openai-harmony);
[Qwen base model card](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B/raw/main/README.md)
and [Qwen technical report, sections 2–4](https://arxiv.org/html/2409.12186v3);
[StarCoder2 model card](https://huggingface.co/bigcode/starcoder2-3b/raw/main/README.md).
The StarCoder2 card contains conflicting language-coverage statements; no Svelte
support guarantee is inferred from them. OpenRAIL-M is a different license with
conditions, not an Apache-equivalent label.

Registry artifacts/templates: [Qwen tag](https://ollama.com/library/qwen2.5-coder:1.5b-base),
[StarCoder2 tag](https://ollama.com/library/starcoder2:3b). Full local digests,
quantization details, and installed templates are preserved in `results.json`.
StarCoder token spellings were also checked against its
[upstream special-token map](https://huggingface.co/bigcode/starcoder2-3b/raw/main/special_tokens_map.json).

FIM rearranges a source prefix and suffix so the model predicts the missing
middle. Ordinary causal continuation has no explicit suffix contract; chat
instruction tuning asks the model to follow a request; edit/diff prediction is
a different interface again. This experiment evaluates inserted text, not
patch generation. No reviewed evidence establishes a native diff objective for
these exact base artifacts. Model size alone does not answer this question.

## Method and limits

- Ollama **0.30.10**, Vim **9.1** with jobs/channels/timers, Linux AMD GPU setup
  exposing approximately 15.92 GiB discrete VRAM plus 2 GiB on another adapter.
  `/api/ps` supplies placement, not a whole-system peak GPU measurement.
- Initially no models resident. All benchmark-owned models unloaded at the end.
  Two small models were downloaded; no service configuration changed.
- 18 synthetic fixtures: Python, TypeScript, Svelte; imports, identifiers,
  indentation, mid-function holes, comments, suffix boundaries, and abstention.
  12 development / 6 held-out. Corpus hash is recorded. No prompt/model tuning
  was performed after examining held-out output. This tiny, simple corpus is
  not representative of large repository edits or unknown APIs.
- Three warm repetitions per fixture/model (54/model); three cold trials/model
  on the same Python add fixture. Cold means explicitly unloaded model, **not**
  cold OS disk cache. Nearest-rank p95 with three trials is just the maximum.
- Temperature 0, seed 42, 2,048 context, 64 output tokens. Prefix/suffix bounded
  to 3,000/1,000 characters. No cross-file retrieval or agent tools. The extra
  context probe adds bounded synthetic source comments, not real repository
  symbol resolution. Character caps cannot guarantee a tokenizer-exact budget.
- Qwen raw format: `<|fim_prefix|>PREFIX<|fim_suffix|>SUFFIX<|fim_middle|>`.
  StarCoder raw format: `<fim_prefix>PREFIX<fim_suffix>SUFFIX<fim_middle>`.
  Stops and exact requests live in `benchmark.py`. Raw mode ensures FIM even
  for an empty suffix and avoids the StarCoder registry template's appended
  `<|end_of_text|>` spelling. These results do not compare every possible template.
- GPT-OSS uses `/api/chat`, `think: low`, explicit code-only instructions, and
  Ollama's installed Harmony template. Its 64-token allowance includes reasoning:
  18/54 warm requests hit the limit. This deliberately short-completion budget
  disadvantages reasoning; results do **not** show its unconstrained coding ability.
- First content token is recorded separately; it is **not** a useful suggestion.
  The prototype waits for the bounded response and presents only its first line.
  It can therefore waste time generating text that is never displayed.

Ollama's [generate API](https://docs.ollama.com/api/generate) documents raw mode,
suffix input, keep-alive/unload and timing counters. Network/request time is
measured with a monotonic client clock; server nanosecond counters remain in
raw results. Analysis/thinking text is never presented as a completion.

## Latency and residency

All times below are milliseconds, p50 / p95. HTTP totals include preparation,
but exclude Vim/helper startup and debounce. First-token statistics exclude
responses without content; see the raw failures rather than treating them as fast.

| Model | Warm first content token | Warm complete response | Cold first content token | Cold complete response | Warm median output tok/s | Isolated VRAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT-OSS | 705 / 925 | 794 / 991 | 4,385 / 9,701 | 4,414 / 9,730 | 107 | 11.86 GiB |
| Qwen | 115 / 133 | 143 / 325 | 754 / 1,544 | 909 / 1,718 | 251 | 1.03 GiB |
| StarCoder2 | 55 / 99 | 392 / 522 | 676 / 1,672 | 701 / 1,698 | 184 | 1.69 GiB |

Adding debounce alone gives warm full-response p95 of 1,141 / 475 / 672 ms.
Conditioned on acceptable nonempty candidates, projected p95 is 1,084 / 420 /
260 ms respectively. That conditional number hides failures: StarCoder's few
successful cases are fast while most cases are unacceptable.

Qwen's real F10/Vim Python test used an empty suffix and six warm repetitions:
menu-callback p50/p95 **390/395 ms**, request portion about 361–367 ms, helper
and editor overhead about 27–28 ms. With 150 ms debounce, **540/545 ms**.
These are measured callback timings, not physical display/keystroke measurements;
terminal paint can add delay. Different suffixes change stopping behavior, which
explains why this case is slower than many HTTP fixtures. No end-to-end under-
500-ms claim is warranted.

The supplemental fresh-helper probe reports 316–324 ms warm for a repeated tiny
prefix, and 176–182 ms for a repeated longer prefix after its first request.
Outputs/stopping differ, so these are not a controlled cache-speedup ratio.
`prompt_eval_cached_count` was absent in this installed server's supplemental
responses. Prompt-evaluation duration alone does not establish cache hits.
The repeated-prefix data is observational; no cache-hit rate is claimed.

Cold median/p95 server load counters: GPT-OSS 3,882/9,029 ms, Qwen 729/1,495 ms,
StarCoder2 650/1,637 ms. Even warm responses report nonzero load/setup counters;
those are not proof of weight reloads. Keep-alive is five minutes in the prototype.
Unloading was requested and verified by the next experiment's empty-residency
check; standalone unload latency was not separately timed.

### Concurrent chat

Three trials per condition, same short chat request, GPT-OSS context set to
16,384 and output budget 192. Completion starts 100 ms after launching chat.
This measures overlap, not a saturated queue or a long conversation.

- **Qwen:** warm chat-only trials took 1,797/1,811 ms; overlapping trials
  1,933/1,922/1,877 ms. Completion took 156/130/130 ms. Both models remained
  fully in VRAM at the observed snapshots (about 12.9 GiB combined).
  The first chat-only load took 6,010 ms and is not used as the warm comparison.
- **StarCoder2:** chat-only 1,901/1,873/1,787 ms; overlapping
  6,175/1,962/2,174 ms. Completion took 446/123/1,439 ms. The first post-trial
  snapshot lacked StarCoder2; later snapshots showed partial GPU residency
  (1.09 GiB of a 2.72 GiB allocation). Placement/load instability is a concrete
  concern here. This does not establish an exact scheduler eviction sequence.

## Quality and manual review

First warm repetition only, 18 candidates/model. Three repetitions are not 54
independent quality examples. Python syntax plus assertions; strict TypeScript
compilation plus fixture checks; Svelte compilation without a browser runtime.
The TS compiler is isolated from ambient project `@types`. Svelte compilation
can accept semantically wrong object expressions, so compile success is insufficient.
All 54 candidate strings were reviewed against their gaps and expected behavior.

| Model | Syntax/compiler pass | Accepted dev | Accepted held-out | Correct abstention | Useful candidate characters |
| --- | ---: | ---: | ---: | ---: | ---: |
| GPT-OSS | 12/18 | 7/12 | 4/6 | 3/3 | 44 |
| Qwen | 16/18 | 9/12 | 2/6 | 1/3 | 135 |
| StarCoder2 | 8/18 | 5/12 | 1/6 | 0/3 | 61 |

Accepted counts include correct abstentions. Character totals sum nonempty
acceptable insertions, not actual user keystrokes saved. Qwen's longer list-
comprehension answer inflates that count relative to `sum(prices)`.
Machine-readable candidate judgments and diagnostics are in `analysis.json`.
Its suffix-overlap boolean is a simple substring diagnostic, not a reliable
measure of all duplicate punctuation; manual examples below are authoritative.

Representative judgments:

- All three: `a + b` in Python/TypeScript addition — accept.
- Qwen: correctly indented `result.append(value)` and the empty-array-safe
  maximum expression — accept. GPT-OSS used wrong indentation / returned empty.
- Qwen: `sum([price for price in prices])` — accept, though unnecessarily verbose.
- Qwen: `{name}` inside an already-open Svelte `{…}` expression — reject;
  duplicated braces change the expression. `visible}` duplicates the closing
  delimiter. `{count}` has the same object-expression problem.
- GPT-OSS: `{title}` for the button title expression — reject despite compilation.
- Qwen: appends `print(identity(10))` to a complete function — reject; failed abstention.
- StarCoder2: `Patht.txt', 'w') as f:` for the import and unrelated Angular code
  appended to TS expressions — reject. 33/54 warm requests hit the token cap.
- Both small models inferred filtering rather than trimming for `clean(value)`.
  Reject against the fixture contract, but the prefix is underspecified; this
  single result is not strong evidence about instruction-following quality.

Insertion preserves the original suffix bytes. That does not guarantee semantic
compatibility or prevent the model repeating suffix delimiters. There was no
post-hoc brace repair, output cleaning, or held-out prompt tuning.

## Editor behavior and next decision

Two isolated real Vim/F10 tests passed: explicit request, no insertion before
acceptance, Ctrl-Y/Ctrl-E, normal `yy`/`p`, `:wq`, unchanged suffix, cancellation
on edit/cursor movement, and one debounced request after rapid typing. A separate
real-Qwen test accepted and saved `a + b`. Existing controls and pane ownership
are untouched; no normal-session completion feature is installed.

Jobs are killed on invalidation; results additionally require matching buffer,
change tick, cursor, Insert mode, and request generation. This verifies local
cancellation/stale rejection. It does not establish how promptly Ollama stops GPU
work after a disconnected HTTP client. A production queue needs that check.

Follow-up defaults: explicit invocation, Qwen base, local FIM, bounded current-
buffer context, one in-flight request, cancellation on changes, user-controlled
acceptance. Fail closed to ordinary Vim when unavailable. Improve first-line
stopping and suffix handling on a fresh development corpus, then test a newly
held-out set and real user files before deciding on automatic suggestions.
Do not send keystrokes through the chat tool loop or silently attach code to chat.

**User feedback is pending.** [Test-ride instructions](README.md#try-it-in-f10)
are ready. No recommendation or automated pass substitutes for that checkpoint.

## Verification

- Full Python suite: **222 passed, 1 skipped** (the opt-in live-model test),
  one existing Starlette/httpx deprecation warning.
- Explicit live-model test: **1 passed**, actual Qwen completion accepted and saved
  inside Vim in F10; six menu-callback measurements recorded.
- `git diff --check`, tracked leak scan, and separate new-file leak/whitespace/
  local-link checks passed. Ollama ended with no resident models.
- No browser source changes in this ticket; browser checks were not run.


### Follow-up: missing-menu report

The user reported no visible suggestion. New attached-terminal rides used normal
`vi`, freshly typed files, physical Ctrl-X/Ctrl-U bytes, three widths, and both
valid and malformed function definitions. Six live-Qwen cases passed; the original
user symptom remains unreproduced. The scratch file itself was not modified.

The initial attempt to show errors with `echo` failed two new acceptance tests:
Vim's completion-mode message overwrote them. Temporary Vim notifications now
show pending/empty/failed requests, with `:BopCompleteStatus` retaining the last
state. Both feedback tests passed after that change; two additional narrow-terminal
live-Qwen rides also passed. Existing historical latency data has not been rerun
or relabeled as measurements of the diagnostic update.

Final follow-up verification: **230 passed, 1 skipped**, with the same existing
Starlette/httpx deprecation warning. Whitespace and leak checks passed. The
skipped live benchmark was supplemented by the explicit live rides above.

## User-authorized ghost preview slice

The user subsequently confirmed that the missing-menu attempt was made outside
Insert mode. They then approved multiline previews, visible keys, and an auto
suggestion toggle. The prototype now renders up to 12 lines with gray Vim text
properties. Ctrl-Y inserts the displayed block; Ctrl-E suppresses suggestions on
the unchanged current line; explicit requests override suppression. Ctrl-G then
lowercase a toggles 150 ms automatic requests, initially OFF. An active-window
Vim status line explains Insert mode, controls, and the toggle state. No user
vimrc, shell pane ownership, or BopBop function-key binding was changed.

Real terminal tests cover preview line order/color, no saved text before
acceptance, persistent idle display, multiline insertion, single undo,
dismissal/re-entry suppression, explicit retry, Unicode/suffix preservation,
buffer switching, and restoration of existing mappings/status line. Normal-Vim
live-Qwen rides at a narrow terminal width accepted and saved multiline blocks.
These test interaction behavior, not a new model-quality or latency evaluation.
The original benchmark still scores first-line candidates; its results above
remain historical. The updated prototype uses the full bounded model response.

The full suite run had **232 passes, 1 skipped live benchmark, and 1 failure** in
`test_reload_code_preserves_shell_draft_context_and_vim`: the file snapshot was
visible but its transient ready message had been replaced by turn completion.
That unchanged refresh test passed on a targeted rerun. The existing dependency
deprecation warning remains. No unrelated refresh code/test changes were made.

Final focused verification: **13 completion tests passed, 1 opt-in live benchmark
skipped**. Two separate live normal-Vim multiline rides passed. Final multiline
interaction checks were rerun after cleanup/status refinements. Whitespace,
tracked/new-file leak checks, and local documentation links passed.


## Standalone installation follow-up (2026-10-16)

The runtime now lives in `bin/bopbop_completion.{py,vim}`, with an explicit
native package installer in `scripts/install-vim-completion.py`. Research uses
the same transport; the old Vim source path is a compatibility shim.

A fresh residency probe did not reproduce earlier full GPU co-residency.
GPT-OSS at 16K context reported 15,626,676,468 bytes total and 11,900,173,680
bytes VRAM. Loading Qwen concurrently reported 1,126,642,482 bytes total but
only 78,810,972 bytes VRAM. Vulkan logs confirmed zero of its 29 layers offloaded:
Qwen weights were on CPU, with a GPU compute buffer. The cold completion took
4,544 ms including fitting/loading. The discrete GPU was an AMD Radeon RX 9070
XT (16 GiB class); reported VRAM use during the GPT load was about 14.89 GiB.
The difference from the earlier placement is not fully diagnosed. Treat the
older 13.85 GB combined full-GPU measurement as historical, not a guarantee.
No Ollama configuration or unrelated service was changed.

Verification after extraction/installation: full Python suite **235 passed,
1 skipped** (opt-in live experiment), with one dependency deprecation warning.
A separate live PTY ride used the installed package, actual user Vim config,
and a temporary directory outside the repository: request, multiline acceptance,
and `:wq` save passed against local Qwen. Native-package fixture tests cover
second-file activation, disable/re-enable, update/removal and preservation of
local package edits. Whitespace, tracked/untracked leak scans, and current
documentation links passed.
