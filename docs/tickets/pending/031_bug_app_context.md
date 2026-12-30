# 031 — Keep Chat on the current topic across connected apps

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-30 owner requested topic isolation across apps

## Outcome

At 6804bab all 13 apps can inherit an unrelated question beginning
with “How many”. The summary fallback accepts ungrounded model requests
and other routes still match app names inside URLs or email addresses.
Use the current message to select apps and keep short references working.

## Verification

1. Routing, 5 points. Exercise topic changes, genuine follow-ups and model suggestions across
   the app directory with disposable profiles. Check the live-tool and
   summary paths, aliases, implicit requests and existing multi-app flows.
2. Release, 2 points. Run the repository gates against 6804bab. Check the packaged household
   workers and browser together. Retain a rollback of the previous versions.

## Ledger

2026-12-30 · Reproduced unrelated app selections without live account data.
Use fix/app-context for the shared fix and the web half of 028.

The baseline returned “Quizly · deck” for a question about the planets.
Shared matching now hides addresses, bounds follow-ups and independently
checks model suggestions. General Chat omits unrelated summaries. An
unsupported request gets at most one retry without the app list.
The focused tests passed. A separate probe covered all 13 apps, seven
model choices, two tool settings and two topic changes. All 364 simulated
requests returned a general answer without a connector call.

The initial household run exposed an old expectation that an unrelated
question would include a BopThere summary. The member isolation test now
verifies that an ordinary question gets no summary and that explicitly
asking for BopThere returns only the signed-in member's data. This check
passed in isolation. A disposable install restored the previous files
on explicit rollback and after a simulated health check failure.

2026-12-30 · Verified the combined changes against 6804bab. Policy, 412
core tests with 29 subtests, 11 JavaScript tests, the real tmux fixture,
157 household tests, Svelte checks and the packaged Chromium and WebKit
fixtures passed. The live Ollama experiment was skipped. Inference and
external apps used fixtures. No physical device acceptance is implied.

Installed the web package from 2693dec, including the entrance from
c791c82. Three workers restarted, the served index matched and all 47
checksums passed. Repeated the topic and reference checks against the
installed module with synthetic data for all 13 apps. Rollback package
0153d81fe340 contains the previous mail release.
