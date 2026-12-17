> Superseded draft, preserved for discussion. Not an implementation spec.

# BopBop Refresh Command

Status: Draft proposal; not implemented. The behavior below describes the
requested feature. See the implementation notes for current code and unresolved
design questions before building it.

## Purpose
The **refresh** command is a lightweight way to re‑initialize the local BopBop environment without restarting the entire process. It clears cached state, reloads configuration files, and restarts any background workers that may have become stale.

## Usage
```bash
bopbop refresh
```

### Options
- `--force` – Force a full restart even if no changes are detected.
- `--quiet` – Suppress progress output; useful in scripts.

## What it does
1. **Clear temporary files** – Deletes the contents of `tmp/` and any other transient directories.
2. **Reload configuration** – Re‑reads `server/settings.py`, `bin/bopbop.cfg`, and any user‑specific context files.
3. **Restart workers** – Sends a graceful shutdown signal to all running worker processes and spawns fresh instances.
4. **Refresh caches** – Clears in‑memory caches used by the model loop and tool adapters.

## When to use
- After modifying configuration or environment variables.
- When background workers appear unresponsive.
- During development when you want a clean state without killing the terminal session.

## Caveats
- The command does **not** restart the main BopBop process; it only touches child components.
- Persistent data (e.g., Signal conversation history) is preserved.
- If you have unsaved work in Neovim, make sure to save before running refresh.

## Proposed implementation map

| File / area | What to change or investigate |
| --- | --- |
| `bin/bopbop` | Add a `refresh` subcommand and parse `--force` / `--quiet`. A new CLI process needs an explicit way to address the running session it should refresh. |
| `bin/bopbop-local.py` | Define refresh behavior for the local loop and expose a callable helper if needed. Keep model execution independent of terminal presentation. This filename uses a hyphen. |
| `bin/bopbop_tui.py` | Coordinate refresh with the active turn, pending attachments, prompt draft, and side pane. Preserve unsaved editor buffers and avoid silently replaying tool calls. |
| `server/settings.py` | Reuse the existing `load()` / `snapshot()` behavior. Saved preferences are already read for new server turns; distinguish reloading those preferences from changing process environment or importing Python code again. |
| `bin/bopbop_worker.py` | Reuse `TurnWorker.close(cancel=True)` for owned worker cleanup. Workers are created per turn; define whether refresh waits for or cancels a running turn, then let the next turn create its worker normally. |
| Temporary files | Identify refresh-owned temporary artifacts before adding cleanup. Do not delete the entire repository `tmp/` tree: it can contain useful probes and unrelated work. A new utility module is only needed if this gains a separate responsibility. |
| Actual cache owners | Inventory caches before adding reset methods. Terminal directory/preview caches live in `bin/bopbop_tui.py`; model cache telemetry is not a local cache to flush. There is no `server/cache.py` today. |
| `docs/tickets/005-bopbop-refresh-command.md` | Keep the agreed scope, implementation, verification, and user test ride in sync. |

## Resolve before implementation

- Choose the target: current local terminal session, installed server, or both.
  A standalone `bopbop refresh` process cannot directly mutate another process's
  Python objects. Define session discovery/control or an in-session command.
- There is no `bin/bopbop.cfg`. Installed env configuration normally lives in
  `~/.bopbop/env`; saved server preferences normally live in
  `~/.bopbop/data/agent-settings.json`. `server/settings.py` is source code, not
  a configuration file to reread as data.
- Define `--force` precisely, including treatment of an active turn. Keep the
  promise of not restarting the main process consistent with the flag's meaning.
- Specify which caches and temporary files refresh owns, and what remains
  intact: conversation history, user files, unsaved editor text, and unrelated
  sessions/processes. Do not turn generic cleanup into broad deletion.
- Add tests for session targeting, active-turn behavior, cleanup boundaries,
  configuration visibility on the next turn, and quiet/error exit behavior once
  the design is settled. Follow the repository's Python suite gate.
