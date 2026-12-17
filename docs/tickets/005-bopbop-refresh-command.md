# Ticket 005 — Reload BopBop without losing the session

Status: Implemented and automatically verified on 2026-10-15; awaiting user
test ride. Full Python suite: 218 passed (one dependency deprecation warning).

## Agreed outcome

Load changes to BopBop's own code while preserving the conversation, prompt
draft, and running F10 shell. The user should be able to keep working in the
same terminal after updating BopBop.

The [original proposal](../archive/005-refresh-original-proposal.md) is historical.
The following operational defaults implement the agreed outcome.

## Implemented user workflow

1. Change BopBop code on disk, or pull an update.
2. Run `/refresh` in chat. Also support `bopbop refresh` from that session's
   F10 shell, allowing the chat draft to remain untouched.
3. Show “Waiting for the current turn to finish” if a model/tool turn is active.
   Complete the turn once, drain its events, then reload. Existing Ctrl-C can
   cancel the turn explicitly; refresh itself never silently cancels or replays it.
4. Briefly show “Reloading BopBop”, then “Refreshed” when the replacement is
   ready and session state is restored. No model request is needed.
5. Continue chatting or editing in the same shell.

`bopbop refresh` must address the owning BopBop session through an explicit
session identity inherited by the F10 shell. From an unrelated terminal,
require an explicit session target; never guess among running instances.
Repeated requests while waiting/reloading coalesce into one reload.

The first implementation covers the managed local terminal. Plain mode,
Signal, the browser service, dependency installation, and model restarts are
outside this ticket. `--force` and `--quiet` are not needed for the first slice.

## State that must survive

| State | Required behavior |
| --- | --- |
| Conversation | Preserve model messages, visible transcript, and session usage totals. Never replay previous tool calls. |
| Draft | Preserve text, cursor position, input history, and history edits. The `/refresh` command itself is not a new model message. |
| Evidence | Preserve queued attachments, retained snapshots, their IDs/provenance, and the pinned snapshot within existing retention limits. |
| Session choices | Preserve workspace, selected model, context limit, and explicitly chosen runtime options. |
| Shell | Preserve the exact tmux pane and shell process, working directory, environment, scrollback, running commands, and unsaved editor buffers. |
| Pane controls | Preserve visible/hidden state, restore focus, reconnect F5/F6/F8/F9/F10 and mouse copying, and retain original user bindings for eventual exit cleanup. |

Refresh loads updated local engine and terminal modules. It must not reset
conversation state, rebuild the shell, delete `tmp/`, flush unspecified caches,
or change unrelated sessions. Context/configuration reload is a separate
behavior; preserve the current conversation's system message and explicit
session settings unless a later feature deliberately changes them.

## Failure behavior

Validate the replacement's imports and saved-state compatibility before
handover. Report errors in chat without discarding the current usable session.
A replacement startup failure must leave the shell alive and provide a
recoverable saved session plus a clear retry path. Never claim success until
state restoration and shell control reconnection have completed.

Any serialized session data is private runtime state, outside the repository,
with restricted permissions and a versioned format. Clean up only checkpoints
owned by this refresh after a successful handover. Keep recovery data when
startup fails. Avoid pickle or executable serialized state.

## Implementation boundaries

| Owner | Work |
| --- | --- |
| `bin/bopbop` | Route `refresh`; report the target/session error clearly. |
| `bin/bopbop-local.py` | Restore messages, usage, and runtime options when starting fresh code instead of always creating a blank conversation. |
| `bin/bopbop_tui.py` | Own request/wait/reload status, capture bounded UI state, and restore it. Its current `run()` cleanup always closes the shell; distinguish reload handover from final exit. |
| `bin/bopbop_shell.py` | Transfer ownership of the existing pane, parked state, socket controls, original tmux bindings, and mouse setting. Current `close()` kills the pane and removes its socket directory; that must not happen during handover. |
| `bin/bopbop_worker.py` | Preserve per-turn lifecycle. Wait for completion and event draining before transfer; do not invent a permanent worker pool. |
| `bin/bopbop_inspector.py` | Restore retained snapshots and attachments with existing bounds and provenance. |
| `server/tests/test_refresh.py` | Add isolated process/PTY acceptance for code reload, state transfer, failure recovery, and ownership. |

