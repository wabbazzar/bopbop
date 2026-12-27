# 012 — Stirberry recipe and note workflow

## Cookbook workflow deployed

The [cookbook tools](../pwa.md#household-tool-pilot) support title
search, section reads, current notes and direct append with a receipt.
Chat resolves earlier mentions locally and preserves note text through a
title choice. “What did we change last time?” checks the saved ID against
the cookbook. The live catalog and a mapped recipe read passed. Repeated
appends, a later preview and receipt lookup ran against disposable records
for all seven model selections. This release assumes one mapped cookbook.
Catalog saves, edits, removal and undo remain in Stirberry.

## Work

- In Stirberry, own the [recipe and note tools](../personal-assistant.md#proposed-stirberry-operations),
  examples and validation. Support paged title search across the cookbook,
  a single current recipe section, current notes and append. Use recipe
  revisions and notes revisions independently. A section request should
  avoid fetching or analyzing every recipe.
- Return the note ID and disposition associated with the submitted token,
  including retries after removal. Preserve the existing app's duplicate
  token behavior. Expose a way to reconcile an unknown result. Use
  Stirberry's own link format. Keep the existing browser client compatible.
- In BopBop, consume those definitions through the mapped account. Keep the
  summary feed for cheap previews. Recheck the live target before writing.
  Respect requests to draft or preview. Save explicit, unambiguous personal
  appends automatically under the agreed policy. Preserve pending legacy
  review cards as reviews. Leave grants and source mappings unchanged.
- Compare the cookbook UI with the new tool catalog. Record uncovered actions
  such as saving a catalog recipe, editing ingredients and removing notes.
  Classify effects separately. Undo of an append must target its verified
  note and follow the destructive action policy.

## Test ride and acceptance

Use a disposable cookbook with two similarly named recipes, a recipe
outside the latest 300 and two identical existing notes.

1. Ask for a recipe, switch topics and ask to add a note to it. Clarify
   only when needed. Preserve the note across clarification. Verify the
   link opens the correct recipe and the standalone app shows the note.
2. Ask for ingredients alone, then the latest note. Inspect the bounded
   data sent on each step. Ask for a suggested improvement as a preview,
   then explicitly ask to append it. Only the latter changes the cookbook.
3. Append identical text twice intentionally. Drop one response and retry
   after restart. Exactly two new IDs must exist. Reusing a token with
   different text fails. A removed note stays removed after replay.
4. Change the recipe, disconnect the source or switch accounts before
   execution. Check for stale evidence or denial. Try a read-only member,
   an unmapped member and a stale snapshot. None can cause an unauthorized
   write. An ambiguous receipt stays unknown.
5. Run the [011 model matrix](011-household-tools.md#acceptance). Compare
   request volume, response bytes and time with the original collection
   fetch. Verify receipts in the owning app. Roll back reads independently
   of writes and reconcile any pending tokens before changing write paths.
