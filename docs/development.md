# Development and dependencies

Read [architecture](architecture.md) for module ownership and
[AGENTS.md](../AGENTS.md) for repository onboarding. Dependency manifests and
[CI](../.github/workflows/checks.yml) are the source of truth for versions and
required automated checks.

## Dependency map

| Surface | Dependencies | Declaration |
| --- | --- | --- |
| Native engine, pack tools | Python 3.11+ standard library and a local model server for live inference | `bin/bopbop-local.py`, `bin/bopbop_inference.py`, `bin/bopbop_packs.py` |
| Managed terminal | `prompt_toolkit` | `bin/requirements.txt` |
| Shell pane | tmux; any installed shell/editor | `bin/bopbop_shell.py` |
| HTTP/Signal server | FastAPI, uvicorn, Pydantic, httpx; SQLite via Python | `server/requirements.txt` |
| Python tests | Server and terminal deps, pytest, pyte; tmux and vi for shell acceptance tests | `server/requirements-dev.txt` |
| Browser build | Node.js 22+, npm, Svelte 5/SvelteKit, Vite, TypeScript, static adapter | `package.json`, `package-lock.json` |
| Browser runtime libraries | marked and DOMPurify for sanitized Markdown, highlight.js and PDF.js for artifact previews | `package.json` |
| Browser tests | tsx/Node unit tests, Playwright Chromium and WebKit | `package.json`, `playwright.config.ts` |
| Household chat and connectors | Separate Flask web and bridge environment, Svelte household routes | `server/household/requirements.txt`, `src/household/` |
| Private browser terminal | Python 3.14+, aiohttp, WebAuthn, tmux, xterm.js | `server/terminal/requirements.txt`, `server/terminal/package.json` |
| Installed service | Linux systemd user service; Docker Signal bridge when using Signal | `install.sh`, `templates/` |
| Wrapper harnesses | Installed/authenticated Claude Code or Codex CLI | `server/runner.py`, `bin/bopbop` |

The root `.venv/` is the optional CLI UI environment created by
`bin/bopbop ui install`. `server/.venv/` is the server/test environment. Do not
assume either contains the other's dependencies. Node is optional for CLI and
server-only use. A live Ollama server is unnecessary for fixture tests.

## Local setup

From the repository root, if the server/test environment needs setup:

```bash
python3 -m venv server/.venv
server/.venv/bin/python -m pip install -r server/requirements-dev.txt
bin/bopbop ui install
```

For browser development:

```bash
npm ci
npx playwright install chromium webkit
```

Install tmux and full Vim for shell and completion tests. CI installs both.
Inspect skips if these executables are absent. Avoid running `install.sh` merely
to develop: it provisions the real user service and Signal bridge.

## Checks by change

For local engine or terminal changes, the architecture guide requires the
Python suite. It includes real PTY painting/navigation and cancellation checks:

```bash
server/.venv/bin/python -m pytest -q server/tests
```

Useful test ownership: `test_cli_tools.py` and `test_pack_tools.py` cover tools;
`test_tui.py`, `test_worker.py`, and `test_inspector.py` cover the terminal;
`test_shell.py` covers native shell/editing/capture/cleanup;
`test_refresh.py` covers changed-code reload, state preservation, isolation,
active-turn coordination, and startup failure recovery; `test_runner.py`,
`test_ollama_local.py`, `test_settings.py`, and `test_api_chat.py` cover server
integration. Settings and database fixtures isolate tests from installed state.
`test_completion_research.py` covers ghost previews and editor controls;
`test_completion_install.py` covers native package installation and ordinary Vim
outside the checkout. Fixture passes are not evidence of model reliability.

The [file Q&A battery](../tests/fixtures/file-cli/cases.json) runs in ordinary
pytest with the real file tools. Run `server/.venv/bin/python -m pytest -q
server/tests/test_file_cli_evaluation.py` for a quick check. The [live evaluation
guide](research/file-cli-evaluation.md) runs the same questions through Ollama.

For browser changes:

```bash
npm run check
npm test
npm run build
npm run test:e2e
```

`bin/bopbop web test` runs these four steps too. Playwright starts the isolated
`tests/fixtures/pwa_server.py` on port 8191, using `BOPBOP_TEST_PYTHON` or
`server/.venv/bin/python` when available. Its projects cover desktop Chromium,
mobile Chromium, and mobile WebKit. Build first: the fixture serves build output.
Do not replace `scripts/build-web.mjs` with a direct build that loses its shared
version value; the offline cache relies on that value being consistent.

For household changes follow [the household checks](pwa.md#household-app).
Run the private terminal fixture from `server/terminal/` with the root browser
dependencies and Playwright browsers installed. It starts a separate tmux
server, signs in using a virtual passkey and launches the CLI in a test project.

```bash
cd server/terminal
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
npm run build
.venv/bin/python fixture.py
```

Before committing, use `git diff --check` and
`bash scripts/leak-check.sh --staged`. The full leak scan is
`bash scripts/leak-check.sh`; it reads tracked working-tree files, so newly
untracked documents need separate review. CI also compiles Python, imports the
server, and runs `bash -n` on shell entry points.

## Runtime distinctions

`bin/bopbop local --ui split` opens the terminal inspector. F10 or `/editor`
opens a native tmux shell pane. See [terminal usage](terminal.md).

The browser and Signal share the server runner and settings, but maintain
separate conversations. The server captures settings before each turn, routes
the appropriate resumed session, and emits normalized events. The browser
consumes NDJSON; its local transcript is separate from server SQLite history.

Use `bin/bopbop doctor` for installation health and `ollama ps` for actual model
placement after a live request. GPU support is an Ollama/host concern; do not
hard-code a developer's GPU into the agent. Keep machine-specific diagnostics
and benchmark artifacts under ignored `tmp/`.
