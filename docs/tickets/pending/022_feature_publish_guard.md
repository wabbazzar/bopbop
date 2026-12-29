# 022 — Keep private assets and secrets out of public Git history

Status: In progress
Deployment: Pending
Acceptance: Pending
Approval: 2026-12-28 owner approved the publishing safeguards without mandatory PR review

## Outcome

At 4ff8554 staged checks read the working copy and ignore binaries.
The active hook directory contains only pre-commit. Preserve ordinary
text work, allow existing artwork by exact path and SHA-256 and require
explicit approval for each new binary. Inspect each outgoing commit,
including deleted intermediate files. Keep GitHub review settings unchanged.

## Verification

1. Exact staged checks and public artwork approvals (5 points).
   Delegation: subagent. Check mismatched working files, path changes,
   a missing staged file, unexpected documents and the complete inventory.
2. Local pre-push protection (5 points). Delegation: subagent. Use an
   isolated bare remote. Verify new and updated branches, multiple refs,
   deletions and a private file removed before the final commit. Verify
   ordinary worktree scans still cover unstaged and newly added inputs.

Run the full verification command against 4ff8554. Never publish the
fixtures, auto-approve new artwork or report matching secret values.
Rollback by reverting the hook and scanner together.

## Ledger

The original scanner skipped 40 public binary paths. The initial
inventory consists of 39 PNG files and one JPEG. No change to PR rules.
