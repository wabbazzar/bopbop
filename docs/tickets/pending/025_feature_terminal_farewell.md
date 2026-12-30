# 025 — BopBop waves goodbye after a Terminal session

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-29 owner requested a playful character after ending a session

## Outcome

Give the operator a small celebratory moment after a confirmed end, with the
next session one tap away. At 62400c9 the desktop `#empty` in
`server/terminal/ui/index.html` shows a glyph, while the phone hides the
desk and shows Sessions. In `ui/main.js`, `detach` also runs before the
manage request. Reserve the farewell for success and genuine session expiry.
Keep ordinary detachment and failed confirmations distinct.

Use the existing Pearl SVG and motion tracks. Give BopBop a playful reaction
on tap and keyboard activation. Use the dark field (#101225), panel
(#1b1e37), bright heading (#f2f2ff), muted text (#b0b6d3), lavender action
(#b6adff) and gold star (#ffb950). Keep the character above the main action
on desktop and beside a short message on phones. Preserve the session list
and its 44px controls. Reuse system type, with a bold heading and lighter
guidance. No new dependencies or remote assets. Ask before changing the
session lifecycle or activating a release.

## Verification

One slice (3 points). Delegation: subagent. Build the Terminal splash and
exercise it with real tmux sessions in `server/terminal/test.mjs`. Return
changed files, commands, counts and blockers within 40 lines. Preserve
existing assertions and report failures.

- [x] Show BopBop after a successful End. Keep cancellation, failed End,
  simple Detach and choosing another pane accurate.
- [x] Verify a visible reaction to activation and respect reduced motion.
- [x] Inspect desktop, 320px and 390px layouts and landscape. Keep New
  session and the next pane usable. Check mobile WebKit and Chromium.

Run `python3 scripts/verify.py --plan --base 62400c9` and repeat without
`--plan`. Check the staged diff and run `bash scripts/leak-check.sh --staged`.
Revert the UI commit for rollback. Try a real phone before owner acceptance.

## Ledger

2026-12-29 · Plan a responsive scene with one shared character. Preserve the
existing confirmation and authorization checks. Record release separately.

2026-12-29 · Builder: subagent (2 agents). The new test failed against
62400c9 because the original view had no farewell. The built Terminal
fixture passed in Chromium and WebKit with real tmux sessions. Click,
Enter and Space change the character's expression. With reduced motion
the browser reported zero running animations. The negative cases covered
Detach, cancelling End, a mismatched name and a server conflict.

Inspected the desktop and mobile renders. Moved the character above
the list on phones and allowed room for the bounce at narrow widths.
The existing SVG and motion data ship in the Terminal bundle. The live
service and physical phone test ride remain separate.

A screenshot of a second End attempt exposed a stale confirmation
warning over the farewell. Detach now clears the outgoing pane's toast
before shutdown. The wrong-name then successful End regression passed,
along with the separate reduced-motion check.

The full gate passed policy, 412 Python tests, 29 subtests, 132 household
tests, 11 JavaScript tests, both household browser engines, 54 PWA tests
and the Terminal fixture. The optional live Ollama experiment was skipped.
The final scanner and farewell changes also passed their focused reruns.

2026-12-29 · Activated 2ace5dc. The isolated release fixture and live HTTPS
asset comparison passed. The owner is testing independently.
