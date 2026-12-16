# 008 — Agent session state and cross-session messaging

Status: implemented and live on the owner's machine, 2026-12-15; user test ride
pending. Type: feature. Estimate: 13 points.

## Summary

Replace screen-reading as the primary way BopBop learns what a live Claude
Code, Codex or Hermes session is doing, and replace "type it and hope" note
delivery with messages that carry an id, a sender and a receipt. Any session
of any of the three agents can message any other and learn whether the message
was read.

## Problem

`bin/claude-sessions.sh` and `bin/claude-note.sh` are the fleet's only view of
live sessions and its only messaging path (Signal notes, dashboard approvals
and security answers all end in `claude-note.sh`). Both are crude:

- **State is guessed from the screen.** `pane_state()` greps the visible pane
  for three literal strings (`bin/claude-sessions.sh:25-35`, duplicated at
  `bin/claude-note.sh:49-60`). Anything unmatched is `idle`, so an unknown
  dialog is reported idle and a note is typed into it. A wording change in any
  agent silently breaks it.
- **Hermes is invisible.** Panes are recognised only when
  `pane_current_command` is `claude` or `codex` (`bin/claude-sessions.sh:42,54`,
  `bin/claude-note.sh:79`).
- **Delivery is unconfirmed.** `inject()` pastes and presses Enter
  (`bin/claude-note.sh:62-68`); "SUBMITTED" means keys were sent, not that the
  agent received a prompt.
- **No sender, no reply path.** Provenance is two environment strings
  (`bin/claude-note.sh:33`). A receiving session cannot answer the sender.
- **No machine-readable output.** Callers parse tab-separated text and words.

Research on 2026-12-15 (herdr at `fc0f99a`, agent-deck, ccmanager,
claude-squad, vendor hook docs) found: herdr itself still screen-reads these
three agents, but accepts authoritative state reports over a socket with a
monotonic sequence number, refuses to send to a blocked agent, and treats an
unmatched screen as not-blocked only with a warning. All three agents now run
command hooks on prompt submit, tool use, permission request and turn end, and
a hook process inherits `$TMUX_PANE`. A prompt-submit hook that sees the
message id is a true delivery acknowledgement, which herdr lacks.

## Decisions (default-and-record; veto at review)

| # | Decision | Reason |
|---|---|---|
| D1 | One new standard-library Python CLI, `bin/agent-sessions`, owns state, roster, send, receipts and hook installation. | `bin/` owns CLI entry points; the engine stays stdlib-only. |
| D2 | The two shell scripts stay as thin compatibility wrappers with the same arguments, exit codes (0/1/2/3) and first-word statuses (`QUEUED`, `SUBMITTED`, `WOKE UP`, `BLOCKED`). | Ice and Shipyard call them today. |
| D3 | State files, not a daemon or socket: hooks write `$XDG_STATE_HOME/bopbop/sessions/<pane>.json` atomically; messages are files under `…/messages/`. | No new long-lived process to supervise; works from systemd units and Signal. |
| D4 | Hook-reported state is authoritative while fresh. Screen reading remains only as a labelled fallback (`source: screen`) for sessions started before hooks were installed. | Hooks load at session start. |
| D5 | States: `working`, `idle`, `blocked`, `unknown`. An unmatched screen with no hook report is `unknown`, never `idle`. Sending to `unknown` requires `--force`. | Prevents typing into an unrecognised dialog. |
| D6 | Delivery still types into the pane (the only way to wake an idle interactive agent), but every message carries a short id token, and a receipt is written when that session's prompt-submit hook sees the token. | True acknowledgement. |
| D7 | Sender identity is resolved from the caller's `$TMUX_PANE`; the delivered text names the sender session and shows the exact reply command. | Enables cross-talk without the owner relaying. |
| D8 | Hook installation is an explicit command (`agent-sessions install-hooks`), idempotent, backs up each config first, and never rewrites unrelated entries. | User configuration is not repository state. |

## Technical requirements

Create:

