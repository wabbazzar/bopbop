# 6. Optional code completion in ordinary Vim

Status: User authorized the UI slice on 2026-10-16: multiline ghost previews,
persistent key hints, and a toggle for automatic suggestions with dismissal.
The user subsequently approved installation for ordinary Vim anywhere. The native
package installer and standalone runtime are implemented; automatic requests
still default OFF. Broader model quality work remains proposed.
[Installation and controls](../vim-completion.md). [Evidence](../research/code-completion/report.md).

## Intended experience

In the F10 shell, the user runs `vi file.py` normally. An explicitly enabled
completion integration can suggest code in that Vim buffer. Ctrl-X Ctrl-U
requests, Ctrl-Y accepts, Ctrl-E dismisses. `yy`, `p`, Tab, `:wq`, tmux selection,
and F5/F8/F9/F10 keep their current behavior. No additional pane or chat context
attachment is created. Enablement and installation must be explicit and reversible;
do not edit the user's vimrc silently or resurrect the retired Neovim integration.

## Current UI slice and remaining integration work

- Qwen2.5-Coder 1.5B Base Q4_K_M over local Ollama FIM, independent of chat/tool
  execution. Pin/record the evaluated digest, and validate downloaded model identity.
- Explicit requests by default; Ctrl-G then lowercase a toggles automatic mode.
  Up to 12 lines appear as gray Vim virtual text. Ctrl-Y accepts the preview;
  Ctrl-E suppresses another suggestion on the unchanged current line. A new
  explicit request overrides suppression. The status line always names the mode
  and controls. Leaving Insert mode hides the preview; no extra pane is created.
- Current-buffer prefix and suffix only, tokenizer-aware bounded context with
  room for output. Initial target 2,048 tokens and at most 64 output tokens.
  No disk search, cross-file retrieval, or external provider fallback.
- One request in flight. Cancel on buffer edit, cursor move, leaving Insert mode,
  changing buffers, or disable. Validate buffer ID, change tick, cursor, request
  generation before display. Verify actual server cancellation/queue behavior.
- Bound multiline generation; preserve whitespace and suffix bytes.
  Reject unsuitable output instead of guessing at brace/code repairs. Add a
  fresh development corpus and untouched held-out Svelte/abstention cases.
- Clear loading/unavailable feedback, short bounded timeout, and a disable command
  that cancels work and restores prior buffer configuration. Plain Vim continues
  working without a model. No automatic downloads during typing.
- Keep model residency intentional. Test concurrent GPT-OSS chat at configured
  context limits. Avoid evicting unrelated models or restarting Ollama.

## Gates

1. Run the research benchmark against the new implementation, preserving old
   results as historical evidence. Report cold/warm end-to-end p50/p95, quality,
   abstention, suffix overlap, memory and chat contention. Target remains warm
   p95 under 500 ms if 150 ms automatic debounce is later proposed. Current
   prototype measured 545 ms for that path and does not pass this target.
2. Real Vim in F10: accept/dismiss, multiline buffer, Unicode byte columns,
   suffix preservation, normal yank/paste/save/quit, undo, cancellation, cursor
   movement, buffer switch, model timeout/disconnection, disable/re-enable, and
   coexistence with existing user completion settings. Keep exactly one shell pane.
3. Full Python suite, whitespace and leak checks; update terminal usage and key
   hints only for deliberately changed controls. Keep root clean and follow
   repository philosophy. Production code belongs with its owner, not in research.
4. User test ride and explicit acceptance before enabling anything automatically.
   A later automatic mode needs new held-out quality evidence and complete
   debounce/context/helper/render timings, not HTTP first-token numbers alone.

## Open decision for the user checkpoint

The requested multiline preview, auto toggle, and key guide are implemented in
`docs/research/code-completion/prototype.vim`. Next user checkpoint: try those
controls in normal Vim inside F10. Production installation, tokenizer-exact
context budgeting, revised model-quality evaluation, and cross-file context are
not part of this UI change. The historical 545 ms timing is not a fresh
measurement of the ghost-preview implementation.

## UI slice verification

- 13 focused real-terminal completion tests passed; one opt-in timing benchmark
  skipped. Two separate normal-Vim live-Qwen rides accepted multiline blocks.
- Verified ghost line order/gray styling, accept/dismiss, unchanged file before
  acceptance, single undo, suppression across Insert-mode re-entry, explicit
  retry, Unicode/suffix preservation, buffer switching, and mapping/guide restore.
- Full suite: 232 passed, one live benchmark skipped, one existing refresh test
  failed waiting for a transient status message and passed on targeted rerun.
- Whitespace, leak, and local-link checks passed. User test ride remains pending.
