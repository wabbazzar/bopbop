#!/usr/bin/env python3
"""Check ticket metadata without guessing status from prose or moving files."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1] / "docs/tickets"
FOLDERS = {"pending": {"Proposed", "Ready", "In progress", "Verified"},
           "complete": {"Complete"}, "freezer": {"Deferred", "Retired"}}
FIELDS = {"Deployment": {"Pending", "Deployed", "Not required"},
          "Acceptance": {"Pending", "Accepted", "Not required"}}


def check(root, approved=None):
    seen = set()
    ready = set()
    for folder in ("", *FOLDERS):
        for path in sorted((root / folder).glob("*.md")):
            if path.name == "README.md":
                continue
            match = re.fullmatch(r"(\d{3})[-_][a-z0-9_-]+\.md", path.name)
            if not match or match[1] in seen:
                raise ValueError(f"{path}: invalid or duplicate ticket ID")
            seen.add(match[1])
            if not folder:  # Historical records keep their original links and status.
                if int(match[1]) > 16:
                    raise ValueError(f"{path}: put new work in pending/")
                continue
            text = path.read_text()
            fields = {}
            for name, choices in {"Status": FOLDERS[folder], **FIELDS}.items():
                values = re.findall(rf"^{name}: (.+)$", text, re.M)
                if len(values) != 1 or values[0] not in choices:
                    raise ValueError(f"{path}: expected exactly one {name} from {sorted(choices)}")
                fields[name] = values[0]
            for heading in ("Outcome", "Verification", "Ledger"):
                section = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
                if not section or not section[1].strip():
                    raise ValueError(f"{path}: missing {heading}")
            if fields["Status"] == "Ready":
                if not re.search(r"^Approval: \d{4}-\d\d-\d\d .+", text, re.M):
                    raise ValueError(f"{path}: Ready needs an approval date and reference")
                ready.add(match[1])
            if folder == "complete" and "Pending" in fields.values():
                raise ValueError(f"{path}: unresolved deployment or acceptance")
    if approved is not None and approved not in ready:
        raise ValueError("Expected the ID of an approved Ready ticket")
    return len(seen)


def staged(repo):
    """Validate the index even when the worktree has additional edits."""
    names = subprocess.check_output(["git", "ls-files", "-z", "docs/tickets"], cwd=repo)
    with tempfile.TemporaryDirectory() as tmp:
        for name in names.decode().split("\0"):
            if name.endswith(".md"):
                target = Path(tmp) / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(subprocess.check_output(["git", "show", ":" + name], cwd=repo))
        return check(Path(tmp) / "docs/tickets")


def newly_ready(repo, base):
    """Only build on entry into Ready, never for a routine ledger edit."""
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("Expected a full previous commit")
    if base == "0" * 40:
        return []
    diff = subprocess.check_output(
        ["git", "diff", "--unified=0", "--no-renames", base, "HEAD", "--",
         "docs/tickets/pending/[0-9][0-9][0-9]*.md"], cwd=repo, text=True)
    return [line for line in diff.splitlines() if line == "+Status: Ready"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ready", help="Require an explicitly approved ticket ID")
    parser.add_argument("--approved-since", help="Print true on transition to Ready since this commit")
    parser.add_argument("--staged", action="store_true", help="Check the exact pre-commit snapshot")
    args = parser.parse_args()
    try:
        count = staged(ROOT.parents[1]) if args.staged else check(ROOT, args.ready)
        if args.approved_since:
            print("true" if newly_ready(ROOT.parents[1], args.approved_since) else "false")
        else:
            print(count, "ticket records checked")
    except ValueError as exc:
        parser.error(str(exc))
