# 022 — Keep private assets and secrets out of public Git history

Status: Verified
Deployment: Deployed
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

2026-12-28 · Phase 1 · builder: subagent (1 agent). A staged secret
originally escaped the hook after the working copy was edited. The exact
index now blocks that case, missing working files and moved assets.
The approved inventory also includes the CLI SVG containing the same
JPEG as the public character. The 41 exact path and digest pairs cover
the public images and browser baselines. Git LFS pointers and private
document types are refused even when an approval entry is present.

2026-12-28 · Phase 2 · builder: subagent (1 agent). The baseline allowed
a private intermediate commit. Eight tests now exercise checks with real
Git objects and an isolated bare remote, including multiple refs, old
and new branches, force updates, tags and deletion. The working-copy
scan still uses the temporary index. There were no external pushes.

The isolated full gate passed 409 core tests with the optional live
completion trial skipped, 11 JS tests, 118 household tests, both
household browser engines, 54 PWA tests and the Terminal fixture.
The outgoing range against the tracked remote branch passed inspection.

d32cdfb activated both executable hooks on local main. With a temporary
index and object store the installed hook rejected an unapproved test
image. Repository rules still have no required pull request reviews.
Checking a commit or branch locally does not publish it.

2026-12-29 · The follow-up audit reproduced missed password assignments,
credential-bearing URLs and session exports. Added explicit checks and a
checksum-pinned Gitleaks installer. Feed Gitleaks the same text, names
and messages as the existing checks. Keep provider diagnostics suppressed
and fail when the scanner is unavailable. Preserve only the exact legacy
fixture strings in their owning test files.

The focused suite passed 11 tests and 29 subtests. It exercised a
credential deleted in a later commit against an isolated remote, a missing
scanner, a failing scanner, uncommitted replacement text and redaction.
The hooks also rejected synthetic findings near the end of a large
staged file. Run `python3 scripts/install-gitleaks.py` before testing a
fresh checkout. The setup was exercised locally on Linux x64. Hosted
workflow configuration was inspected locally.
