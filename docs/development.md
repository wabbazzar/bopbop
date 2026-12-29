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

## Public repository guards

Install the scanner before running checks and enable both executable
hooks in each fresh clone. The installer does this for a source checkout.

```sh
python3 scripts/install-gitleaks.py
git config --local core.hooksPath .githooks
```

The helper verifies the release archive against a pinned SHA-256 before
installing Gitleaks 8.30.1 in `~/.local/bin`. It preserves an existing
executable. The guard looks there first and also supports Gitleaks on
PATH. After setup, scans run locally without downloads. An absent or
failed scanner blocks the check. The guard sends text to Gitleaks over
stdin, ignores inline exemptions, and suppresses raw diagnostics.
Keep literal passwords, credentials in URLs and browser session exports
out of source. Refer to environment variables and use disposable test
accounts. A clean result only covers recognizable patterns.

Before committing, run `git diff --check` and
`bash scripts/leak-check.sh --staged`. This checks the blobs Git has
staged even if someone changed or removed the working file afterward.
The pre-push hook checks outgoing commits and their messages, including
files removed before the tip and annotated tag messages. For a new
branch it excludes ancestry known at that remote. Deleting a ref
introduces no new content.

`bash scripts/leak-check.sh` inspects tracked files in the working tree.
The verification command also includes new, unignored files via a temporary
index. CI checks the uploaded tree. The hooks work only in clones where
they are enabled. Anyone who can bypass a hook or edit the checks can
defeat the local safeguards. Review the staged diff for private prose,
identifiers and other data that pattern checks can miss.

Keep private work in the installed context or a separate private repository.
Do not stage personal documents, credentials, database exports, archives
or screenshots. For an intentionally public asset, inspect its contents
and metadata. After explicit approval, compute `sha256sum -- path/to/asset`
and record that exact digest, two spaces and its relative path in
[`scripts/public-assets.sha256`](../scripts/public-assets.sha256). Stage
the asset and inventory together. Remove obsolete approvals. A rename
or byte change requires fresh review. Never approve a whole directory or
automatically regenerate approvals from an unreviewed working tree.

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

## Verification by change

The [gate table](../.agents/gates.md) is the agent checklist. Run
`python3 scripts/verify.py --plan --base <base-commit>` in the worktree.
Remove `--plan` to execute. The default base is HEAD and a clean checkout
runs all checks. Select `core`, `household`, `terminal`, `pwa`, `policy`
or `all` to request an explicit scope. CI retains the per-interface checks.
The verification workflow runs the full suite when a ticket enters Ready on main,
weekly and on a manual build request for a Ready ticket and reviewed main SHA. It has read-only
repository permissions. It cannot publish, deploy or accept work.

Install dependencies as above. The default Python interpreters for tests
are server/.venv, server/household/.venv and server/terminal/.venv, with
the invoking Python as fallback. Override them with absolute executable
paths in BOPBOP_TEST_PYTHON, BOPBOP_HOUSEHOLD_PYTHON and
BOPBOP_TERMINAL_PYTHON. Browser checks copy sources into a disposable
directory, use locked npm installs and run builds sequentially. Install the
Playwright browsers first. The temporary index includes non-ignored new
files in the leak scan. Keep scratch work under tmp/.

Use [the ticket template](tickets/pending/README.md) for new tickets.
The repository pre-commit hook validates staged ticket metadata and runs
the existing privacy check. Use `python3 scripts/tickets.py --staged` to
inspect the pending commit separately from local edits.
Shipyard supplies the gate and writing conventions. Keep its unattended
code writer disabled here. Its failure handler can publish a work-in-progress
branch. Approval triggers a read-only verification build in GitHub Actions.
The optional Shipyard installation owns runner schedules and skill links.
Keep developer paths out of the tracked configuration. Check its integration
with `bash "$SHIPYARD/agents/build/runner.sh" --project "$PWD" --check-config`.

## Private Terminal releases

Use the [Terminal installation guide](household-terminal.md#deployment)
for identity, runtime directory, HTTPS proxy and the dedicated Python 3.14
environment. Install uv, npm and Playwright. From the source repository,
prepare an approved local commit by its full SHA. The first activation
installs a user service override for the release and session registry.
The base service and its private site file remain installed.

```sh
python3 scripts/terminal-release.py prepare "$sha"
python3 scripts/terminal-release.py activate "$sha"
python3 scripts/terminal-release.py check "$sha"
```

Preparation exports committed files only, installs a CLI renderer, checks
the service dependencies and builds and exercises the candidate under
a disposable HTTPS server with its own tmux socket. The installed user
service uses the same dedicated service venv for each release. Plan any
dependency update separately and retain a compatible rollback environment.
Prepare a second known-good version before a first cutover and supply
`--fallback "$previous_sha"` to activate when available. Failed probes
restore the prior link or remove the first override. A later successful
switch retains the last version for `python3 scripts/terminal-release.py rollback`.
Never remove a release still used by a running pane.

The check compares the process directory, override, manifest, dependency
versions and HTTPS assets. To monitor drift, install a private copy of `scripts/terminal-release.py`
as `~/.local/share/bop-terminal/check-release.py` so the monitor survives
rollback to a release that predates the script. Install the matching
`templates/household/bop-terminal-check.{service,timer}` under the user
systemd directory, then run `systemctl --user daemon-reload` and
`systemctl --user enable --now bop-terminal-check.timer`. Failures appear
in the user journal. Monitoring performs no repair or external delivery.
A bare check detects drift against the active release. Pass the expected
SHA to also detect a different approved release.

Record the revision, runtime probe and prior version per affected service
in the ticket. Private PWA, household worker, Signal and CLI installations
have separate deployment procedures. A Terminal activation leaves them alone.
