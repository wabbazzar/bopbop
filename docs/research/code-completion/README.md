# Vim completion research

Ticket [004](../../tickets/004-completion-model-research.md), evaluated 2026-10-16.
Read [the findings](report.md) before interpreting the measurements.
This directory retains research evidence and a compatibility entry point.
For ordinary use, install the [native Vim package](../../vim-completion.md) once;
the manual sourcing instructions below are only for the original test ride.

## Try it in F10

From the repository shell:

```sh
vi tmp/completion-ride.py
```

Inside Vim, while its working directory is the repository root:

```vim
:source docs/research/code-completion/prototype.vim
```

**Press `i` to enter Insert mode.** Type these two lines, leaving the cursor after
a space following `return`:

```python
def add(a, b):
    return
```

Stay in Insert mode:

1. Press **Ctrl-X**, then **Ctrl-U** to request a suggestion.
2. Gray ghost text previews the suggestion, including multiple lines. Press
   **Ctrl-Y** to insert the whole displayed block, or **Ctrl-E** to dismiss it.
3. Press **Escape**, then type **`:wq`** and Enter to save and exit normally.

When you explicitly request a completion, Vim shows `Requesting local completion...`.
Full Vim shows this in a temporary notification so completion-mode text cannot
overwrite it. An empty model response or failed request produces a notification. To inspect
the last result, press Escape and run `:BopCompleteStatus`. If that command is
unknown, the prototype has not been sourced in this Vim buffer. After updating
the prototype, run the `:source` command again in an already-open Vim.

Vim may indent automatically after the function definition. Use four spaces total
before `return`; do not add another four if Vim already inserted them.

Only the current buffer is enabled. Normal `yy`, `p`, Tab, and BopBop's F keys
keep their existing meanings. Accepted text goes into the file; it does not
attach anything to chat. F8 still explicitly attaches the visible shell screen.
No vimrc is changed. Vim needs `+job`, `+channel`, `+timers`, and virtual text
properties (supported by the installed Vim 9.1).

## Automatic suggestions and visible keys

In **Insert mode**, press **Ctrl-G**, release it, then press lowercase **a** to
switch automatic suggestions ON or OFF. The key guide at the bottom of Vim shows
the setting. Alternatively, press Escape and run `:BopCompleteAuto`.

With Auto ON, pausing for 150 ms requests a suggestion. The gray preview stays
until accepted, dismissed, or invalidated by editing/moving/leaving Insert mode.
It is virtual text: it is not saved, yanked, or part of the undo history. Ctrl-Y
inserts the displayed block without reindenting it; one normal `u` undoes that
acceptance. The output is bounded to the first 12 lines of the model's 64-token
response. Only the displayed block is accepted; this can be a partial statement.

Ctrl-E dismisses the suggestion **for the unchanged current line**, including
when returning to Insert mode there. Editing that line allows a new suggestion;
Ctrl-X Ctrl-U explicitly overrides dismissal. Requests do not repeat while idle.
Turning Auto off cancels pending work and clears the preview.

The persistent Vim status line shows **INSERT**, request/accept/dismiss/toggle
keys, and Auto ON/OFF. **INSERT+** means a preview is available. Narrow panes use
`^` for Ctrl (`^X^U` means Ctrl-X then Ctrl-U). In Normal mode, the guide explicitly
says to press `i` before using suggestion keys. The guide replaces the active
Vim window's status line while enabled, restoring it when leaving that buffer
or disabling the experiment.

To disable everything in this buffer, press Escape and run:

```vim
:BopCompleteOff
```

This cancels work and restores previous buffer mappings, `completefunc`, and the
status-line settings. Ctrl-Y/Ctrl-E are intercepted only during a request/preview
as needed; normal Vim behavior returns afterward. The request and auto-toggle
mappings are scoped to the enabled buffer. Auto starts OFF. Sourcing again resets
it to OFF; each new file still needs explicit sourcing. Nothing is installed in
normal sessions automatically.

