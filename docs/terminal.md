# Shell and editing

F10 opens a normal interactive shell beside chat, starting in the project
workspace. `/editor` and `/terminal` do the same thing. No editor plugin or
Neovim dependency is involved. Install tmux for the shell pane; BopBop starts
its own private tmux session using your usual tmux configuration when launched
outside one.

Example:

1. Press **F10**.
2. At the shell prompt, type `vi docs/tickets/005-bopbop-refresh-command.md`.
3. Use vi normally: `i` to write, Esc then `:wq` and Enter to save and return
   to the shell. `vi new-file.txt` creates a new file when you save it.
4. Use `ls`, `cd`, `git diff`, tests, or any other shell commands normally.
5. **F6** returns to chat. **F10** returns to that same shell.

You can use any installed editor. BopBop does not change editor save behavior.
F5 returns to chat without opening, hiding, or closing the shell. F10 closes the inspector view when opening or
returning to the shell. While the shell is visible, opening the inspector
replaces the chat view within its existing pane; it never adds a third column.

## Mouse selection and copying

Drag over shell text to select and copy using native tmux copy mode, just as
in a normal tmux session. Existing mouse/copy bindings are preserved. BopBop
enables tmux mouse handling while its shell is open and restores the previous
session setting on exit. Your tmux clipboard/copy-pipe configuration still
controls system clipboard integration. This copies text; it does not attach it
to the model. F8 attaches the visible shell screen and returns to chat. Ordinary Vim yanks
remain normal editor operations; they do not automatically send text to BopBop.

## Controls

The key guide stays in the chat header, including while the shell is focused.
F1 toggles chat help; Esc closes it. F2–F4 open tool docs, results, and model
context in chat. F7 pins the current inspector snapshot; it does not attach it.

| Shell key | Action |
| --- | --- |
| F5 | Show chat again and focus its prompt; leave the shell as it is |
| F6 | Focus chat |
| F9 | Hide shell, preserving its working directory and running programs; F9 in chat restores it |
| F10 | Focus/reopen shell |
| F8 | Attach the visible shell screen to the next question and return to chat, in one press |

F8 captures what is visible, excluding scrollback. Ctrl-L works normally in
the running program; after a shell clears/redraws, F8 captures that new screen.
Inside Vim, it captures the displayed editor screen, not the entire file.
F11 has no BopBop action.

Captures queue evidence for your next question; they do not call a model.
They include a source, timestamp, and content hash. The combined queue is
limited to eight attachments / 32 KB; `/detach` clears it. In the chat
inspector, F8 attaches the selected body lines instead.

Example: F7 keeps a test-result snapshot visible while another turn runs.
After a command fails in the shell, press F8 once, then type “why did this
fail?” in chat. The screen capture accompanies that question.

## Ownership and exit

Exiting BopBop closes its shell pane and programs running there, including a
pane hidden with F9. Save editor work before exiting BopBop. Other tmux panes
are preserved. Shell shortcuts are scoped to the owned pane; original tmux
bindings are restored on normal shutdown. F1–F4 and F7 belong to chat; ordinary
programs in the shell keep their own bindings for those keys.

Typing `exit` in the shell closes it; F10 starts another. Without tmux, chat
still works, and F10 reports the missing dependency.

## Reload updated BopBop code

After editing or updating BopBop, run `/refresh` in chat. To keep a chat draft
untouched, run `bopbop refresh` at the F10 shell prompt instead. Both queue the
same action for that session. If a turn is running, refresh waits for it to
finish. Ctrl-C in chat can cancel the turn explicitly; completed tool actions
are never replayed. Repeated refresh requests coalesce while one is pending.

“Refreshed” means the new code is running. Conversation, usage totals, draft
and cursor, history, attachments, pinned evidence, and the existing shell
survive. The shell keeps its cwd, variables, running programs, unsaved editor
buffers, and hidden/visible state. This does not restart the model or server,
reload conversation instructions, install dependencies, or clean project files.

From another terminal, target a session explicitly:

```bash
bopbop refresh --session /path/to/control.sock
```

Get that session's socket path with `echo "$BOPBOP_SESSION"` in its F10 shell.
There is no automatic choice among running sessions. The CLI reports that a
request was queued; chat reports completion or failure.

Invalid code leaves the current session usable and displays the error. If
replacement startup fails after handover begins, the original process restores
the saved session using its already-loaded code. Fix the source and retry
`/refresh`. A private, versioned checkpoint is retained for failed attempts;
it is removed after successful startup. This is reload recovery, not durable
conversation storage or automatic recovery of later unsaved chat changes.

Existing BopBop processes started before refresh support was installed need one
normal restart first. Save shell editor work before that initial restart.


## Optional Vim ghost suggestions

Install the [native Vim completion package](vim-completion.md) once to use gray
multiline suggestions in ordinary Vim, inside F10 or anywhere else. **Press `i`
first:** Ctrl-X then Ctrl-U requests, Ctrl-Y accepts, Ctrl-E dismisses, and Ctrl-G
then lowercase a toggles automatic suggestions. Auto starts OFF. The Vim status
line shows the controls. No `:source` command is needed after installation.