Use a fresh interpreter for the new code. Rebuilding imported modules in place
would leave existing UI instances and callbacks tied to old definitions.
Choose the smallest lifecycle mechanism that can prepare the replacement,
transfer state, and recover from startup failure. Do not add a general daemon
or a server settings/cache subsystem to implement this local feature.

## Acceptance criteria

- Modify a fixture implementation while BopBop runs; refresh; demonstrate the
  new behavior in the existing terminal. Repainting the old UI is insufficient.
- Preserve messages, transcript, usage, a multiline draft and cursor, history,
  pending attachments, and a pinned snapshot across two consecutive refreshes.
- Keep shell and editor process IDs unchanged. Leave a file unsaved in vi,
  refresh through chat, then save successfully with `:wq`.
- Preserve shell cwd, exported variables, running commands, scrollback, and a
  pane hidden with F9. Recheck native mouse copy and one-press F8 capture afterward.
- Request refresh during a fixture tool call; verify it finishes exactly once
  before reload. Exercise explicit cancellation without replaying effects.
- Exercise syntax/import failure and replacement-startup failure. Preserve the
  shell and recoverable session; display a useful error and permit retry.
- Two simultaneous sessions must remain isolated. A refresh request with no
  resolvable target must fail clearly.
- Final `/exit` still closes only the owned shell, including a hidden one, and
  restores user bindings/mouse settings after any number of refreshes.
- No repository scratch files, unrelated panes, or server sessions are changed.
- Run the full Python suite required by `docs/architecture.md`, then provide a
  short user test ride. Update terminal help and documentation when implemented.

## Implementation notes

`bin/bopbop_refresh.py` owns serialization, restoration, preflight validation,
and the replacement process loop. It imports the existing local engine and
constructs its normal runtime and terminal UI; the model/tool loop is shared.
The original process remains available to restore the checkpoint if replacement
startup fails. Each new refresh replaces the active child through that same
parent, avoiding nested supervisors. Normal exit still cleans owned shell
resources. `/refresh` is a local UI command; it never enters model messages.

Runtime files live in the session's private system temporary directory
(mode 0700), with JSON checkpoints mode 0600 and schema version 1. Successful
startup removes the checkpoint; failed attempts retain it for recovery. The
F10 shell inherits `BOPBOP_SESSION` for explicit socket targeting. This feature
requires one normal restart for sessions started before it was installed.

## Verification and user test ride

Verified in real PTYs with a copied application and fixture model responses:
changed terminal and engine code loads; same-size/same-timestamp edits load;
two reloads preserve conversation, usage, draft/cursor, attachments and pinned
evidence; unsaved Vim work and the same shell survive; waiting/cancelled tools
run once; hidden panes restore; two sessions remain isolated; syntax, constructor,
and initial-render failures recover and retry. Mouse copying and final cleanup
are exercised after refresh. The F9 → F10 regression asserts that repeated
hide/reopen cycles reuse the shell and do not add a third visible column.

Checks: `server/.venv/bin/python -m pytest -q server/tests` — 218 passed;
Python compilation, `bash -n bin/bopbop`, `git diff --check`, documentation
links, and tracked/new-file privacy scans passed. Fixture responses do not
establish real-model quality; refresh itself does not need model inference.

Test ride:

1. Save current shell editor work and restart BopBop once to load refresh support.
2. F10: run `vi test.txt`, type something, and leave it unsaved.
3. F6: run `/refresh`; wait for “Refreshed”.
4. F10: verify the unsaved text remains, then save with `:wq`.
5. Leave a draft in chat; F10: run `bopbop refresh`; F6: verify the draft remains.
6. F9 then F10: verify there is one shell beside chat.
