# Architecture and maintenance

The [personal assistant product draft](personal-assistant.md) records the
proposed direction for household app use, memory and delegation.

BopBop is one personal agent with several interfaces. Coding is a capability
of the CLI and private agent. Keep each interface's authority explicit.

- The CLI and tool console share native inference with the household bridge.
  The CLI owns the tool loop. The bridge requests a structured reply with no
  tools and receives the member's bounded prompt and optional image.
  Separate bridge routes handle legacy note reviews and scoped cookbook tools.
- Signal and the private browser share server settings and the runner. Its
  Ollama harness uses the native loop. Claude Code and Codex run as wrappers.
- Household chat has separate accounts, history and deployment. The owner can
  launch this checkout's CLI behind a private terminal origin and
  Tailscale owner check. The default requires a passkey. Household login
  mode requires a fresh owner launch to establish a terminal session. Household chat cannot open a shell or call the private gateway.
  Cloud chat for explicitly enabled members uses independent socket-activated workers.
  Each receives one bounded text request and one provider credential. Claude
  and Codex run in empty temporary directories. Ordinary Chat can enable
  native search. Private result turns have web tools disabled. OpenRouter
  checks the zero-retention catalog before it can send text.
  Household app requests are resolved by the web worker against the current
  member's sources. Legacy lookups return direct answers. The optional
  [household tool pilot](pwa.md#household-tool-pilot) uses `connected.py`
  for intent and app adapters, `toolbox.py` for validated calls and receipts,
  and the isolated `connector.py` worker for account-bound MCP access. Models
  can propose scoped reads. Only server-resolved requests can execute writes.
  The Google worker alone inserts personal events and creates reviewed Gmail
  filters and labels. Each capability requires its own opt-in grant.

Build and test all interfaces from this repository. Install the household
workers and static output separately as described in [the PWA guide](pwa.md).
Never point both origins at one API or build directory.

## Code map

| Area | Owns | Entry points |
| --- | --- | --- |
| `bin/bopbop` | CLI routing, installation and health commands | `bopbop`, `bopbop doctor`, `bopbop pack` |
| `bin/bopbop_inference.py` | Local model protocols, message and tool call conversion, usage normalization | CLI, tool console, household bridge |
| `bin/bopbop-local.py` | Native tool loop, conversation turns, built-in tool dispatch, telemetry | `bopbop local`, server Ollama harness |
| `bin/bopbop_prompt.py` | Plain terminal line editing, history and key decoding | `bopbop local --ui plain` |
| `bin/bopbop_packs.py` | Pack loading, argument validation, handler execution | Local agent and pack CLI |
| `bin/bopbop_tool_ui.py` | Human tool references and explicit `/call` parsing | Plain and managed terminals |
| `bin/bopbop_tui.py` | Optional terminal layout, menus, inspector and shell interaction | `bopbop local --ui single\|split` |
| `bin/bopbop_refresh.py` | Versioned private state, fresh-interpreter reload, CLI targeting and startup recovery | `/refresh`, `bopbop refresh` |
| `bin/bopbop_worker.py` | A turn's process, event queue, timing and cancellation | Managed terminal |
| `bin/bopbop_inspector.py`, `bin/bopbop_shell.py` | Bounded evidence snapshots and native shell pane lifecycle | Managed terminal |
| `bin/bopbop_completion.py`, `bin/bopbop_completion.vim` | Bounded local completion transport and ordinary Vim ghost UI, independent of the agent loop | Native Vim package; see [completion](vim-completion.md) |
| `server/` | Signal and browser API, backend selection, durable sessions and settings | `bopbop run`, systemd service |
| `server/household/`, `src/household/` | Member chat, personal brief archive, scoped image routing, native and NaughtyBot web search, connectors, TV control and local inference bridge | [Household app](pwa.md#household-app) |
| `server/terminal/` | Owner-only browser terminal and CLI launcher | [Private terminal](household-terminal.md) |
| `src/routes/`, `src/lib/`, `static/` | Private browser routes and shared components and assets | `bopbop web` |
| `templates/`, `packs/` | User context templates and installable capabilities | `bopbop init`, `bopbop pack` |

The local agent needs only Python's standard library. `prompt_toolkit` is
optional and imported only when the managed terminal is selected. The server
and browser app have their own dependencies. New interface work should not
make the local engine depend on either of them.

## Product direction

The approved next destination is the [tool console](tickets/007-tool-console.md).
Read that contract before new engine or interface work. Suggestions are model
output without execution authority; user-confirmed calls use the existing
validated dispatcher. Results are rendered from tool evidence without a model
rewriting factual fields. This is the target architecture, not a claim that the
current autonomous interfaces have already changed.

The first local implementation is `bopbop console`. `bin/bopbop_suggestions.py`
owns candidate-only inference and validation; it has no tool dispatcher.
`ToolConsoleUI` in `bin/bopbop_tui.py` owns selection and draft revisions.
`bin/bopbop_worker.py` executes a validated, confirmed call through `run_tool`
once and renders its evidence without an autonomous turn. Console runtimes
expose selected native packs only. Pack-owned display labels/effect descriptions
are validated by `bin/bopbop_packs.py`; they are not generated model prose.

## Working rules

1. **One declaration per tool.** The tool schema, human documentation,
   examples, and result description live together in a built-in declaration
   or a pack's `tools.json`. Derive model-facing schemas and CLI help from
   that declaration. Keep handler execution and argument validation at the
   engine/pack boundary.
2. **Keep the model loop independent of presentation.** The plain terminal,
   managed terminal, Signal, and browser may display events differently. Do
   not duplicate tool dispatch, conversation rules, or model requests in a UI.
3. **Make evidence and effects visible.** Tool calls report arguments, result,
   status, and timing. Inspector views do not silently enter model context;
   attaching evidence is explicit. Shell editors save files normally.
4. **Put data where its lifetime belongs.** User configuration and sessions
   live under `~/.bopbop/`. Keep disposable local probes in ignored `tmp/`.
   Preserve reusable experiments and conclusions under `docs/research/`.
   Keep credentials and machine-specific values out of the repository.
5. **Add a boundary only when it removes a responsibility.** Prefer a small
   function in an existing module to another abstraction. Extract a module
   when it gives a subsystem a clear owner and helps both code and tests.

## Change checks

- Changes to the local engine or terminal: run
  `server/.venv/bin/pytest -q server/tests` (or install
  `server/requirements-dev.txt` first). The PTY tests
  cover real terminal painting, navigation, and worker cancellation.
- Changes to the browser: run `npm run check`, `npm test`, and the affected
  Playwright checks.
- Before committing: `git diff --check` and
  `bash scripts/leak-check.sh --staged`. CI runs Python, shell, browser, and
  leak checks.

The terminal calls the same engine as the server. It owns one `TurnWorker`
for the active turn; process signaling and reaping belong to that worker.
Plain and managed terminals share command filtering in `bopbop_tool_ui.py`.
Both display declarations owned by the engine or enabled packs.

The server runner drains both output pipes and emits heartbeats during silent
work. Workspace-specific instructions belong in the workspace's `BOPBOP.md`
or skill documents. The harness provides generic tools and timeouts; media
workflows and their protection rules stay in the owning workspace.

The inspector and chat key bindings still live together in the
managed terminal. Extract them when a change gives them independent state or
behavior that needs an owner, rather than splitting by line count alone.

`bin/bopbop_shell.py` owns native tmux pane lifecycle, scoped key bindings,
and a private Unix socket for explicit selection/screen captures. The inspector
owns retained evidence. Browsing and capturing do not call a model.

Refresh is local to the managed terminal. The original terminal process stays
as a fallback and launches successive replacement children; repeated refreshes
do not create a growing chain of parents. Validation builds the replacement UI
with dummy terminal I/O before handover. A private JSON checkpoint carries
messages, usage, UI buffers, retained evidence, and shell ownership. The new
interpreter loads source with an unused bytecode cache prefix to avoid stale
same-size/same-timestamp bytecode. The child reuses the existing socket path
and tmux pane. It reinstalls its scoped controls to pick up changed shortcuts,
retaining the original user bindings for exit cleanup. It never creates another shell.

Normal exit cleans up owned panes, bindings, and runtime files. Refresh exit
closes only the old control listener. On startup failure the original process
restores the checkpoint and its listener so the user can repair code and retry.
Do not use this path for server restart, config reload, or dependency upgrades.
