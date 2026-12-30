# 030 — Match desktop scrolling and hold the wheel to move through history

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-30 owner requested regular desktop speed and middle-button scrolling

## Outcome

At 457753b the browser leaves wheel input to the emulator and tmux bindings.
Match the owner's desktop pace of 12 history lines per notch or four
reports in a mouse-aware application. Hold the middle button and move
above or below the starting point for continuous scrolling. Increase
speed with distance. Preserve touch gestures, typing and Back to live.

## Verification

One 3-point phase. Check tmux history position, mouse reports in a
foreground app, direction changes, release and touch in the disposable
Terminal fixture. Run the Terminal gates from 457753b. Prepare the exact
commit, activate and check the service. Roll back to eb54323 if necessary.

## Ledger

2026-12-30 · Compared the active desktop and browser client types and
wheel bindings. The mobile and desktop bindings differ. Preserve the
operator's tmux configuration.

Builder inline for a single gesture and its tests. The first single-notch
test failed at zero history lines. The new path uses the same bounded
pane routing as touch. The first middle-button release triggered Linux
selection paste into Draft. Capturing that gesture protects the input.
Check the neutral zone, reversal, pointer release, fractional movement
and both scroll directions in the shell and foreground app.

The policy, core and Terminal gates passed against 457753b. The live
Ollama experiment was skipped. A separate Chromium and WebKit probe
recorded 4 and 26 steps for short and long drags over equal intervals.
Capture outside the grid, release, window blur and detach all passed.

2026-12-30 · Prepared and activated 6b9c0d6 separately from the household
changes. The service check and all six served JS and CSS variants passed.
Rollback target eb54323. Physical mouse and trackpad acceptance pending.

2026-12-30 · Owner reported insufficient response at distance. Increase
speed quadratically beyond the seven pixel neutral zone with a cap of
540 wheel reports per second. The real tmux regression checks a long
drag passes 155 history lines within a second, pauses and reverses.
Policy, core (412 tests, 29 subtests) and Terminal (11 JS tests and
Chromium and WebKit fixtures) passed against 6804bab. The optional live
Ollama trial was skipped. Rollback target 6b9c0d6.

2026-12-30 · Activated 68f8a7b and verified the service and six asset
variants. To check physically, hold the middle button over pane history,
move 40 then 200 pixels above the anchor, return to center, reverse
and release. Expect faster travel, pause, reversal and a clean stop.
