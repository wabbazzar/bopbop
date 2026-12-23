# 010 — Button usage and weekly reviews

Implemented for the household owner and private Terminal. User test ride pending.

## Behavior

- Show a heat map of signed-in controls, including shortcut buttons and
  Artifacts. Group repeated controls by purpose across chats and tmux sessions.
  Keep phone and wide layouts separate. Count trusted activations and picker
  changes. Track visibility by day so unseen buttons do not look unused.
- Count recognized leading slash commands in text-only submissions.
  Keep unknown names in one bucket. Exclude input streams and command arguments.
- Recommend reversible changes using the last completed Central week. Consider
  frequent high reaches, controls visible on several days with no presses,
  common two-step actions and repeated commands. Suggest a shortcut that
  inserts a draft and leaves submission manual. Never apply suggestions.
- Use the shared fixed catalog for client and server validation. Store only
  daily counts and derived weekly reports. Keep household and private data
  separate. Lost requests can undercount usage. Visibility is an estimate
  based on viewport intersection.

## Verification

Use [household fixtures](../pwa.md#household-app) and the
[Terminal fixture](../household-terminal.md#deployment) to check owner
isolation, report rendering and command argument exclusion. Simulate the
weekly boundary, repeated runs and expiration with disposable storage.
On a phone, use **Settings → Heat maps** to compare Chat with Terminal after
trying a pane switch and a slash command. Verify **Sessions → Heat map** opens
the same private report. The Settings shortcut keeps counts on the private
origin and leaves the active pane untouched. Review the first full week
before deciding to move or remove controls.
