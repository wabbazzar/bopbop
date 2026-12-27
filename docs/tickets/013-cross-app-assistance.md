# 013 — Cross-app work and optional specialist consultation

## Travel workflow and app advice deployed

The [installed worker](../pwa.md#app-advice) uses Shredly’s configured
DeepSeek route for advice. The app supplies its model router, prompt,
training insights, spend checks and harness. Chat supports automatic,
explicit and disabled consultation per member. The live advice request
kept the Chat model selected. A different account without a mapping was
denied. The agent has no write tools. History and placement go directly
to the same MCP server as the standalone app. A combined comparison
and advice request computes the difference before consulting the app.
Today's workouts come directly from Shredly's calendar. Every placement
checks the saved schedule through a separate read.

The [disposable check](../research/household-connections.md#pilot-results)
verified placements through the actual Shredly MCP and read back the
calendar. A separate process loaded Shredly’s standalone context reader
and prompt. Each placement appeared once on its scheduled date, with no
placement the following day. Ambiguous workout choices preserve the date
and recheck both the trip and workout ID. Duplicate trip names show
numbered choices with dates. The choice survives reordering, and a
replacement with identical dates and title stops the action. BopThere
normally supplies only dates. Chat asks for the home date, rechecks the
selected trip and schedules a day, without promising an hour. The live
read had no matching upcoming trip. Zoned arrivals,
standalone end-to-end conversation parity and persistent handoff remain
open.

## Work

- Discover an app's optional agent separately from its tools. Support
  standalone use, a changed display name and tools available before an
  agent ships. Keep app rules and schemas with their owners.
- In BopThere, expose authorized trip matching, status and return instant
  with time zone. Distinguish proposals in review cards from saved changes.
  In Shredly, connect the existing account-scoped history and scheduling
  tools. Check session grouping, paging and local calendar semantics.
- Follow the [consultation decision](../personal-assistant.md#direct-tools-and-specialist-agents).
  Prefer direct operations for clear tasks. Consult automatically when the
  specialist's model, prompt, history or harness could materially improve
  the result. Honor named requests. Pass a focused question and authorized
  facts. Keep the parent provider fixed and enforce the specialist's allowed
  route. Bound nested calls and prevent cycles.
- Record who proposed and who executed each action. One caller owns each
  effect. Share the receipt across retries. Measure cost, delay and
  corrections against direct calls on matched fixtures.

## Acceptance

Run the [trip and workout case](../personal-assistant.md#first-cross-app-acceptance-case)
through the [model matrix](011-household-tools.md#acceptance). Include
overnight travel across time zones, a cancelled trip, ambiguous workouts,
a disconnected app and a lost acknowledgement. Check the actual calendar
in Shredly, an unchanged trip and one placement alongside existing training.

Compare “What training would you suggest?” with “Schedule the saved workout.”
The first produces advice only. For the second, verify the same operation and
outcome through the standalone agent and BopBop on separate fixture copies.
A rejected specialist route must disclose no records. If an explicitly
requested agent is unavailable, say so. Test an app without an agent and
a renamed agent. Keep personal chat histories separate.

Before adding persistent handoff, settle which task details should follow
a person between interfaces. The first version can resume from a verified
app record and receipt.
