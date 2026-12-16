# Agent sessions: state and messages

`bin/agent-sessions` answers two questions about the Claude Code, Codex and
Hermes sessions running in tmux on this machine: what is each one doing, and
did the message I sent it arrive. `bin/claude-sessions.sh` and
`bin/claude-note.sh` are kept as compatibility entry points over it, with their
original arguments, status words and exit codes.

## State

Each agent reports its own state through its command hooks, which run
`agent-sessions hook <agent>`. The reporter maps the event to a state and
writes one small file under `$XDG_STATE_HOME/bopbop/sessions/`.

| State | Meaning | Reported by |
|---|---|---|
| `working` | in a turn | prompt submitted, tool about to run or finished |
| `blocked` | waiting on a person | permission request, question or approval |
| `idle` | turn finished | stop, interrupt, session start |
| `unknown` | no report and an unrecognised screen | — |

`agent-sessions list` shows every session with its state and where the state
came from. `hook` means the agent reported it. `screen` means the session has
not reported yet (it was started before the hooks were installed, or has not
had an event), so the visible screen was read instead. A screen that matches
nothing known is `unknown`, never idle. `agent-sessions explain <session>`
says which signal produced the state.

A report is trusted only while the process that made it is still the agent in
that pane.

**Codex is different.** Codex runs every session's hooks, and every shell
command its agent issues, inside one shared background server. That server's
environment names whichever tmux pane started it, so a Codex hook cannot tell
which pane it belongs to. Codex state is therefore stored per thread id, and a
thread is tied to a pane in one of two ways: when a message typed into a known
pane comes back in that thread's prompt hook, or when exactly one Codex pane
and exactly one unbound thread share a working directory. Until one of those
happens a Codex pane shows `screen`.

## Messages

```bash
agent-sessions send <session> "text"     # session name, or a project folder name
agent-sessions receipt <id>
agent-sessions inbox                     # messages addressed to the calling session
agent-sessions wait <session> --state idle
```

A message is typed into the target's pane with a short id, for example
`[note from travel (claude session) via agent-sessions] … [msg 3f9a1c2e · reply: agent-sessions send travel "…"]`.
When the target's prompt hook sees that id, the receipt becomes `delivered`.

| Result | Exit | Meaning |
|---|---|---|
| `delivered` | 0 | the agent received it as a prompt |
| `queued` | 0 | typed while the agent was working; the receipt confirms later |
| `unconfirmed` | 0 | typed, no receipt yet (usually a session without hooks) |
| `ambiguous` | 2 | several sessions match; name one |
| `blocked` | 3 | the target is at a prompt; nothing was typed |
| `unknown` | 3 | unrecognised screen; nothing was typed unless `--force` |

The sender is worked out from where the command runs: a session that sends a
message is named in it, with the command to reply. `--from` overrides it.

`claude-note.sh` additionally resumes a project's most recent session in a new
tmux session when none is live (`BOPBOP_NOTE_HARNESS=auto|claude|codex|hermes`).

## Installing the hooks

```bash
agent-sessions install-hooks --dry-run
agent-sessions install-hooks            # all three agents; --agent to choose
agent-sessions doctor
agent-sessions uninstall-hooks
```

Installation adds entries to each agent's own configuration (Claude Code's
`settings.json`, Codex's `config.toml`, Hermes's `config.yaml` and its hook
consent list), leaves every other entry alone, saves a dated backup beside each
file it changes, and links `agent-sessions` into `~/.local/bin` so sessions can
run it by name. Running it again changes nothing. Codex asks once, on its next
start, to approve the new hooks; until then they do not run.

Sessions already running pick the hooks up when the agent next reads its
configuration; some need a restart. `doctor` lists which sessions are still
being read from the screen.

## Checks

```bash
server/.venv/bin/python -m pytest -q server/tests/test_agent_sessions.py
python3 scripts/agent-crosstalk-check.py
```

The second is a live acceptance test. It starts one real session of each agent
in a temporary folder with temporary copies of their configuration, has each
agent message each other agent (six directions), and passes only when every
receipt is `delivered` and names the right sender. It spends about a dozen
short model turns and removes everything it started.

## Limits

- Delivery still types into a terminal. The receipt shows whether it arrived;
  it cannot make an agent act on it.
- Only sessions in tmux can receive messages.
- A receipt is kept for seven days.
