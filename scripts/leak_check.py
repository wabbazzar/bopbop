"""Check public Git content without printing matching values or Git diagnostics."""

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

APPROVALS = b"scripts/public-assets.sha256"
PATTERNS = {
    "real-phone-number": rb"\+1(?!555)[0-9]{9}",
    "home-path": rb"/home/(?!user\b|\.local)[a-z][a-z0-9_-]+",
    "private-email": rb"(?<![a-z0-9._%+-])[a-z0-9._%+-]+@(gmail|yahoo|outlook|icloud|proton|hotmail)\.[a-z]+",
    "tailnet-host": rb"(?<![a-z0-9-])[a-z0-9-]+\.ts\.net",
    "anthropic-key": rb"sk-ant-[a-z0-9_-]{8,}",
    "openai-key": rb"sk-[a-z0-9_-]{32,}",
    "github-token": rb"(?:gh[pousr]_|github_pat_)[a-z0-9_]{20,}",
    "aws-key": rb"(?:AKIA|ASIA)[0-9A-Z]{16}",
    "slack-token": rb"xox[baprs]-[a-z0-9-]{10,}",
    "private-key": rb"-----BEGIN[ A-Z]*PRIVATE KEY-----",
    "signal-uuid-pair": rb"sourceUuid.{0,40}[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",
}
CHECKS = [
    (name, re.compile(pattern, re.IGNORECASE)) for name, pattern in PATTERNS.items()
]
PRIVATE = re.compile(
    rb"\.env(?:[./_-]|$)"
    rb"|(?:^|/)(?:credentials|secrets|tokens?|client_secret[^/]*|service[-_]account)\.(?:json|ya?ml|toml|ini)$"
    rb"|(?:^|/)(?:id_(?:rsa|ed25519|ecdsa)|\.netrc|\.npmrc)$"
    rb"|\.(?:db|db3|sqlite[0-9]*|sql|dump|bak|backup|pem|p12|pfx|key|kdbx"
    rb"|zip|7z|tar|tgz|gz|bz2|xz|rar|zst|jar|war|cab|iso"
    rb"|pdf|docx?|docm|xlsx?|xlsm|pptx?|od[stp]|rtf|pages|numbers|csv|tsv|eml|mbox)"
    rb"(?:$|[.-])",
    re.IGNORECASE,
)
BINARY_NAME = re.compile(
    rb"\.(?:png|jpe?g|gif|webp|heic|mp[34]|mov|wav|webm|ico|woff2?)$", re.IGNORECASE
)
EMBEDDED = re.compile(
    rb";base64,\s*[a-z0-9+/]{8,}|(?:iVBORw0KGgo|/9j/|R0lGOD|UklGR|JVBERi0|UEsDB)[a-z0-9+/]{12,}",
    re.IGNORECASE,
)
OID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def reject(reason, path=b"", number=None):
    # Never quote suspect paths or raw subprocess output. Ordinary paths are
    # escaped so filenames cannot inject extra output or terminal controls.
    label = ascii(os.fsdecode(path)) if path else ""
    line = f":{number}" if number else ""
    raise SystemExit(f"LEAK [{reason}] {label}{line}")


def check_text(data, path=b""):
    if path == b"bin/agent_sessions.py":
        # Public package-manager location, the sole historical leak-allow.
        package = b"linuxbrew/.linuxbrew/bin/tmux"
        data = data.replace(b"/home/" + package, b"")
    for reason, pattern in CHECKS:
        hit = pattern.search(data)
        if hit:
            reject(reason, path, data.count(b"\n", 0, hit.start()) + 1)


def approvals(data):
    result = {}
    for line in data.splitlines():
        digest, path = line.split(b"  ", 1)
        if not re.fullmatch(b"[0-9a-f]{64}", digest) or not path or path in result:
            reject("invalid public asset approval")
        result[path] = digest
    return result


def inspect(path, data, approved):
    check_text(path)
    if PRIVATE.search(path):
        reject("private file type", path)
    if re.search(rb"(?m)^version https://git-lfs\.github\.com/spec/", data):
        reject("Git LFS pointer", path)
    binary = BINARY_NAME.search(path) or re.search(
        rb"[\x00-\x08\x0b\x0e-\x1a\x1c-\x1f\x7f]", data
    )
    if not binary:
        try:
            data.decode()
        except UnicodeDecodeError:
            binary = True
    if not binary:
        check_text(data, path)
    if (binary or EMBEDDED.search(data)) and hashlib.sha256(
        data
    ).hexdigest().encode() != approved.get(path):
        reject("unapproved binary or embedded asset", path)


def git(*args):
    return subprocess.check_output(
        ["git", *args], stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL
    )


