# 014 — Migrate remaining household connections

## First operations deployed with per-app rollback

The [installed checks](../research/household-connections.md#installed-checks-on-2026-12-24)
cover mapped reads for both members, app advice and public search.
The [operator guide](../pwa.md#household-tool-pilot) documents action
flags and recovery. Quizly uses the app's study digest and Immich groups
visible assets by date. Signal exposes health and activity only.
TV status could not reach the configured device. TV commands used a
simulated device. All write verification used disposable records.

The [inventory](../research/household-connections.md#inventory) remains
the baseline for all 13 IDs. Full standalone UI coverage, app-specific
failure cases and a physical TV check remain open. Keep the legacy routes
available while retiring individual operations.

## Per-app delivery

Ship one independently reversible operation at a time. Each owner lists
UI actions, help, required permissions, existing automation, tested
operations and explicit gaps. Prefer an existing app implementation.
For external services, maintain a scoped adapter and a named integration
owner. Use the same declaration for Settings, Chat and standalone agents.
The following first checks are a starting sequence for each connection.

| Connection | Acceptance on disposable records |
| --- | --- |
| Calendar | Resolve the right event across a time change. A partial page cannot prove availability. A read-only account gets a draft. With a write grant, an explicit personal event creates one verified ID across retries and invites nobody. |
| Gmail | Return the actual unread inbox count including zero. A failed read stays unknown. Revoke the Google connection and recheck both Google capabilities. |
| Memos | Search and read only the member's memos. Save a private memo once. Reject a different creator, a record from another mapping and a local path supplied as an attachment. |
| Quizly | Per-deck due counts reconcile to active schedules. Ignore removed decks, handle equal titles and link the selected deck. |
| Folio | Resolve two editions with similar titles. Report the selected work's progress and distinguish an unopened book from a missing record. |
| Jellyfin | Match a title and year beyond the latest addition. A lookup never starts playback or incurs a charge. |
| Immich | Locate an authorized asset by date. A preview alone sends no image to a model. A second member cannot open a private asset by ID. |
| Signal | Label health and activity correctly even when stale. Do not infer message contents. Test any sending capability only with a disposable transport. |
| TV | Use the panel's allowed actions on a simulated device. A store search reports a search, a failed launch reports failure and pins remain personal. |
| NaughtyBot | Preserve explicit search, confirmed suggestions, disabled search and blocked terms. Validate result links. Claude and Codex keep native search unless the user requests NaughtyBot. |

## Acceptance and retirement

- For each row run the [011 matrix](011-household-tools.md#acceptance),
  including disabled, stale, unlinked, incomplete, no-match and second-member
  scenarios. Verify a connected service can explain its actual limits.
- Recheck current recipe-to-Calendar planning, personal brief recall, shared
  weekly plans, explicit Artifacts and image destinations. Preserve the
  separate private Terminal and messaging channels.
- Compare answers against source records on disposable fixtures. Switch
  back independently without replaying writes. Remove a legacy rule only
  after the replacement handles its existing examples and the new intent.
  Keep fast summary reads wherever they fully answer the question.
- Reconcile all 13 IDs including the [Stirberry pilot](012-stirberry-tools.md)
  and [cross-app pair](013-cross-app-assistance.md). A migrated connection
  still needs its remaining UI gaps tracked until covered or explicitly
  scoped out.
