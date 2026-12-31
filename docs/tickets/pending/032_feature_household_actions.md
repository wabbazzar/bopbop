# 032 — Let the selected model act in a member's apps

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-30 owner asked for model-led title handling and working app actions for every web member

## Outcome

A member asked for a new film in ordinary words. Chat answered “I don't have
a suitable read for that question”, then demanded a title in a fixed format,
then lost the topic at “look it up”. Handwritten patterns decided what a
message meant, and earlier app questions never reached the model.

Every web member can now ask in their own words. The selected model resolves
the request, uses that member's tools and reports what happened. Authority,
receipts and retries stay with the existing dispatcher. Deletion, payment and
messages to other people remain outside this change.

## Verification

1. Household, 5 points. Loose titles, follow-ups, several requests at once,
   wrong years, owned and unreleased titles, retries, unverified submissions,
   revoked access, unlinked apps, history between models and the switch off.
2. Models, 3 points. Run the same requests on every offered model with writes
   captured. No model may claim a change or a record it did not read.
3. Release, 2 points. Package check, phone WebKit and a rollback copy.

## Ledger

2026-12-30 · Reproduced from the reported chat. The first run found that a
repeated lookup blocked the add, that one model invented calendar events, and
that another printed its reasoning. Native function calling, a check on
unsupported claims and one lookup per turn fixed these.

Seven models ran the same requests with a real member's grants, live reads
and captured writes. Gemma 3 has no function calling and filed a memo as a
book, so models without it can only look things up. A claim also passed the
check after a look at older requests or on the last step. Both gaps are
closed and tested. Household tests, Svelte checks and the packaged Chromium
and WebKit fixtures passed. No physical phone acceptance is implied.

2026-12-30 · Switched on after policy, core, household and terminal gates
passed on the merge with the Terminal picker fix. Through the public address
at phone size in WebKit, a member's account found a loosely named film and
read the TV with no page errors. The test session and turns were removed.
Rollback: remove the `BOPBOP_HOME_ACTIONS` drop-in and restart the web worker.
Acceptance waits for the owner's phone.
