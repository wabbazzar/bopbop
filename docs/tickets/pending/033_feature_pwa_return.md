# 033 — Refresh BopBop in place and keep the web login

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-31 owner requested in-app updates and sign-in like Shredly and BopThere

## Outcome

At c927bcd the worker waits for all tabs to close and web sign-ins expire
after 12 hours. Detect a newer build while BopBop stays open. Offer a
refresh inside the app and update on a safe return without losing work.
Match the 30-day web login in Shredly and BopThere. Preserve explicit
sign-out, expired session rejection and the separate Terminal lock.

## Verification

1. Browser, 5 points. Verify detection, activation, an open second tab,
   safe return and deferral for input or a running task. Keep private data
   out of caches. Run household and private PWA checks.
2. Authentication, 2 points. Verify cookie and server deadlines together,
   next-morning access, expiry and revocation with disposable logins.
   Compare installed files and keep rollback copies.

## Ledger

2026-12-31 · Isolated fix/pwa-return from c927bcd.

1. Web updates · builder: subagent (1 agent). The two-tab regression failed
   on the missing Refresh button at c927bcd. All three browser projects now
   observe activation with both tabs open, retained input and an offline
   shell. Household Chromium and WebKit also defer for a draft and refresh
   automatically on a clean return. Keep the prior static cache for tabs
   still running the last build. Older clients need one page load to start.
2. Login · builder: subagent (1 agent). Server and cookie deadlines are fixed
   at 30 days from the next password login. Tests cover the next day, the
   final second, expiration, the old 12-hour deadline and logout.

Verification against c927bcd passed policy, 412 core tests, 11 JS tests,
190 household tests, both Svelte checks, 57 private browser tests and the
Terminal and household fixtures. The optional live Ollama experiment was
skipped. No model behavior changed.

Household build 1798730979128 and login code matched the installed manifest.
Public index, version and worker returned 200 with no-store and matched the
release. The release installer can restore backup 71fa3aa878f4 with its
rollback argument. Both manual and failed-health-check rollback passed on
disposable copies. Private build 1798730941755 was exchanged atomically with
1797987498666. Its served index, worker and version matched the build.

Owner acceptance pending. On an installed phone, return with a draft after
a release, clear the draft to reveal Refresh, then confirm a clean return
after 30 seconds on the following release. Check next-morning access after a
new login. The return greetings are design previews only.
