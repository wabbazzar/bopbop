# 029 — Keep mail questions in context and review Gmail filters

Status: Verified
Deployment: Deployed
Acceptance: Pending
Approval: 2026-12-30 owner reported the erroneous Chat exchange and requested Gmail filter creation

## Outcome

At 457753b a disposable Chat asking about DMARC mail for quizly.example
gave the private model Quizly tools and returned appRefs.quizly. The
quoted follow-up asking to route reports fell through to ordinary Chat.
The original opener is unknown. The app name matcher from af975ab accepts
domains. The legacy fallback also accepts unrelated suggestions and stale
references. Existing tests cover counts and deck questions separately.

Keep domains and senders out of app selection. Preserve general explanations,
unread counts and explicit app questions. Add separately authorized Gmail
filters for future incoming mail by sender or subject, one label and optional
archive. Review the criteria and effects before writing. Exclude message
access, forwarding, deletion, model-selected actions and changes to old mail.

## Verification

1. Chat routing, 3 points. Reproduce the failure through Chat. Test a topic
   switch, a wrong model suggestion, tools on and off and the quoted follow-up.
2. Google worker, 5 points. Test independent same-account grants, partial
   consent, validation, deduplication and uncertain writes with fake Google.
3. Review and confirmation, 5 points. Test the browser, member boundaries,
   expiry and double submission. Run policy and household gates against
   457753b. Roll back the household web and Google workers and build together.

## Ledger

2026-12-30 · Isolated fixtures only. Keep live OAuth consent and deployment
separate from verification. The existing Google worker exposes only a count.

2026-12-30 · Builders for routing, worker and confirmation UI were the
primary agent and three subagents. At baseline, Chat returned a Quizly
reference for both a domain and a mail question after a deck lookup. A
separate probe accepted a model proposal for Quizly without app evidence.
New Chat tests failed first. The filter request now opens an editable
review. A sender or subject is required. No context can fill these fields.

A disposable end-to-end probe connected Chat, OAuth and the Google worker
to a fake Gmail transport. No calls to create labels or filters occurred
before confirmation. Two confirmations yielded one label and one filter.
Disconnect cleared the draft. The browser fixture originally tried a
redirect unsupported by WebKit interception. It now uses a simulated
grant page. The staged build passed desktop Chromium and mobile WebKit,
including cancel, lost response and reload. The local installer matched
the installed baseline and restored a disposable copy on both explicit
rollback and simulated failed health check. Installation requires host
administrator privileges. Live Google authorization remains untested.

The shared control catalog selected every lane. Verification against
457753b passed with 412 core tests, 152 household tests, 11 browser unit
tests, 54 PWA checks and the Terminal fixture. The opt-in live Ollama
experiment was skipped. No real Gmail or physical device was used.

2026-12-30 · Installed the package from 23aa490. The Google, bridge and
web services reported active, the served page matched the build and
installed checksums passed. The member must grant Google filter access
before saving a rule. No live message or filter was touched.
