# 026 — Return to the last Terminal pane in one tap

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-29 owner requested pane switching and immediate deployment

## Outcome

The first phone review highlighted repeated Sessions → Open pane trips.
For someone working between projects, keep the last pane within thumb
reach beside Sessions. Use a pair of opposing arrows in the existing
lavender action style. Use the midnight surface, slate controls, snow text,
mint status and type roles in the [Terminal design](../../household-terminal.md#design-review).
Keep the pane name in the header and in the accessible destination hint.
Avoid another toolbar or overlay.

At 2ace5dc, server/terminal/ui/main.js has neighbor and select. Use the
last distinct live pane in memory or the next neighbor on first use.
Respect the existing unsent work and attached-client checks. Clear history
on lock. Always preserve Sessions, swipe, Alt and direct typing. Ask before
changing session lifetimes. Never add a dependency or send pane IDs to
usage tracking.

## Verification

One slice (3 points). Delegation: subagent — build the UI and Terminal
fixture separately, return files, commands and failures within 40 lines.
Converge honestly or report the precise blocker with the actual evidence.
Never weaken checks. Recheck all gates before committing.

- [x] Switch and return by button. Verify cancellation, single-pane state
  and stable switching with Chromium and WebKit on disposable tmux.
- [x] Inspect desktop and 320px and 390px phones, keyboard open and closed.
  Keep arrows aligned, equal fixed keys, readable labels and visible focus.
- [x] Record term.swap separately in the heat map and verify phone and
  wide layout order without changing the selected pane in report mode.

Run python3 scripts/verify.py --plan --base b5080ea then repeat without
--plan. Check git diff --check and bash scripts/leak-check.sh --staged.
Prepare, activate and check the verified commit per docs/development.md.
Rollback with python3 scripts/terminal-release.py rollback to 2ace5dc.

## Ledger

2026-12-29 · Build on feature/quick-pane. Reuse select and the existing
grid. Reserve eight columns on phone and seven on desktop for fixed
buttons. Use wider Prefix and Shift+Left on the expanded phone keyboard.

2026-12-29 · Builder: subagent (2 agents) for the UI and tmux fixture.
The heat map and weekly advice regressions failed on the previous layout
and recommendation. The new layout keeps the two switching actions adjacent
without another row. Inspected 1350px desktop, 390px and 320px phones with
the keyboard closed and raised. All fixed buttons fit. The 390px heat map
showed five presses across Chromium and WebKit, including the cancelled
switch. Opening that count kept the active pane. Only the action ID goes
to the usage tracker. The review can still suggest retiring the shortcut
when it is unused and upper-screen reaches fall.

The full verification against b5080ea passed 412 core tests, 29
subtests, 133 household tests, 11 JS tests, 54 PWA checks, both household
browsers and the real tmux fixture. The opt-in live Ollama experiment
was skipped. Confirmed the initial desktop welcome in a separate
screenshot and added an assertion for the character on initial load.

2026-12-29 · Activated Terminal 58d5629. The packaged browser suite
passed and the release check verified the running directory and served
HTTPS assets against the exact commit. Rollback points to 2ace5dc.
Owner testing runs independently.
