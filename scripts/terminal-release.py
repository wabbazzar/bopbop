#!/usr/bin/env python3
"""Build an exact local commit, verify it, and switch the private Terminal atomically."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
BASE = HOME / ".local/share/bop-terminal"
RELEASES = BASE / "releases"
CURRENT = BASE / "current"
PREVIOUS = BASE / "previous"
PYTHON = BASE / "venv/bin/python"
UNIT = "bop-terminal.service"
DROP = HOME / ".config/systemd/user" / (UNIT + ".d") / "90-release.conf"
OVERRIDE = """[Service]
WorkingDirectory=%h/.local/share/bop-terminal/current/server/terminal
Environment=TERM_REGISTRY=%h/.local/share/bop-terminal/current/bin/agent-sessions
"""
ASSETS = {"/inside": "ui/index.html", "/app.js": "build/main.js",
          "/app.css": "build/main.css", "/pdf.min.mjs": "build/pdf.min.mjs",
          "/pdf.worker.min.mjs": "build/pdf.worker.min.mjs"}


def run(*args, cwd=ROOT, **kw):
    return subprocess.run(args, cwd=cwd, check=True, **kw)


def destination(sha):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Supply a full local commit SHA")
    return RELEASES / sha


def digest(root):
    hashes = {}
    for name in ("server/terminal", "server/household", "src/lib", "static", "bin"):
        for path in (root / name).rglob("*"):
            if {"node_modules", "__pycache__"}.intersection(path.relative_to(root).parts):
                continue
            if path.is_symlink():
                raise ValueError(f"Unexpected symlink {path}")
            if path.is_file():
                hashes[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def verify(root):
    if root != destination(root.name) or root.is_symlink():
        raise ValueError("Invalid release directory")
    manifest = json.loads((root / "release.json").read_text())
    if manifest != {"commit": root.name, "files": digest(root)}:
        raise ValueError("Release contents changed")
    runtime(root)


def runtime(root):
    run(root / ".venv/bin/python", "-B", "-c", """
import prompt_toolkit, sys
if 'prompt_toolkit==' + prompt_toolkit.__version__ not in open('bin/requirements.txt').read().splitlines():
    sys.exit('CLI renderer version mismatch')
""", cwd=root)
    run(PYTHON, "-B", "-c", """
import sys, importlib.metadata as m
if sys.version_info < (3,14): sys.exit('Terminal requires Python 3.14+')
for line in open('requirements.txt'):
    package, version = line.strip().split('==')
    if m.version(package) != version: sys.exit('Terminal dependency mismatch: ' + package)
