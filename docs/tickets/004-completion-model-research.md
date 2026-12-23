# 4. Research models for fast code completion

Status: Research and contained prototype implemented 2026-10-16 for Vim inside F10.
Awaiting user test ride and follow-up decision.
Research/evaluation deliverable; normal Vim and BopBop controls remain unchanged.

Target fixed before benchmarking: warm p95 first useful suggestion under 500 ms,
including a proposed 150 ms debounce. Prototype is opt-in, buffer-local, and
uses normal Vim completion acceptance; no normal-session auto-completion is enabled.

## Question

Is the installed GPT OSS model appropriate for fast inline code suggestions, or
should BopBop use a separate model and inference path for that interaction?
Assess the training objective and supported inference format directly. Do not
assume chat instruction tuning, post-training or a model's parameter count
establishes suitability for code completion.

## Research and evaluation scope

- Consult primary model cards, training reports and serving documentation.
  Distinguish causal continuation, fill-in-the-middle (FIM) training with prefix
  and suffix, chat/instruction post-training, and edit/diff objectives. Determine
  which capabilities are documented for GPT OSS versus merely promptable.
- Compare GPT OSS as an explicit baseline with at least two viable local code
  completion models. Verify licenses, downloadable weights/quantizations,
  supported templates, serving compatibility and fit on this machine before
  proposing a candidate. Record sources and versions; avoid paid services.
- Keep completion separate from the agent tool loop. Evaluate a selected prefix
  and suffix, bounded repository context, short output, cancellation and stale
  result rejection. Do not run tools on each keystroke.
- Build a reproducible fixture corpus covering the languages actually used in
  this workspace, including Python, TypeScript and Svelte when applicable.
  Include mid-function holes, imports, identifiers, indentation, suffix overlap,
  comments and cases where abstaining is better. Keep a held-out set.
- Report warm/cold p50 and p95 first-visible-suggestion and total latency,
  output speed, memory/VRAM residency and cache behavior. Measure contention
  with the chat model and any model loading/unloading cost. User-visible latency
  includes debounce and context gathering, not just token generation.
- Evaluate syntax/compilation, relevant tests, suffix preservation, duplication,
  useful accepted characters and manual accept/reject judgments. Report exact
  match only where meaningful. A fast incorrect suggestion is not a success.
- Set a proposed interactive latency target before benchmarking (initial target:
  warm p95 first useful suggestion under 500ms for short completions), then report
  measured feasibility. This target is not a promised result.
- Prototype only enough editor behavior to test debounce, explicit invocation,
  cancellation and stale-buffer rejection. No automatic suggestion feature is
  enabled in normal BopBop as part of this ticket.

## Deliverables and acceptance

1. A sourced comparison explaining training/inference fit, including what is
   unknown about GPT OSS. Separate evidence from assumptions.
2. A repeatable benchmark runner, public-safe fixtures, environment/settings,
   result table and representative successes/failures. Store downloaded weights
   and private logs outside git.
3. A recommendation: model, serving path, context budget, debounce/cancel policy,
   fallback and resource tradeoffs; or an explicit finding that available options
   do not meet the target.
4. A proposed follow-up implementation ticket sized from the evidence.

## User test ride

Let the user compare a few labeled or blinded completion candidates in the
contained prototype. Record responsiveness and acceptance feedback. Present the
recommendation and proposed follow-up; implementation of automatic suggestions
is a subsequent decision.

## Findings and handoff (2026-10-16)

- [Sourced report and measurements](../research/code-completion/report.md).
- [Reproduction and Vim test ride](../research/code-completion/README.md).
- Compared installed GPT-OSS with Qwen2.5-Coder 1.5B Base and StarCoder2 3B;
  18 frozen fixtures, three warm repetitions and three unloaded trials per model.
- Recommend Qwen for opt-in explicit requests. Real Vim request-to-menu p95 was
  395 ms; with proposed 150 ms debounce, 545 ms misses the preset target.
  Svelte delimiter errors and weak abstention also prevent recommending default
  automatic suggestions. The small held-out set is not production validation.
- Real Vim inside F10 verified accept/dismiss, saving, yanking/pasting, preserved
  suffix, invalidation on edit/movement, and debounce. A separate real-Qwen ride
  accepted and saved a completion. Normal BopBop/Vim configuration is unchanged.
- [Ticket 006](006-vim-code-completion.md) proposes the next implementation slice;
  it is not started. User acceptance/responsiveness feedback is still pending.

### Test-ride feedback: missing suggestion (2026-10-16)

The user reported nothing appeared with Ctrl-X Ctrl-U. Earlier live validation
used a prefilled file and `vim -Nu NONE`, which did not cover the instructions'
normal-config/new-file workflow. Added actual attached-client Ctrl-X/Ctrl-U
coverage with normal `vi`, typed new files, three terminal widths, and the
reported malformed function definition. Six live-Qwen cases displayed and
accepted suggestions. The user's missing-menu symptom remains unreproduced;
the syntax typo alone did not prevent a model completion.

Fixed silent feedback: requests now show a pending message; empty output,
model/request errors, and helper startup/exit failures report a visible message.
`:BopCompleteStatus` exposes the last status. Instructions explain re-sourcing
an open buffer and automatic indentation. The user's scratch file was preserved.

Follow-up checks: 230 Python tests passed, one opt-in live benchmark skipped;
normal-Vim live rides passed separately. Whitespace/leak checks passed. Awaiting
the user's result from the new diagnostic status to identify their specific failure.


### User resolution and next UI slice

The user identified that the original missing suggestion came from not being in
Insert mode. On 2026-10-16 they approved multiline previews, persistent in-editor
key hints, and an automatic-suggestion toggle with dismissal. See ticket 006 and
the updated prototype instructions. The model benchmark remains historical;
its single-line quality/latency measurements are not relabeled as new results.
