# 009 — Artifacts and web text size

Status: implemented and deployed, user test ride pending. Independent of the tool console test ride.

## Experience

- Keep paste, drop and file selection in the composer. A draft stays on the
  device until Send or Insert. Offer to save long pasted text separately.
- Provide one chronological library across sessions with search, project and
  type filters, editable titles, Saved, explicit deletion, upload, preview,
  download and reuse. Group related publications. A tmux name is never a key.
- Preserve the source of repeated files while deduplicating identical bytes
  within one account and privacy boundary. Keep Recent for 30 days from last
  use. A star keeps the file until removed.
- Support explicit CLI publication, new personal Signal and Memos attachments
  and sending a selected artifact back. Never harvest a project's scratch files.
- Keep household accounts separate. Combine the owner's sources inside
  the private Terminal origin after unlock. Only explicit selection can
  transfer a private file to a household draft. Opening the library never
  attaches context or sends a message.
- Give the main web app a persistent text size control independent of Terminal.
- Show actual thumbnails in Recent and Saved, including a cover and count
  for grouped uploads. Keep reports inactive until deliberately opened.
- Support touch selection in chat, text and PDF previews, and Terminal.
  Keep vertical swipes available for terminal scrollback.
- In Terminal, queue multiple attachments in paste order. Display a count,
  numbered previews and individual remove buttons. Keep Sessions within
  reach beside Send on phones and put Back in the existing terminal header.

## Test ride

Paste a screenshot, remove it, then paste again and send. Find the image on
another device, star it and attach it to another agent. Rename the session.
Publish a report with screenshots and open it on the phone. Check another
member cannot see it. Try changing text size, reloading and resuming chat.

## Verification and limits

Household checks cover authentication, member isolation, deduplication,
expiry and stars, local image routing, text context, paste cancellation,
reuse, image and text thumbnails, grouped covers, filtering, an interactive
report, a PDF first page and text size after reload.
The isolated Terminal fixture covers real tmux image and text insertion,
a virtual passkey, a combined browser feed, explicit staging and revocation.
The Memos cursor and delivery adapters use disposable data and mocked sends.
Physical phone behavior and real outbound delivery remain unverified.

See [household usage](../pwa.md#artifacts) and
[private deployment](../household-terminal.md#private-artifacts) for scope,
storage limits and connector configuration. Files never cross the two
libraries implicitly. Private publication and personal imports use the
private library. Household file reuse from Terminal requires an explicit action.