- `bin/agent-sessions` (executable) and `bin/agent_sessions.py` (implementation).
  Subcommands:
  - `hook <claude|codex|hermes> [event]` — read the agent's hook JSON on stdin,
    map the event to a state, write the pane's state file with an increasing
    `seq`, and on a prompt-submit event acknowledge any message whose id token
    appears in the prompt. Always exits 0 and prints nothing an agent would
    treat as a decision. Must return in well under 100 ms.
  - `list [--json]` — every tmux pane running one of the three agents (matched
    by pane command and, for wrapped interpreters, the pane's process tree),
    with `name`, `agent`, `state`, `source` (`hook`|`screen`), `since`, `cwd`,
    `pane`, `session_id`; plus untmuxed processes as today.
  - `explain <target>` — which signal produced the state.
  - `send <target> <text> [--from NAME] [--wait SECONDS] [--force] [--json]` —
    resolve the target (session name, then project basename; ambiguous → exit
    2), refuse `blocked` (exit 3) and `unknown` without `--force`, deliver,
    and report `delivered` (receipt seen), `queued` (target working; receipt
    pending), or `unconfirmed` (no receipt within the wait; screen-only
    target).
  - `receipt <id> [--json]`, `inbox [--json]` (messages addressed to the
    calling session), `wait <target> --state S [--timeout N]`.
  - `install-hooks [--agent A] [--dry-run]`, `uninstall-hooks`, `doctor`.
- `server/tests/test_agent_sessions.py` — unit tests with fake tmux and fixture
  hook payloads; no live agent, no user state.
- `scripts/agent-crosstalk-check.py` — live acceptance: starts one real Claude,
  one Codex and one Hermes session in throwaway tmux sessions in a temporary
  directory, and for each of the six ordered pairs has the sender session
  itself run `agent-sessions send` to the receiver; passes only when all six
  receipts are `delivered` with the correct sender, and each agent is seen in
  `working`, `idle` from hooks. Cleans up every session it starts.
- `docs/agent-sessions.md` — the owning document; link from `docs/architecture.md`
  only if that file can be edited without absorbing unrelated pending changes
  (it has uncommitted user edits today; otherwise record the link as a follow-up).

Modify:

- `bin/claude-sessions.sh`, `bin/claude-note.sh` — delegate to `agent-sessions`
  while keeping the D2 contract, including the resume-in-new-tmux-session path
  (`bin/claude-note.sh:121-212`), extended to resume Hermes.

Hook events per agent (from vendor docs, to be confirmed against the installed
versions in phase 1):

| State | Claude Code | Codex | Hermes |
|---|---|---|---|
| working | `UserPromptSubmit`, `PreToolUse`, `PostToolUse` | same | `pre_llm_call`, tool hooks |
| blocked | `PermissionRequest`, `Notification` (permission/elicitation) | `PermissionRequest` | `pre_approval_request`, human-input request |
| idle | `Stop`, `Interrupt` | `Stop`, `Interrupt` | turn-end hook (`post_llm_call`/session end) |
| gone | `SessionEnd` | `SessionEnd` | session finalize |

## Implementation plan

**Phase 1 — state files and hook reporter (5).** `hook` subcommand, event
maps, atomic state files with `seq`, staleness rule (a `working` report older
than the pane's last output change by a bounded margin, or a state file whose
pane no longer exists, is not trusted). Confirm each agent's real hook payload
by capturing one from the installed CLI. Proof: unit tests over captured
payloads.
Delegation: inline (the payload shapes discovered here drive every later phase).

**Phase 2 — roster (3).** `list`, `explain`, Hermes pane recognition, screen
fallback labelled and returning `unknown` when nothing matches,
`claude-sessions.sh` delegating with unchanged columns. Proof: unit tests with
fake tmux; real `list` on this machine shows live sessions.
Delegation: inline (small, depends on phase 1 types).

**Phase 3 — messages and receipts (5).** `send`, id tokens, sender
resolution, receipts via prompt-submit, `receipt`, `inbox`, `wait`,
`claude-note.sh` delegating with the D2 contract and Hermes resume. Proof:
unit tests; a real send between two throwaway sessions shows `delivered`.
Delegation: inline (shares state with phases 1–2).

**Phase 4 — hook installation (3).** `install-hooks` / `uninstall-hooks` /
`doctor` for the three agents, with backups and idempotence. Proof: unit tests
against copies of real config shapes; run for real on this machine and confirm
a newly started session of each agent reports by hook.
Delegation: inline (touches user configuration; needs judgment per config format).

**Phase 5 — live cross-talk acceptance and docs (3).** The six-pair live
check, `docs/agent-sessions.md`, ticket status. Proof: the check passes with
its output recorded in this ticket.
Delegation: inline (drives live sessions; cleanup must be verified by the builder).

## Testing strategy

- `server/.venv/bin/python -m pytest -q server/tests/test_agent_sessions.py`
  and the full `server/tests` suite (no regression).
- `bash scripts/leak-check.sh` (public repository; no personal paths).
- `python3 scripts/agent-crosstalk-check.py` — real Claude, Codex and Hermes,
  all six ordered pairs.

## Definition of done

- [ ] `agent-sessions list --json` shows every live Claude, Codex and Hermes
      tmux session with a state and its source.
- [ ] A session started after `install-hooks` reports `working`, `blocked` and
      `idle` from hooks for each of the three agents, without screen reading.
- [ ] An unrecognised screen with no hook report is `unknown`; `send` refuses
      it without `--force` and refuses `blocked` with exit 3.
- [ ] `send` returns `delivered` only after the target's prompt-submit hook saw
      the message id; `receipt <id>` shows sender, target, and times.
- [ ] The live check passes all six ordered pairs among Claude, Codex and
      Hermes, each message sent by the sending agent itself, each receipt
      naming the right sender.
- [ ] `claude-sessions.sh` and `claude-note.sh` keep their arguments, exit
      codes and status words; a note sent through `claude-note.sh` on this
      machine is delivered.
- [ ] `install-hooks` run twice changes nothing the second time, leaves
      unrelated hook entries intact, and `uninstall-hooks` restores the prior
      entries.
- [ ] Unit tests, the existing server test suite and the leak check pass.
- [ ] Every session and process the build or the live check started is gone.

## Dependencies

None blocking. Ice and Shipyard keep calling the wrappers.

## Risks and mitigations

- **A hook that fails or is slow degrades every agent turn.** The reporter
  catches all errors, exits 0, does no network or subprocess work, and is
  timed in tests.
- **Codex and Hermes require hooks to be trusted/allow-listed.** `doctor`
  reports untrusted hooks; the roster falls back to the labelled screen source.
- **Existing sessions have no hooks until restarted.** D4 fallback; `list`
  shows the source so the difference is visible.
- **Typing a message into a session is still injection.** D5 refuses blocked
  and unknown targets; the receipt reveals a message that never arrived.
- **Editing user hook configuration.** Backups, dry-run, idempotence, and
  removal are part of phase 4.

## Out of scope

- A terminal multiplexer or pane UI (herdr already is one).
- Replacing tmux, or delivering to agents not running in tmux.
- Changing how Ice or Shipyard display sessions (Shipyard's roster is its own
  ticket).
- Message history beyond a bounded retention of receipts.

## Hardening (polished 2026-12-15)

Status: ready to build. No open owner decision; D1–D8 are locked. This
repository has no `.agents/` gate file, specialists or rules memory, so gates
come from `docs/development.md` and `AGENTS.md`.

**Baseline measured 2026-12-15:** `server/.venv/bin/python -m pytest -q
server/tests` → 313 passed, 1 skipped (97 s). `bash scripts/leak-check.sh` →
clean. Installed: tmux 3.6a, Claude Code 2.1.x, codex-cli 0.177.0, Hermes
Agent 0.20.0. All three have command hooks (`~/.claude/settings.json` `hooks`,
`~/.codex/config.toml` `[[hooks.*]]`, `~/.hermes/config.yaml` `hooks:` managed
by `hermes hooks`).

**Builder protocol.** Converge honestly or report the precise blocker with the
actual evidence — NEVER fake green, weaken a check, or hand-wave "should work".
Run the real command, read the real file, and report exact output (exit codes,
JSON lines, test counts), not adjectives.

**Standing constraints.**

- The worktree has many uncommitted changes that belong to the owner
  (`git status --short`). Never `git add -A`; stage only this ticket's files by
  path and commit with a pathspec. Do not edit a file that already shows as
  modified; record a follow-up instead.
- `leak-check.sh` reads tracked files: stage a new file before running
  `bash scripts/leak-check.sh --staged`. No personal paths; the optional
  linuxbrew tmux path keeps its existing `leak-allow` comment.
- Tests never touch real user state: every test sets `XDG_STATE_HOME`, `HOME`
  and the tmux command to temporary fixtures.
- Hook installation on this machine is live user configuration: copy each file
  to `<file>.bak-agent-sessions-<date>` first; rollback is copying it back.
- Live sessions started by the build use names prefixed `as-test-` in a
  temporary directory and are killed by exact name; finish with
  `tmux ls | grep -c '^as-test-'` → 0.

**Gates per phase.** Every phase: `python3 -m py_compile bin/agent_sessions.py`,
`bash -n` on touched scripts, the new test file, the full `server/tests`
suite, staged leak check, one commit.

| Phase | Additional proof (must be able to fail) |
|---|---|
| 1 | A captured real hook payload from each installed agent is stored as a fixture and maps to the expected state; a report with a lower `seq` is ignored; a failing reporter still exits 0. |
| 2 | Fake-tmux tests: Hermes pane listed; unmatched screen without a report is `unknown`; wrapper output columns byte-compatible with a fixture taken from the old script. Real `bin/agent-sessions list` shows this machine's sessions. |
| 3 | Tests: blocked → exit 3 and nothing typed; unknown without `--force` refused; receipt becomes `delivered` only after a prompt-submit hook carrying the id; ambiguous target → exit 2. Real send between two `as-test-` sessions returns `delivered`. `scripts/claude-note.sh`-style call still prints `SUBMITTED`/`QUEUED`. |
| 4 | Tests on copies of each config shape: second install is a no-op, unrelated entries byte-identical, uninstall restores. Real: new session of each agent shows `source: hook`. |
| 5 | `python3 scripts/agent-crosstalk-check.py` exits 0 with six `delivered` lines, pasted into the Ledger. |

**Definition of done per phase:** the table row is evidenced in the Ledger with
command, exit code and the decisive output line.

## Ledger

All five phases were built and committed together on 2026-12-15 (one commit;
the phases share one module and were verified against the same live sessions).
builder: inline (payload discovery and live sessions needed first-hand reading
in every phase).

- **Phase 1.** Real hook payloads captured from Claude Code 2.1.x,
  codex-cli 0.177.0 and Hermes 0.20.0, scrubbed, stored in
  `server/tests/fixtures/agent_hook_payloads.json`. All three agents carry
  `hook_event_name`, `session_id` and `cwd`.
- **Finding that changed the design.** Codex runs hooks and tool commands in a
  shared background server, so `$TMUX_PANE` there names the pane of whichever
  session started the server (observed: a new session's events were recorded
  against another session's pane, and its receipt never arrived). Codex state
  is keyed by thread id and bound to a pane by receipt or by a unique working
  directory; senders inside Codex are resolved from `CODEX_THREAD_ID`.
- **Phase 2.** `agent-sessions list` on this machine classified all 18 live
  sessions the same as the old script, none `unknown`. Blank screen rows are
  ignored when reading the tail (a Codex update prompt was missed before this).
- **Phase 3.** `claude-note.sh` to a real session of each agent printed
  `SUBMITTED … [receipt confirmed …]`; a session at Codex's update prompt
  returned `BLOCKED`, exit 3, nothing typed.
- **Phase 4.** `install-hooks` run for real: Claude settings gained 86 lines
  and lost none; Codex config parses and its seven new hooks were approved in
  Codex (13 approved in total); Hermes lists nine hooks as allowed. A second
  run reported every file unchanged. Backups are beside each file as
  `*.bak-agent-sessions-20261215`. `agent-sessions` is linked into
  `~/.local/bin`.
- **Phase 5.** `python3 scripts/agent-crosstalk-check.py` → exit 0:

  ```
  claude -> codex   delivered   sender-identified=True
  claude -> hermes  delivered   sender-identified=True
   codex -> claude  delivered   sender-identified=True
   codex -> hermes  delivered   sender-identified=True
  hermes -> claude  delivered   sender-identified=True
  hermes -> codex   delivered   sender-identified=True
  claude: hook-reported states seen: idle, working
  codex: hook-reported states seen: idle, working
  hermes: hook-reported states seen: idle, working
  PASS: all six directions delivered
  ```

  The same six directions were also run by hand between ordinary sessions
  using the installed hooks and the shared Codex server: six delivered, each
  naming the right sender.

**Not verified / deferred.**

- `blocked` reported by hook is covered by unit tests only; no live permission
  or approval prompt was provoked (the live sessions ran without prompts).
  `blocked` read from the screen was seen live.
- The resume path (`WOKE UP`) was reimplemented and unit-compiled but not
  exercised live, including the new Hermes option.
- `uninstall-hooks` was tested on copies, not run on the real configuration.
- `docs/architecture.md` and `docs/tickets/README.md` have uncommitted owner
  edits, so the link and index row for this ticket were not added.
- Sessions started before the hooks were installed show `screen` until they
  report; Codex sessions sharing a directory stay `screen` until each receives
  one message.
