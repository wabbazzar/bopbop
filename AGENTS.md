# Working on BopBop

BopBop is a personal coding agent with a local terminal, a native shell side
pane, Signal messaging, and an optional browser app. It runs its own
Ollama tool loop or wraps Claude Code / Codex CLI. User personality and
capabilities live in a separate context directory; this repository supplies
the generic engine, interfaces, installation tools, and pack protocol.

## Start here

At the start of every session, read [docs/vocabulary.md](docs/vocabulary.md).
Before creating files or changing code, also read
[docs/repository-philosophy.md](docs/repository-philosophy.md) and follow its
directory, file ownership, and lifecycle rules.
This also applies to Claude/Codex sessions launched or delegated for work in
this repository. Include that reading requirement in any delegated handoff.
Use its terms consistently in user-facing explanations and interface text.

1. Read [architecture and maintenance](docs/architecture.md) for ownership and
   invariants before changing code.
2. Read [development](docs/development.md) for dependencies, setup, and checks.
3. Read the relevant feature documentation and ticket. Verify status against
   code and the current user request; archived handoffs are historical only.
4. Inspect `git status --short`. Preserve unrelated user changes. This checkout
   can also back a running service; repository edits and live installation
   changes are separate operations.

## Find the right subsystem

| Task | Code | Read next |
| --- | --- | --- |
| CLI routing, setup, health | `bin/bopbop`, `install.sh`, `templates/` | `README.md` |
| Local model loop and built-in tools | `bin/bopbop-local.py`, `bin/bopbop_packs.py` | `docs/architecture.md`, `docs/pack-tools.md` |
| Terminal input, menus, inspector | `bin/bopbop_prompt.py`, `bin/bopbop_tui.py`, `bin/bopbop_tool_ui.py`, `bin/bopbop_inspector.py` | README terminal sections |
| Refresh and session handover | `bin/bopbop_refresh.py` | `docs/terminal.md`, ticket 005 |
| Worker execution and cancellation | `bin/bopbop_worker.py` | `docs/architecture.md` |
| Vim completion | `bin/bopbop_completion.py`, `bin/bopbop_completion.vim`, `scripts/install-vim-completion.py` | `docs/vim-completion.md` |
| Shell pane and capture | `bin/bopbop_shell.py` | `docs/terminal.md` |
| API, settings, backend normalization | `server/main.py`, `server/settings.py`, `server/runner.py` | `docs/pwa.md` |
| Signal and durable conversations | `server/signal_channel.py`, `server/db.py`, `server/detectors.py` | README Signal/security sections |
| Browser app and offline shell | `src/routes/`, `src/lib/`, `src/service-worker.ts`, `static/` | `docs/pwa.md` |
| Capability bundles | `bin/bopbop-pack.py`, `bin/bopbop_packs.py`, `packs/` | `docs/pack-tools.md` |

## Preserve these boundaries

- Keep the local engine standard-library-only. `prompt_toolkit` belongs to the
  optional terminal renderer; FastAPI and Svelte belong to their interfaces.
- The engine/pack declarations own tool schemas, examples, validation, and
  execution. Interfaces consume them and share the existing model loop.
- Browsing evidence does not attach it to model context. Attachments are
  explicit, bounded, and identify their source. Editors run normally inside
  the shell; preserve unrelated panes and user key bindings.
- Keep plain terminal, managed terminal, and server transport behavior distinct.
  `bopbop` defaults to local Ollama; the server can select any supported harness.
- Saved server preferences override env defaults for browser/Signal turns.
  Interactive CLI arguments/env are independent. Freeze settings per server
  turn and retain configuration-aware session routing.
- User context is not repository onboarding. `templates/context/AGENTS.md`
  scaffolds a user's agent workspace; it does not document this source tree.
  Local workspace `BOPBOP.md`, when present, replaces loading of top-level
  `AGENTS.md`/`CLAUDE.md`/`personality.md` in the Ollama prompt.
- This is a public, generic repository. Keep credentials, personal paths,
  account identifiers, and machine configuration in the installed context/env.
  Use ignored `tmp/` for probes and `docs/research/` for reusable findings.
- The live Signal injection endpoint sends real replies. Use isolated fixtures
  for ordinary tests; a test endpoint name does not make it a dry run.

## Verification and handoff

Follow the change checks in `docs/architecture.md` and commands in
`docs/development.md`. Report actual passes, failures, and skips; fixture tests
do not establish real-model quality or physical-phone behavior. For docs-only
changes, check links, commands against source, and whitespace.

Keep user help and key hints aligned when changing controls. Update the owning
documentation and relevant ticket when a decision or status changes. Read
`docs/tickets/README.md` before advancing the co-driving ticket sequence; it
records user test-ride checkpoints. The current conversation takes precedence.

## Development gates

Read [.agents/gates.md](.agents/gates.md) before implementation. Use
[the ticket workflow](docs/tickets/pending/README.md) for new tickets.
For bugs, reproduce the failure on the previous behavior and keep an
automated regression through the actual entry point when possible.
Use an isolated worktree and run `python3 scripts/verify.py --base <commit>`
before handoff. Keep release evidence and physical-device acceptance separate.

For owner-requested Terminal changes on this installation, deploy the verified
commit as soon as the checks pass unless the owner asks to hold it. Use the
[isolated Terminal release](docs/development.md#private-terminal-releases)
and verify the served assets. The owner can test in parallel. This applies
only to Terminal and leaves other services and unrelated commits alone.
