# Repository philosophy and organization

Read this before creating files or changing code. Keep the repository a small,
generic agent with separate execution, interfaces, and user configuration.
Use [vocabulary.md](vocabulary.md) for names. Add a file only when it has a clear
owner and lifetime; extend an existing owner when that is simpler.

## Where things belong

| Location | Keep here |
| --- | --- |
| Root | `README.md`, `LICENSE`, agent entry instructions, installation entry point, dependency manifests/lockfiles, and configs required by the build/test toolchain. No handoff diaries, experimental output, or feature-specific notes. |
| `bin/` | Executable CLI entry points and the Python modules implementing the local agent, terminal, shell pane, tools, worker lifecycle, and optional Vim completion runtime. The engine stays standard-library-only; `bin/requirements.txt` declares optional terminal dependencies. |
| `server/` | HTTP/Signal adapters, durable storage, settings, and backend runner. `server/household/` and `server/terminal/` own independently installed interfaces and their dependencies. |
| `server/tests/` | Python tests for server and CLI, including real terminal acceptance. Use isolated fixtures instead of live user state. |
| `src/` | Svelte browser source, shared browser logic, and service worker. |
| `static/` | Browser assets copied into the published app. |
| `assets/` | Source artwork and CLI-rendered assets, with regeneration instructions. |
| `tests/` | Browser unit/e2e tests and their isolated fixture server. |
| `scripts/` | Build, validation, and reusable maintenance/evaluation commands, including the per-user Vim package installer. |
| `templates/` | Generic installation and user-context templates; `templates/vim/` owns the native Vim package loader. These are not this repository's developer instructions. |
| `packs/` | Installable capability bundles, their manifests, handlers, and documentation. |
| `docs/` | Current architecture, development/setup reference, vocabulary, and this organization guide. Prefer one owning document over repeated copies. |
| `docs/tickets/` | Numbered proposals and their implementation/acceptance status. A ticket is not authorization to build it. |
| `docs/research/` | Reusable, public-safe experiments and evidence supporting decisions. |
| `docs/archive/` | Retired designs, old handoffs, and superseded guides. Label them historical; do not put them in mandatory startup reading. |
| `tmp/` (ignored) | Local probes, temporary output, and archived private experiments. Do not assume its contents are disposable merely because of its name. |
| `~/.bopbop/` | Installed user configuration, context, credentials, and persistent sessions; never copy these into the public repository. |

## Generated and installed files

`.venv/`, `server/.venv/`, and `node_modules/` are installed dependencies.
`build/` is the private browser app and may be served by the running service.
`server/household/build/` and `server/terminal/build/` are the household app
and private terminal outputs. Keep all three builds separate.
`.svelte-kit/` is build tooling state. These are ignored, not source clutter;
leave active runtime artifacts intact when cleaning up.

`__pycache__/`, `.pytest_cache/`, `test-results/`, and `playwright-report/` are
regenerable caches/reports. Remove them only when their test/build process is not
using them and no failure artifact is still needed. Never implement cleanup as
an unqualified recursive deletion of `tmp/` or user workspaces.

## Design and maintenance rules

- One model/tool execution engine; interfaces consume events instead of cloning
  the loop. Tool declarations own schemas, help, validation, and execution.
- F10 is a real shell. Editors are ordinary programs the user runs (`vi file`,
  `nano file`, etc.). BopBop does not own a Neovim plugin or require editor modes
  to navigate the project. F5 returns to chat without opening, hiding, or closing the shell.
- Capturing evidence is explicit. F8 attaches the visible shell screen in one press
  and returns focus to chat. Viewing a file or running a shell command does not send context.
- Lifecycle follows ownership: close panes/processes created for this session;
  preserve unrelated shells, files, sessions, and user configuration.
- Preserve provenance in reusable research, and archive superseded handoffs.
  Do not create another `current-work.md`; record actionable work in tickets.
- Keep names generic, dependencies scoped to their interface, and private data
  out of source. Consult [architecture](architecture.md) and
  [development](development.md) for code ownership and checks.

Before adding a new root file or directory, explain why an existing location
does not fit. Update this guide when a deliberate structural change is made.

## Root inventory

Keep these root files only unless a new tool demonstrably requires another:

- `README.md`, `LICENSE`: public entry point and license.
- `AGENTS.md`, `CLAUDE.md`: agent entry instructions; reference docs live in `docs/`.
- `install.sh`: installation entry point.
- `package.json`, `package-lock.json`: npm dependency and command entry points.
- `vite.config.js`, `tsconfig.json`, `playwright.config.ts`:
  framework/test configuration at the discovery paths their tools use.
- `.gitignore`: source-control exclusions.

Python dependency manifests live with their owners: `bin/requirements.txt`
and `server/requirements*.txt`. No loose notes, screenshots, test output,
scratch scripts, or experiment directories belong at root. Ignored dependency
folders and the deployed `build/` remain runtime/tooling state, not source files.

## Development automation

Shipyard discovers project policy in `.agents/config.toml` and
[verification gates](../.agents/gates.md). Keep shared skills, private
work-item records, machine paths and runner configuration outside source
control. Local skill links are ignored. New numbered tickets use
[the lifecycle folders](tickets/pending/README.md). Original ticket links
remain stable. Versioned release directories belong to the installation.
