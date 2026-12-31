# 024 — Find a Terminal project by typing

Status: Verified
Deployment: Deployed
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

- [x] Type, navigate by keyboard, dismiss and choose a result without
  starting a session. Show a useful empty state and reject unknown paths.
- [x] Keep the query on roster refresh. Confirm the chosen project launches
  in the expected real tmux directory in `server/terminal/test.mjs`.
- [x] Inspect desktop, 320px and 390px phone layouts, keyboard and rotation.
- [x] Leave the field in every way a phone allows, with a late click, a
  closing keyboard and unfinished, dictated or unknown text. Reach a real
  session at the top level and inside the frame, or see what to do next.
- [ ] On an iPhone, try a partial name, tap a result and launch a named session.

Run `python3 scripts/verify.py --plan --base b5080ea` and repeat without
`--plan` for policy, core and Terminal. Check the staged diff and run
`bash scripts/leak-check.sh --staged`. Revert the feature commit to roll
back the picker. Deployment and owner acceptance are separate.

## Ledger

2026-12-29 · Start from b5080ea on a local feature branch. Verify the
built client with disposable HTTPS, Chromium, WebKit and tmux. No live
service changes.

Baseline `python3 scripts/verify.py terminal` passed 409 Python tests,
15 subtests, 11 browser unit tests and the Terminal fixture with both
engines. The live Ollama trial was skipped. Plan one picker and fixture
change with a shared keyboard and touch interaction. Builder: subagent
(2 agents). Check the resulting layouts before recording verification.

The original select kept Home after typing `amp` in the new test. WebKit
initially appended text to Home. On focus the field now shows the last
choice as a placeholder and restores it on an unedited blur. Rendered
results covered the next label in the first preview. Inline results now
leave the name field labeled and the query stationary. Inspected 1350px
desktop, 390px and 320px phones and 568px landscape with resized viewports.

An independent fixture failure reproduced a dropped long-press selection.
A status update triggered another identical resize and tmux repainted.
3a39fd1 suppresses the redundant request and checks clipboard contents
across a resize notification. Its isolated Terminal run passed with the
original project selector.

The combined gate against b5080ea passed policy, 409 Python tests,
15 subtests, 11 JavaScript tests and the built Terminal fixture. The
optional live Ollama trial was skipped. The desktop test added a matching
directory during editing. Chromium launched the real CLI in the selected
directory. Mobile WebKit exercised tap selection and focus. Deployment
and a physical iPhone test ride remain pending.

2026-12-29 · Activated 2ace5dc. The isolated release fixture and live HTTPS
asset comparison passed. The owner is testing independently.

2026-12-30 · The owner could not start any session from an iPhone. The
installed press counts agree. The last two days on the native select show
one Project press and one Start session press each. The first day on this
picker shows four Project presses, no Start session press and a Cancel.

Cause: the picker accepted a project only through Enter or a click on a row
while the field still had focus. Every other exit hid the list, kept the
unfinished text and set a validity error with no visible explanation. On a
phone those exits are ordinary: Done or the arrows above the keyboard, a blur
before the click, and a full name in other capitals. Spaces or a full stop
from dictation or swipe typing matched nothing. The earlier check used one
Playwright tap with focus intact, the one path that worked, so its "tap
selection" result did not cover a phone.

Leaving the field now resolves an exact or single match in the field itself.
Several matches or none keep the list open with a message. The list holds
still from press to click, viewport scrolling no longer moves it, and the
phone dialog stays at the top so the keyboard cannot shift a row. Rows are
real buttons. Enter also works while the keyboard is composing.

WebKit source for iOS (safari-7622 and 7624 branches) does not support one
theory: preventDefault on pointerdown also suppresses the mousedown that
would blur the field, and the click still follows. A plain tap on a row with
the keyboard open may therefore have worked. Which exit the owner hit is
unknown. No physical iPhone or iOS simulator was available.

`pickProject` in `server/terminal/test.mjs` drives eleven flows in WebKit on
phone screens, at the top level and in the frame. It plays pointer and touch
events, blur, keyboard close and viewport scroll before a click at the same
point.
On 8a8ca06 ten of eleven failed in each context and only the plain tap passed.
All 22 pass now, ending in tmux sessions whose directory is checked.
Desktop checks add a mouse click, Tab from an unfinished name and Enter
during composition. The last two fail on 8a8ca06. Inspected 390px and 320px
screens at 844, 427 and 303px heights.

The first gate run failed on a separate fault. Under load tmux can report a
just-created session before it knows its path. `mux.execute` stripped that
empty last field, the row was dropped and Start session answered "Choose a
different name" although the session existed. It happened in 3 of 200 shell
sessions on a busy machine and none of 200 on an idle one. The row is kept
now, and `fixture.py` checks it.

2026-12-30 · The combined gate against 8a8ca06 passed policy, 412 Python
tests, 29 subtests, 11 JavaScript tests and the Terminal fixture. The live
Ollama trial was skipped. Activated 4c24dbb. The isolated release fixture,
the release check and the live HTTPS assets matched. The tmux server and all
panes kept their process IDs across the restart. The previous release is
219498d. An iPhone test ride remains pending.
