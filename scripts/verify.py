#!/usr/bin/env python3
"""Select BopBop checks from a diff. Build browser bundles outside the checkout."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LANES = ("core", "pwa", "household", "terminal")


def lanes(paths):
    selected = set()
    for path in paths:
        if path.startswith(("docs/", ".agents/")) or path.endswith(".md"):
            continue
        if path.startswith(("server/household/usage", "server/household/artifacts",
                            "tests/household", "templates/household/terminal-")):
            selected.update(("household", "terminal"))
        elif path.startswith(("server/terminal/", "templates/household/bop-terminal")):
            selected.update(("core", "terminal"))
        elif path.startswith(("src/household/", "server/household/", "templates/household/")):
            selected.add("household")
        elif path.startswith(("tests/e2e/", "src/routes/", "src/service-worker", "playwright.")):
            selected.add("pwa")
        elif path.startswith(("server/tests/", "tests/fixtures/file-cli/", "scripts/evaluate-file-cli")):
            selected.add("core")
        elif path.startswith(("bin/", "packs/")):
            selected.update(("core", "terminal", "pwa"))
        else:
            # Shared browser code, public API, workflow, and unknown dependencies.
            selected.update(LANES)
    return selected


def git(*args):
    data = subprocess.check_output(["git", *args, "-z"], cwd=ROOT)
    return [os.fsdecode(x) for x in data.split(b"\0") if x]


def run(*cmd, cwd=ROOT, **env):
    print("+", *map(str, cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=cwd, env={**os.environ, **env})


def python(key, fallback):
    path = os.environ.get("BOPBOP_" + key + "_PYTHON")
    if path:
        return str(Path(path).absolute())
    return str(fallback) if fallback.is_file() else sys.executable


def browsers(stage, selected, core):
    for name in git("ls-files", "--cached", "--others", "--exclude-standard"):
        path = ROOT / name
        if path.is_symlink():
            raise ValueError(f"Refusing symlink in fixture sources: {name}")
        if path.is_file():
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, stage / name)
    install = ["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"]
    run(*install, cwd=stage)
    run("npm", "test", cwd=stage)
    if "household" in selected:
        home = python("HOUSEHOLD", ROOT / "server/household/.venv/bin/python")
        modules = sorted("server.household." + p.stem for p in (stage / "server/household").glob("test_*.py"))
        if not modules:
            raise RuntimeError("No household tests")
        run(home, "-m", "unittest", *modules, cwd=stage)
        for cmd in ("check", "build"):
            run("npm", "run", cmd, cwd=stage, HOUSEHOLD="1")
        if (stage / "build/index.html").exists():
            raise RuntimeError("Household build wrote private output")
        run(home, "server/household/browser_fixture.py", cwd=stage)
    if "pwa" in selected:
        for cmd in ("check", "build", "test:e2e"):
            run("npm", "run", cmd, cwd=stage, BOPBOP_TEST_PYTHON=core)
    if "terminal" in selected:
        folder = stage / "server/terminal"
        term = python("TERMINAL", ROOT / "server/terminal/.venv/bin/python")
        run(term, "-c", "import sys; sys.exit(0 if sys.version_info >= (3, 14) else 'Terminal needs Python 3.14+')")
        run(*install, cwd=folder)
        run("npm", "run", "build", cwd=folder)
        run(term, "-B", "fixture.py", cwd=folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", nargs="?", default="auto", choices=("auto", "all", "policy", *LANES))
    parser.add_argument("--base", default="HEAD", help="Compare tracked files to this commit")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    untracked = git("ls-files", "--others", "--exclude-standard")
    changed = git("diff", "--no-renames", "--name-only", args.base) + untracked
    selected = lanes(changed) if args.scope == "auto" else (
        set(LANES) if args.scope == "all" else {args.scope})
    if "terminal" in selected:
        selected.add("core")
    if args.scope == "auto" and not changed:
        selected = set(LANES)
    print("Checks:", "policy", *(s for s in LANES if s in selected), flush=True)
    if args.plan:
        return
    os.environ.pop("HOUSEHOLD", None)
    run("git", "diff", "--check", args.base)
    run("git", "diff", "--cached", "--check")
    run(sys.executable, "scripts/tickets.py")
    with tempfile.TemporaryDirectory() as temp:
        # Include new files in the public-data scan without touching the real index.
        index = dict(GIT_INDEX_FILE=str(Path(temp) / "index"))
        run("git", "read-tree", "HEAD", **index)
        run("git", "add", "--intent-to-add", "--", ".", **index)
        run("bash", "scripts/leak-check.sh", **index)
    for name in ("install.sh", "bin/bopbop", "bin/claude-note.sh", "bin/claude-sessions.sh",
                 "scripts/leak-check.sh", ".githooks/pre-commit", ".githooks/pre-push"):
        run("bash", "-n", name)
    core = python("TEST", ROOT / "server/.venv/bin/python")
    if "core" in selected:
        for tool in ("tmux", "vim"):
            if not shutil.which(tool):
                sys.exit(f"Missing {tool}, cannot verify the managed terminal")
        run(core, "-m", "pytest", "-q", "-rs", "server/tests",
            PATH=str(Path(core).parent) + os.pathsep + os.environ["PATH"])
    if selected.intersection(("pwa", "household", "terminal")):
        with tempfile.TemporaryDirectory(prefix="bopbop-check-") as temp:
            browsers(Path(temp), selected, core)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
