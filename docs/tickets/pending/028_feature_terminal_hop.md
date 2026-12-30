# 028 — BopBop jumps into Terminal

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-29 owner requested a fun transition from the web app to Terminal

## Outcome

Make the switch from Chat to Terminal feel like BopBop hopping into the
prompt. At db211ca the web app reveals the frame and replies to
terminal-ready with watch-activity in src/household/+page.svelte.
Use the existing parent handshake in server/terminal/ui/main.js to play
once on entry with a launch grant. Keep other frames and standalone starts
unchanged. Preserve authentication and the existing fallback.

Reuse the local BopBop icon, a lavender chevron (#b6adff), a mint cursor
(#74e4bc) and gold sparks (#ffb950) against midnight (#101225). Let the
cursor spring under the landing and release the character into the terminal.
One brief wordless flourish. Never block a click, focus or typed character.
Respect reduced motion. No new service, dependency or outside assets.

## Verification

One slice (2 points). Delegation: subagent for the built frame regression.
Check a real embedded launch, first interaction, cleanup and reduced motion,
plus standalone and heat map exclusions. Inspect desktop and phone renders.
Run python3 scripts/verify.py --base db211ca for the Terminal gate, then
prepare, activate and verify the release. Roll back to 08724a3 with the
release helper if needed.

## Ledger

2026-12-29 · Use the isolated feature/terminal-hop branch. Play on the
Terminal side so the host can show connection errors normally.

2026-12-29 · Builder: inline for the entrance with a subagent for the
regression. The built embedded frame passed the click-through, cleanup,
reduced motion and separate view checks. Inspected the real frame at
320px, 390px and 1350px. The glow stays behind the chevron and the
character clears the cursor on its rebound. Checked keyboard dismissal
and natural completion in Chromium and WebKit with the local animation.
The first combined verification process terminated with status 143 during
the core suite. Rerun independently before release.

The independent gate passed 412 core tests, 29 subtests, 11 JavaScript
tests and the built Chromium and WebKit tmux fixture. The optional live
Ollama experiment was skipped.

Activated c85006a. The packaged fixture and live HTTPS comparison passed.
The rollback release is 08724a3. Chat and its worker stayed unchanged.
