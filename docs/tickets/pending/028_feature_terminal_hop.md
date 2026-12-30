# 028 — A smooth transition into Terminal

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-29 owner requested a fun transition from the web app to Terminal

## Outcome

Ease out of Chat on click and bring the workspace into view when ready.
Keep input available during the transition. Respect reduced motion and
leave standalone Terminal and the other private views unchanged.

## Verification

Check fast and delayed embedded launches, reduced motion and the 320px,
390px and desktop layouts. Check compressed CSS and JS against the
original files. Run the Terminal gate against 90b77ac. Verify the live
release and compressed responses. Rollback target c85006a.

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

2026-12-29 · Owner feedback supersedes the initial design. The 900ms
overlay ran after the frame handshake and was removed on the first
interaction. The live script transferred 713296 bytes without compression.
Rework the entrance in the existing ticket and keep the old ledger above
as release history.

The revised greeting uses a 24px icon that moves two pixels in the
existing Back button and settles over 1.5 seconds. The first compression
check failed on the original bundle with identity instead of Brotli.
The revised fixture compared decoded Brotli, gzip and uncompressed
responses against the built JS and CSS. A first layout check assumed
Sessions was always open. The corrected check covers both the restored
pane and Sessions, including Lock at 320px. Inspected 320px, 390px
and desktop renders. Tested a delayed entry, automatic restoration,
the visible animation, final static icon and reduced motion.

The Terminal gate passed 412 core tests, 29 subtests, 11 JS tests and
the real tmux fixture. The opt-in live Ollama trial was skipped.

Activated eb54323 and verified the packaged fixture and live assets.
With Brotli enabled the server returned 172305 bytes for the script
and 9385 bytes for the stylesheet, down from 713296 and 41895.
Rollback points to c85006a. Device timing was not measured.

2026-12-30 · The back button alone left an abrupt cut between screens.
The embedded workspace now fades and settles over 260ms once visible.
The gate appears only on slower launches. Checked visibility, reduced
motion, restoration, input and the separate private views in the built
fixture against 6804bab. The web side ships with 031.

2026-12-30 · Activated Terminal 68f8a7b. The packaged fixture, service
check and six served asset variants matched. Rollback target 6b9c0d6.
The web launch now starts fading immediately, hides the loading message
on fast connections and handles cancellation, late grants and failed
requests. The old build failed the delayed-grant test. Chromium passed
the revised tests with a simulated frame. The Settings check now verifies
initial heat map visibility before browser automation scrolls the dialog.

2026-12-30 · The web half shipped with 2693dec. An additional check
loaded the built web client and installed Terminal bundle together with
a simulated session list in Chromium and phone-sized WebKit. Both fades,
the visible workspace and Back passed. Device acceptance is pending.

2026-12-30 · Reopened after the owner saw a fade followed by a hard cut.
At c7b93e7, delaying the frame 550ms and entry 400ms made both Chromium
and WebKit switch the visible loading message and frame from (1, 0)
to (0, 1) in one frame. The clients shared a boot signal since 5168a61.
The two animations added in 68f8a7b and c791c82 left that swap intact.
A delayed stream painted text after the workspace animation had ended.
Checking animation names alone missed both cases.

Builder: one subagent for the host and its test, inline for the Terminal
handshake and real tmux verification. Crossfade the full-size frame when
the workspace or unlock prompt is available. Check intermediate opacity,
initial pane output, delayed entry, Back, reduced motion and private views.
Run both gates against c7b93e7. Keep the prior builds available for rollback.

Both new regressions failed on the old build. The host provided a
zero-height frame in an 850px viewport and Terminal signalled ready
while entry was still blocked. The revised frame has its final size
during startup. With an artificial connection delay the first blended
frame had 0.6% opacity in Chromium and 1.1% in WebKit. With a separate
600ms stream delay, both browsers showed progressively brighter pane
text. Fast launches, cancellation, failure, Back and reduced motion
passed in the packaged browser fixture.

An extra local fixture encountered a 409 creating a disposable tmux
session. The clean Terminal gate passed session creation and the new
delayed stream test along with 412 core tests, 29 subtests and 11 JS
tests. The opt-in live Ollama test was skipped.

2026-12-30 · Deployed 219498d to both clients. Terminal preparation
passed the real tmux test again. The live service check, six compressed
and uncompressed Terminal responses, 42 web checksums and served index
passed. The installed builds passed the original delayed launch probe
in Chromium and WebKit. The household suite passed all 157 Python tests.
Rollback targets are Terminal 68f8a7b and web package 82b704cf9fc1.

For device acceptance, refresh Chat, open Terminal with a saved pane,
then try a slow reconnect. Check that the loading message fades away,
the terminal text comes in smoothly and Back works during launch.
