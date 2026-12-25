# 010 — Button usage and weekly reviews

Implemented for the household owner and private Terminal. User test ride pending.

## Behavior

- Show a heat map of signed-in controls, including shortcut buttons and
  Artifacts. Group repeated controls by purpose across chats and tmux sessions.
  Render each screen as an interactive layout using fixed control IDs and
  generic placeholders. Selecting a key shows counts and reach details
  without sending input or running the control. Keep the full list as an
  index into the maps. Keep phone and wide layouts separate. Count trusted activations and picker
  changes. Track visibility by day so unseen buttons do not look unused.
- Count recognized leading slash commands in text-only submissions.
  Keep unknown names in one bucket. Exclude input streams and command arguments.
- Recommend reversible changes using the last completed Central week. Consider
  frequent high reaches, controls visible on several days with no presses,
  common two-step actions and repeated commands. Suggest a shortcut that
  inserts a draft and leaves submission manual. Never apply suggestions.
- Use the shared fixed catalog for client and server validation. Store only
  daily counts and derived weekly reports. Keep household and private data
  separate. Within each service, combine all owner devices by layout and
  Central day. Count Terminal **/** and **$** as buttons. Only Draft
  contributes command names. Keep retired Direct input counts available
  for old clients and exclude them from advice. Lost requests can undercount
  usage. Visibility is an estimate based on viewport intersection.

## Verification

Use [household fixtures](../pwa.md#household-app) and the
[Terminal fixture](../household-terminal.md#deployment) to check owner
isolation, report rendering and command argument exclusion. Simulate the
weekly boundary, repeated runs and expiration with disposable storage.
The unit checks cover catalog membership and key order. Browser checks
inspect Sign out and Lock without activating either, locate Settings from
the index and verify the phone and wide shortcut rows.
The household tests combine independent owner logins and check that one
day stays one day. The Terminal fixture checks WebKit taps from a new
Chromium login, including phone and wide totals, individual symbol keys,
and the separate Draft map. Up and Down retain their existing counts after
moving to the fixed row. Browser checks cover keyboard-free navigation,
equal button widths and alignment with Left and Right on phones. They
also verify that Shift+Left reaches tmux and appears in the report
without incrementing plain Left.
The weekly test covers both layouts and
excludes retired controls and report navigation from recommendations.
On a phone, use **Settings → Heat maps** to compare Chat with Terminal after
trying a pane switch and a slash command in Draft. Verify **Sessions → Heat map** opens
the same private report. The Settings shortcut keeps counts on the private
origin and leaves the active pane untouched. Review the first full week
before deciding to move or remove controls.
