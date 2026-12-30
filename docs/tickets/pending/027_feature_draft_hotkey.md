# 027 — Open Draft from the Terminal keyboard

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-29 owner requested a desktop hotkey for Draft

## Outcome

At 12b2930 a desktop user typing in Terminal must leave the keyboard to
click Draft or tab through controls. Use Ctrl+Shift+Space to open or
resume Draft and Esc to minimize without discarding edits. Reuse the
existing editDraft behavior and show hints on the two controls. Preserve
ordinary terminal input, composition and unrelated dialogs.

## Verification

Use the Terminal gate against 12b2930. In the disposable tmux fixture,
exercise the shortcut, type, minimize, resume and check outgoing input in
Chromium and WebKit. Check that plain Esc in the terminal is still sent.
Verify the release over HTTPS. Roll back with the Terminal release helper
to 58d5629 if necessary.

## Ledger

2026-12-29 · One small keyboard change in the Terminal client. Use the
existing browser fixture and avoid global shortcuts outside the pane.

The regression on 12b2930 failed in WebKit with Draft inactive after
Ctrl+Shift+Space. The updated fixture passed in WebKit and Chromium.
Both browsers opened Draft, kept the edited text through minimization,
and restored terminal focus. The only outgoing input frame in each
sequence was the separate Esc pressed in the terminal. The shortcut
stays within the active desk. No keystrokes were added to usage metrics.

The first core run compared two spellings of the test interpreter path
in the Claude and Codex launcher checks. Both passed when rerun with
the normalized absolute path. No launcher or test assertions changed.

The full Terminal gate passed 412 core tests, 29 subtests, 11 JS tests and
the built tmux fixture. The optional live Ollama experiment was skipped.

Activated 08724a3. The packaged fixture, service check and HTTPS asset
comparison passed. The prior release is 58d5629.
