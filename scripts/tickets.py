#!/usr/bin/env python3
"""Check ticket metadata without guessing status from prose or moving files."""
import argparse
from pathlib import Path
import re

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
    if approved and approved not in ready:
        raise ValueError("Expected the ID of an approved Ready ticket")
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ready", help="Require an explicitly approved ticket ID")
    args = parser.parse_args()
    try:
        print(check(ROOT, args.ready), "ticket records checked")
    except ValueError as exc:
        parser.error(str(exc))
