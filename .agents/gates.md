# BopBop verification gates

Read [AGENTS.md](../AGENTS.md) and the [development guide](../docs/development.md)
before editing. Start a focused branch in a clean worktree. Record the base
commit, failing interaction and relevant baseline. Never clean someone else's
changes or build into an installed service. Use the
[ticket workflow](../docs/tickets/pending/README.md) for multi-step work.
Moving an approved ticket to Ready on main triggers verification. Do not merge, publish,
restart a service or deploy on the strength of a ticket alone.

## Before merging

Run `python3 scripts/verify.py --plan --base <base-commit>` and then the
same command without `--plan`. Use the common ancestor with main for
a branch. Include consumers of changed contracts even when editing just
one file. Choose `all` when in doubt. Keep the fail-before, pass-after
test for each reproducible bug. If an input cannot be automated, record
the missing device check and a reproducible procedure in the ledger.

| Scope | Required evidence |
| --- | --- |
| policy | Ticket state, whitespace, leak scan including new files, shell syntax |
| core | Python tests including real PTYs, cancellation, tool validation, durable sessions and isolated Signal delivery |
| terminal | Core and built Terminal over HTTPS with real tmux, Chromium and WebKit |
| household | Disposable members and databases, authorization and retry tests, household build and browser fixture |
| pwa | Private build and Playwright on desktop and both phone engines |
| all | All of the above, including shared browser tests and both heat maps |

For phone UI exercise the default interaction, adjacent controls, smallest
width, rotation and keyboard transitions. Check the rendered result.
For Terminal preserve ordinary typing, Draft, repeated speech corrections,
Shift+Left, attachments, pane switching, reconnect without replay, lock
and session restoration. Assert what reaches the PTY. A synthetic InputEvent
does not establish iPhone microphone behavior. For weekly reviews check
cross-device aggregation, date boundaries, reruns and the first real report.

For model changes use [the evaluation procedure](../docs/research/file-cli-evaluation.md).
Keep live model runs separate from deterministic CI. Never use installed
Signal injection, paid endpoints or real user writes as fixtures.

## Release and acceptance

Build a reviewed commit outside the shared checkout, test the built output,
and identify the installed revision and rollback target for each affected
service separately. Follow [release instructions](../docs/development.md#private-terminal-releases).
A failure, skipped required check, or unknown release identity stays visible.
Never count a deploy as owner acceptance. Preserve co-driving checkpoints.
