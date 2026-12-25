# Ticket workflow

Keep the original numbered records and their links. Use the next unused
three-digit ID across all folders. Tiny, reversible fixes can use a focused
commit and a regression test. Use a ticket for user-visible regressions,
changes across interfaces, persistent data or release work. Split major
changes into independently reversible phases of at most five points.

Use `NNN_type_short_name.md`. Start with this template.

```markdown
# NNN — Title

Status: Proposed
Deployment: Pending
Acceptance: Pending

## Outcome

Describe the failing interaction, expected outcome and boundaries.

## Verification

List the affected gates and the observable result of each. Include a
failure case, rollback and the device test where relevant.

## Ledger

Proposed. Record evidence, commits, skips and remaining checks here.
```

After owner approval add an `Approval: YYYY-MM-DD reference` line and set
Status to Ready. Only an approved work item may trigger a build. Continue
through In progress and Verified. Record Deployment as Deployed and
Acceptance as Accepted independently. Either can instead be Not required
when justified in the ledger. User test rides remain mandatory where
specified in the [original sequence](../README.md). Never infer them from CI.
Move to complete/ with Status Complete when both decisions are resolved.
Use freezer/ with Deferred or Retired for stopped work. Run
`python3 scripts/tickets.py` to validate the records.