""", cwd=root / "server/terminal")


def prepare(sha):
    target = destination(sha)
    if target.exists():
        verify(target)
        return
    if run("git", "cat-file", "-t", sha, stdout=subprocess.PIPE).stdout.strip() != b"commit":
        raise ValueError("Release needs a commit object")
    with tempfile.TemporaryDirectory(dir=RELEASES) as directory:
        stage = Path(directory)
        with tempfile.TemporaryFile() as archive:
            run("git", "archive", sha, stdout=archive)
            archive.seek(0)
            run("tar", "-xf", "-", cwd=stage, stdin=archive)
        terminal = stage / "server/terminal"
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("TERM_", "BOPBOP_", "TEST_SHOTS", "HOUSEHOLD", "PYTHONPATH"))}
        for folder in (stage, terminal):
            run("npm", "ci", "--prefer-offline", "--no-audit", "--no-fund", cwd=folder, env=env)
        run("uv", "venv", "--relocatable", ".venv", cwd=stage, env=env)
        run("uv", "pip", "install", "--python", ".venv/bin/python", "-r", "bin/requirements.txt",
            cwd=stage, env=env)
        runtime(stage)
        run("npm", "run", "check", cwd=stage, env=env)
        run("npm", "test", cwd=stage, env=env)
        run("npm", "run", "build", cwd=terminal, env=env)
        files = digest(stage)
        run(PYTHON, "-B", "fixture.py", cwd=terminal, env=env)
        if files != digest(stage):
            raise ValueError("Fixture changed release files")
        (stage / "release.json").write_text(json.dumps({"commit": sha, "files": files}, sort_keys=True))
        stage.rename(target)
    verify(target)


def system(*args):
    return run("systemctl", "--user", *args, stdout=subprocess.PIPE, text=True).stdout.strip()


def probe(root):
    pid = int(system("show", UNIT, "-p", "MainPID", "--value"))
    folder = root / "server/terminal"
    if pid <= 0 or Path(f"/proc/{pid}/cwd").resolve() != folder:
        raise RuntimeError("Terminal process is running from another directory")
    site = (HOME / ".config/bop-terminal/site").read_text().splitlines()
    origin = next(shlex.split(s.split("=", 1)[1])[0] for s in site if s.startswith("TERM_ORIGIN="))
    if not origin.startswith("https://"):
        raise ValueError("Expected private HTTPS origin")
    for route, name in ASSETS.items():
        url = origin.rstrip("/") + route
        with urllib.request.urlopen(url, timeout=6) as response:
            if response.geturl() != url or response.status != 200 or response.read() != (folder / name).read_bytes():
                raise RuntimeError("Served build differs at " + route)


def point(link, root):
    if root is None:
        link.unlink(missing_ok=True)
        return
    swap = link.with_suffix(".next")
    swap.unlink(missing_ok=True)
    swap.symlink_to(root)
    swap.replace(link)


def restart(root):
    system("daemon-reload")
    system("restart", UNIT)
    for attempt in range(10):
        time.sleep(1)
        try:
            if root:
                probe(root)
            else:
                system("is-active", UNIT)
            return
        except (OSError, RuntimeError, subprocess.CalledProcessError):
            if attempt == 9:
                raise


def activate(root, fallback=None):
    verify(root)
    old = CURRENT.resolve(strict=True) if CURRENT.is_symlink() else None
    if fallback:
        if old or fallback == root:
            raise ValueError("Fallback is for first installation only")
        verify(fallback)
    if old:
        verify(old)
    if DROP.exists() and DROP.read_text() != OVERRIDE:
        raise ValueError("Existing systemd override has different contents")
    if DROP.exists() != bool(old) or (CURRENT.exists() and not old):
        raise ValueError("Inconsistent installation, check current and 90-release.conf")
    DROP.parent.mkdir(parents=True, exist_ok=True)
    try:
        point(CURRENT, root)
        if not old:
            with DROP.open("x") as handle:
                handle.write(OVERRIDE)
        restart(root)
        if old != root and (old or fallback):
            point(PREVIOUS, old or fallback)
    except BaseException:
        point(CURRENT, old)
        if not old:
            DROP.unlink(missing_ok=True)
        restart(old)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "activate", "rollback", "check"))
    parser.add_argument("sha", nargs="?")
    parser.add_argument("--fallback", help="Tested rollback commit for the first activation")
    args = parser.parse_args()
    if args.fallback and args.action != "activate":
        parser.error("--fallback requires activate")
    os.umask(0o077)
    RELEASES.mkdir(exist_ok=True, parents=True)
    with (BASE / "release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "check":
            root = CURRENT.resolve(strict=True)
            verify(root)
            if DROP.read_text() != OVERRIDE:
                sys.exit("Terminal unit override drift")
            probe(root)
            if args.sha and root != destination(args.sha):
                sys.exit("Running release differs from expected commit")
        elif args.action == "rollback":
            if args.sha:
                parser.error("rollback uses the previous verified release")
            root = PREVIOUS.resolve(strict=True)
            activate(root)
        else:
            if not args.sha:
                parser.error("Specify the full approved commit")
            root = destination(args.sha)
            if args.action == "prepare":
                prepare(args.sha)
            else:
                activate(root, destination(args.fallback) if args.fallback else None)
        print("Terminal", args.action, root.name, "OK")


if __name__ == "__main__":
    main()
