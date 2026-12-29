# 024 — Find a Terminal project by typing

Status: In progress
Deployment: Pending
Acceptance: Pending
Approval: 2026-12-29 owner requested desktop and iPhone project suggestions

## Outcome

At b5080ea both New session buttons open the same native project select
(`server/terminal/ui/index.html`, `newSession` in `ui/main.js`). Let the
operator narrow projects with a few letters, check the destination and
continue to the session name without opening a system picker.

Keep Home and the exact roster from `server/terminal/mux.py` functions
`projects` and `create`. Prefer case-insensitive prefixes over other matches.
Confirm by tap or Enter. Never silently start from a partial or stale name.
Preserve the project usage identifier and keep typed text local. Ask before
changing directory access or activating a release. No dependencies, new
endpoints, stored search history or changes to other selectors.

Use the existing 19px title, 16px input and 14px labels. Retain the dark
field (#101225), panel (#1b1e37), light text (#f2f2ff), muted labels
(#b0b6d3), lavender focus (#b6adff) and warm warning (#ffc781).
Keep the active result distinct and touch rows at least 44px tall.
Fit the results to the keyboard space. Omit a separate search button.

## Verification

One slice (3 points). Delegation: subagent. Build the picker in the Terminal
UI and exercise both entry points in the isolated Terminal browser fixture.
Return changed files, checks, test counts and blockers within 40 lines.
Use real results, keep all existing checks and report any failed checks.

- [ ] Type, navigate by keyboard, dismiss and choose a result without
  starting a session. Show a useful empty state and reject unknown paths.
- [ ] Keep the query on roster refresh. Confirm the chosen project launches
  in the expected real tmux directory in `server/terminal/test.mjs`.
- [ ] Inspect desktop, 320px and 390px phone layouts, keyboard and rotation.
  On an iPhone, try a partial name, tap a result and launch a named session.

Run `python3 scripts/verify.py --plan --base b5080ea` and repeat without
`--plan` for policy, core and Terminal. Check the staged diff and run
`bash scripts/leak-check.sh --staged`. Revert the feature commit to roll
back the picker. Deployment and owner acceptance are separate.

## Ledger

2026-12-29 · Start from b5080ea on a local feature branch. Verify the
built client with disposable HTTPS, Chromium, WebKit and tmux. No live
service changes.
