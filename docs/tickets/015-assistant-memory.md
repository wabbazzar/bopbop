# 015 — Evaluate personal memory and task continuity

## Seven-model evaluation and persistence trial complete

The [results](../research/household-memory.md) cover four methods at
three history sizes, all seven installed models, a separate single-question
test, durable write and lookup costs, grant replacement and deletion.
Current references gave six models 10/10 on the small batch. Qwen failed
the batch format. Retain the existing 35-day limit. Reuse the existing
app IDs and receipts for follow-ups. The SQLite experiment uses temporary
state. Real cross-app handoff, broader subject resolution and sharing
decisions remain open.

## Work

Follow the [memory experiment](../personal-assistant.md#memory-research-and-proposed-experiment).
Build dated, synthetic histories for two members with overlapping names,
shared events, changed preferences, past briefs, attachments and verified
app receipts. Reserve separate evaluation cases before tuning retrieval.

Compare the current prompt window, indexed lookup, semantic retrieval and
a small set of durable references on the same questions at growing history
sizes. Hold the answering model fixed within each comparison. Repeat for
each enabled model. Score source retrieval separately from answer accuracy.
Compare retrieval latency, storage growth, prompt size and ongoing write
cost as well as the cost of answering.

## Acceptance and decision

- Answer “What changed last time?” using a receipt. Distinguish drafts,
  completed changes and subsequent reversals. A current app read supersedes
  stale memory. Report when historical evidence is missing.
- Test new Chat, provider switch, disconnect, deletion, account relinking
  and moving between standalone and household Chat separately. Check
  derived indexes and cached evidence. A prior attachment mention cannot
  silently attach the file. A second member's private history stays private.
- Compare a consultation for one shared dinner with permanent household
  preferences. An unanswered request leaves the answer unknown. Identify
  which facts would require a sharing or reuse decision.
- Publish held-out accuracy, correct abstentions, stale answers, median
  and 95th percentile delay, cost and storage by method. Disqualify any
  design that discloses another member's data. Recommend the simplest
  reliable design and identify retention, deletion, sharing, handoff and
  performance decisions needed before production use.
