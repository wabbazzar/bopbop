> Historical: retired on 2026-10-15. See ../terminal.md for current behavior.

# Current work and open decisions

Updated 2026-10-15. This is a handoff note, not an implementation specification.
Confirm it against the current conversation and code before acting.

## Terminal workbench direction

The user wants a persistent shell in the terminal's side pane: browse files,
run commands, and explicitly capture useful output into the next model request.
They want to avoid starting with `/editor` and choosing a file each time.
Desired exploration includes a key to enter Vim-style selection over the
current terminal view, attaching a selection, and capturing the whole view.

The user resumed implementation after repository onboarding. The implementation
uses F10 / `/terminal` for a persistent Neovim terminal in the existing workbench.
F7 remains pin; F8 attaches selections. Esc enters output navigation, `v/V`
selects, and `i` resumes command input. F11 captures retained scrollback plus
the screen, bounded by the existing eight-attachment / 32 KB limit. Neovim owns
the shell process and 10,000 lines of scrollback. In tmux it appears beside chat;
outside tmux the existing same-terminal editor fallback applies.

These are implementation defaults, awaiting user test ride. The earlier F7
preference question was unanswered. Ctrl-B remains unchanged to avoid conflicting
with existing reader navigation and tmux prefixes.

Verification: the Python suite passed with 227 tests and two opt-in live-model
tests skipped. Real tmux/Neovim tests cover shell cwd/environment retention,
explicit selected/all-output attachment through a fixture model, shell restart,
and source-buffer/undo preservation. A PTY test covers the same-terminal fallback.
Capture validation tests cover byte limits, malformed metadata, and attachment
count limits. No real-model quality claim follows from these fixture tests.

## Existing behavior to preserve or deliberately revise

| Key | Current behavior |
| --- | --- |
| F2–F5 | Tool docs, result/review, model request context, source file |
| F6 | Change focus; switch chat/workbench when connected |
| F7 | Pin/unpin the evidence snapshot |
| F8 | Attach selected inspector body lines (current line if no selection); in Neovim, selected source/evidence |
| F9 | Hide/reopen the inspector or workbench |
| F10 | Open/return to the persistent shell |
| F11 (shell) | Attach all retained output |

Inspector attachments accompany the next question; opening a view does not
send it. Existing Neovim workbench buffers retain unsaved changes and undo.
See [Neovim](neovim.md), [architecture](../architecture.md), and README's
“Inspecting evidence and context” section before extending this flow.

Relevant owners are `bin/bopbop_tui.py`, `bin/bopbop_workbench.py`,
`bin/bopbop_editor.py`, `bin/bopbop_inspector.py`, and
`editor/nvim/lua/bopbop/workbench.lua`, and `editor/nvim/lua/bopbop/terminal.lua`.
Tests in `server/tests/test_tui.py` and
`server/tests/test_workbench.py` drive actual terminal/editor keystrokes.

The [ticket index](../tickets/README.md) records ticket 3 as implemented and awaiting
its user test ride before ticket 4's completion-model research. This shell idea
does not itself mark that checkpoint accepted or authorize ticket 4.

## Current feedback round

The user requested bare `/editor` as an alias for F10, wrapped long prompts,
a single closable F1 help view, consistent function-key hints, and closing the
owned side pane when BopBop exits. The implementation keeps `/editor PATH` and
the optional `/editor ` file browser. Function keys stay in the header in chat
and Neovim. F1 reuses one help view; prompt input grows to six rows then scrolls
vertically. Exit cleanup targets only the session-owned tmux pane, parked or
visible, leaving unrelated panes intact.

Read [vocabulary.md](../vocabulary.md) every session; user-facing terminology is
“side pane,” “shell,” “editor,” “inspector,” “pin,” and “attach.” “Workbench”
remains an internal code name. These feedback changes await a user test ride.

Feedback-round verification: 231 Python tests passed, with two opt-in live-model
tests skipped. New PTY tests cover wrapped prompts, stable headers, repeated F1
open/close without extra splits, and exit cleanup for visible and parked side
panes while an unrelated tmux pane survives. Shell termination is checked too.
Python compilation, documentation links, whitespace, and tracked-file leak checks
passed.