For a multiline suggestion inserted in the middle of an existing line, Vim's
virtual preview leaves the original remainder on that line. Acceptance moves
that preserved remainder after the last inserted line. The file content is never
hidden or overwritten to simulate the preview.

For a labeled comparison, set one of these before sourcing again:

```vim
:let g:bop_research_model = 'qwen2.5-coder:1.5b-base'
:let g:bop_research_model = 'gpt-oss:20b'
:let g:bop_research_model = 'starcoder2:3b'
```

Use one model at a time. The helper calls local Ollama directly; a request sends
up to 80 nearby lines on either side, capped to 3,000 prefix characters and
1,000 suffix characters. It does not search files, run tools, or send chat history.
Those character limits are not an exact token budget. The Ollama context is 2,048
tokens. The ghost preview can display multiple lines; the original benchmark
continues scoring first-line candidates so historical measurements stay comparable.
No model or timeout fallback silently switches providers.

User feedback established that the request keys must be used in Insert mode.
The user then authorized multiline previews, visible hints, and an auto toggle.
Updated test ride: compare responsiveness, accept/dismiss a few
suggestions in your own Python/TypeScript/Svelte files, and report which felt
useful or intrusive. The report's acceptance judgments are evaluator judgments,
not your feedback.

## Reproduce measurements

Requires Python 3.11+, local Ollama, installed npm dependencies (for compilers),
and the three model tags below. Downloads consume about 2.7 GB beyond GPT-OSS.
Run while Ollama is idle: the runner refuses to start with resident models,
loads/unloads benchmark models, and returns them to the unloaded state.
It does not change Ollama service settings or user configuration.

```sh
ollama pull gpt-oss:20b
ollama pull qwen2.5-coder:1.5b-base
ollama pull starcoder2:3b
python3 docs/research/code-completion/benchmark.py
python3 docs/research/code-completion/analyze.py
python3 docs/research/code-completion/supplement.py
server/.venv/bin/python -m pytest -q server/tests/test_completion_research.py
```

The analyzer executes the recorded **synthetic** Python/TypeScript fixture code;
review changed candidates before rerunning it. It is not a sandbox for arbitrary
model outputs. The TypeScript VM and subprocess timeouts limit hangs only.

For the separately opt-in real-model Vim timing/save test (Ollama must be idle):

```sh
BOP_RESEARCH_LIVE=1 \
BOP_RESEARCH_TIMINGS=tmp/completion-research/ghost-vim-timings.json \
server/.venv/bin/python -m pytest -q server/tests/test_completion_research.py -k live
```

`BOP_COMPLETION_URL` can explicitly select an isolated Ollama-compatible fixture
server for tests; the default is `http://127.0.0.1:11434`.

## Artifacts

- `fixtures.json`: frozen before measurement, 12 development and 6 held-out holes.
- `benchmark.py`: exact prompts/options, streaming measurements and contention.
- `results.json`: 171 requests plus 12 chat/contention trials; model digests,
  templates, placement, outputs, and raw timing counters. Initial run did not
  collect `prompt_eval_cached_count`; supplemental requests do.
- `analyze.py`, `validate.mjs`, `analysis.json`: nearest-rank p50/p95,
  Python checks, strict TypeScript typechecking/behavior checks, Svelte compiler,
  and conservative candidate judgments. Quality uses the first warm repetition.
- `supplement.py`, `supplement.json`: repeated-prefix/process overhead probes.
- `prototype.vim`, `vim-timings.json`: contained editor behavior and six real
  request-to-menu callback timings, including context collection/helper startup.
- `server/tests/test_completion_research.py` (at repository root): real Vim/F10
  fixture checks and the separately enabled real-model ride.

Results contain synthetic source only. Model weights stay in Ollama's storage;
private diagnostic output stays in ignored `tmp/completion-research/`.