def working_file(name):
    path = Path(os.fsdecode(name))
    if path.is_symlink():
        return os.fsencode(os.readlink(path))
    if not path.is_file():
        raise ValueError
    return path.read_bytes()


def workspace():
    # verify.py uses an alternate intent-to-add index. Its new entries have
    # empty blob IDs, so read tracked working files, including unstaged edits.
    approved = approvals(working_file(APPROVALS)) if os.path.isfile(APPROVALS) else {}
    for path in git("ls-files", "-z").split(b"\0"):
        if path and os.path.lexists(path):
            inspect(path, working_file(path), approved)


def read_object(proc, oid, kind=b"blob"):
    if not OID.fullmatch(oid):
        raise ValueError
    proc.stdin.write(oid + b"\n")
    proc.stdin.flush()
    found, actual, size = proc.stdout.readline().split()
    if found != oid or (kind and actual != kind):
        raise ValueError
    data = proc.stdout.read(int(size))
    if len(data) != int(size) or proc.stdout.read(1) != b"\n":
        raise ValueError
    return actual, data


def snapshot(commit=None):
    rows = git("ls-tree", "-rz", commit) if commit else git("ls-files", "--stage", "-z")
    entries = {}
    for item in rows.split(b"\0")[:-1]:
        meta, path = item.split(b"\t", 1)
        _mode, middle, end = meta.split()
        if not commit and end != b"0":
            raise ValueError
        entries[path] = end if commit else middle
    return entries


def changes(commit=None):
    args = (
        ("diff-tree", "-r", "-m", "--root", "--no-commit-id")
        if commit
        else ("diff", "--cached")
    )
    raw = git(
        *args,
        "--raw",
        "--no-renames",
        "--no-abbrev",
        "-z",
        *([commit] if commit else []),
    )
    parts = iter(raw.split(b"\0")[:-1])
    changed = {}
    for meta in parts:
        _, _, _, oid, status = meta.split()
        path = next(parts)
        if path == APPROVALS:
            # Review the entire inventory when approval authority changes.
            entries = snapshot(commit)
            return entries, entries.get(APPROVALS)
        if status != b"D":
            changed[path] = oid
    if not changed:
        return {}, None
    row = (
        git("ls-tree", commit, "--", APPROVALS)
        if commit
        else git("ls-files", "--stage", "--", APPROVALS)
    )
    manifest = row.split()[2 if commit else 1] if row else None
    return changed, manifest


def check_revision(proc, seen, commit=None):
    paths, manifest = changes(commit)
    approved = approvals(read_object(proc, manifest)[1]) if manifest else {}
    for path, oid in paths.items():
        key = (path, oid, approved.get(path))
        if key not in seen:
            inspect(path, read_object(proc, oid)[1], approved)
            seen.add(key)


def pushed_tip(proc, oid):
    # Inspect annotated tags including nested tags. A direct blob/tree target
    # has no trustworthy path against which to check asset approval.
    while True:
        kind, data = read_object(proc, oid, None)
        if kind == b"commit":
            return oid
        if kind != b"tag":
            reject("unsupported push target")
        check_text(data.partition(b"\n\n")[2])
        oid = data.split(b"\n", 1)[0].removeprefix(b"object ")


def outgoing(proc, remote):
    commits = set()
    for line in sys.stdin.buffer:
        _, tip, destination, old = line.split()
        if not OID.fullmatch(tip) or not OID.fullmatch(old):
            raise ValueError
        if not tip.strip(b"0"):
            continue
        check_text(destination)
        revs = [pushed_tip(proc, tip)]
        if old.strip(b"0"):
            try:
                baseline = git("rev-parse", "--verify", old + b"^{commit}").strip()
            except subprocess.CalledProcessError:
                # Unknown remote commit, e.g. force push without fetching.
                # Walk all locally available ancestry instead of guessing.
                pass
            else:
                revs.append(b"^" + baseline)
        elif re.fullmatch(r"[\w.-]+", remote):
            # For a new branch/tag, exclude ancestry known at this remote only.
            revs.extend(["--not", "--remotes=" + remote])
        commits.update(git("rev-list", *revs).splitlines())
    return commits


def main(args):
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    if not args:
        workspace()
    else:
        with subprocess.Popen(
            ["git", "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            seen = set()
            if args == ["--staged"]:
                check_revision(proc, seen)
            elif len(args) == 3 and args[0] == "--pre-push":
                for commit in outgoing(proc, args[1]):
                    message = read_object(proc, commit, b"commit")[1].partition(
                        b"\n\n"
                    )[2]
                    check_text(message)
                    check_revision(proc, seen, commit)
            else:
                raise ValueError
            proc.stdin.close()
            if proc.wait():
                raise ValueError
    print("leak-check: clean")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, IndexError, StopIteration, subprocess.SubprocessError):
        reject("could not inspect the complete Git snapshot")
