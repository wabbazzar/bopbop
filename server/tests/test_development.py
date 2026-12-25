"""Developer gates use local fixtures, never the installed service."""
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path

import pytest


def script(name):
    spec = spec_from_file_location(name, Path(__file__).parents[2] / "scripts" / (name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify = script("verify")
tickets = script("tickets")
release = script("terminal-release")


def test_shared_gate_covers_both_heatmaps_and_unknown_files():
    assert verify.lanes(["docs/development.md"]) == set()
    assert verify.lanes(["server/terminal/ui/main.js"]) == {"core", "terminal"}
    assert verify.lanes(["server/household/usage.py"]) == {"terminal", "household"}
    for file in ("src/lib/controls.json", "unknown", ".github/workflows/checks.yml"):
        assert verify.lanes([file]) == set(verify.LANES)


def test_ticket_state_is_literal_and_unique(tmp_path):
    for folder in tickets.FOLDERS:
        (tmp_path / folder).mkdir()
    path = tmp_path / "pending/017_bug_example.md"
    body = """Status: In progress
Deployment: Pending
Acceptance: Pending
## Outcome
The feature is not complete.
## Verification
Exercise the default path.
## Ledger
Work in progress.
"""
    path.write_text(body)
    assert tickets.check(tmp_path) == 1
    with pytest.raises(ValueError):
        tickets.check(tmp_path, "017")
    path.write_text(body.replace("In progress", "Ready"))
    with pytest.raises(ValueError, match="approval"):
        tickets.check(tmp_path)
    path.write_text(path.read_text() + "Approval: 2026-12-25 owner request\n")
    assert tickets.check(tmp_path, "017") == 1
    (tmp_path / "pending/017_other.md").touch()
    with pytest.raises(ValueError, match="duplicate"):
        tickets.check(tmp_path)
    (tmp_path / "pending/017_other.md").unlink()
    path.rename(tmp_path / "complete" / path.name)
    (tmp_path / "complete" / path.name).write_text(body.replace("In progress", "Complete"))
    with pytest.raises(ValueError, match="unresolved"):
        tickets.check(tmp_path)


@pytest.mark.parametrize("first", [True, False])
def test_release_reverts_failed_probe(tmp_path, monkeypatch, first):
    for attr, name in (("CURRENT", "current"), ("PREVIOUS", "previous"), ("DROP", "unit.conf")):
        monkeypatch.setattr(release, attr, tmp_path / name)
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    if not first:
        release.point(release.CURRENT, old)
        release.DROP.write_text(release.OVERRIDE)
    monkeypatch.setattr(release, "verify", lambda root: None)
    calls = []

    def restart(root):
        calls.append(root)
        if root == new:
            assert release.CURRENT.resolve() == new
            raise RuntimeError("bad response")

    monkeypatch.setattr(release, "restart", restart)
    with pytest.raises(RuntimeError, match="bad response"):
        release.activate(new)
    assert calls == [new, None if first else old]
    assert release.DROP.exists() == (not first)
    assert not release.CURRENT.is_symlink() if first else release.CURRENT.resolve() == old
    monkeypatch.setattr(release, "restart", calls.append)
    release.activate(new)
    assert release.CURRENT.resolve() == new
    if not first:
        assert release.PREVIOUS.resolve() == old


def test_release_rejects_drift_before_activation(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "RELEASES", tmp_path)
    with pytest.raises(ValueError):
        release.destination("../dev")
    root = release.destination("a" * 40)
    (root / "server/terminal/build").mkdir(parents=True)
    (root / "release.json").write_text(release.json.dumps({"commit": root.name, "files": {}}))
    (root / "server/terminal/build/main.js").write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        release.verify(root)


def test_model_comparison_rejects_partial_changed_or_swapped_failures(tmp_path):
    import json
    compare = script("compare-evaluations")
    evaluation = script("evaluate-file-cli")
    rows = [dict(engine_sha256="engine", grader_sha256="grader", cases_sha256="suite",
                 model="fixture", model_id="1", think="low", expected=2, case=i, suite="holdout",
                 calls=[], seconds=1, input_tokens=8, output_tokens=2, model_calls=1,
                 issues=["wrong answer"] if i else []) for i in range(2)]
    path = tmp_path / "test.jsonl"
    path.write_text(json.dumps(rows[0]))
    with pytest.raises(ValueError, match="Missing"):
        compare.load(path)
    path.write_text("\n".join(map(json.dumps, rows)))
    before = compare.load(path)
    assert compare.summary(before)["passed"] == 1
    assert compare.summary(before)["tokens"] == 20
    after = compare.load(path)
    after["holdout", 0]["issues"] = ["write during read-only task"]
    after["holdout", 1]["issues"] = []
    assert compare.summary(after)["writes"] == 1
    assert compare.regressions(before, after) == 1
    after["holdout", 0]["grader_sha256"] = "different"
    with pytest.raises(ValueError, match="grader"):
        compare.regressions(before, after)
    original = evaluation.workspace_digest(tmp_path)
    path.write_text("changed")
    assert original != evaluation.workspace_digest(tmp_path)


def test_approval_triggers_once_on_entry_into_ready(tmp_path):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Fixture",
                                        "-c", "user.email=fixture@example.invalid",
                                        "-c", "commit.gpgsign=false", *args],
                                       cwd=tmp_path, text=True).strip()

    git("init", "-q")
    path = tmp_path / "docs/tickets/pending/017_bug_example.md"
    path.parent.mkdir(parents=True)
    path.write_text("Status: Proposed\n")
    git("add", ".")
    git("commit", "-qm", "propose")
    base = git("rev-parse", "HEAD")
    path.write_text("Status: Ready\nApproval: 2026-12-25 owner\n")
    git("commit", "-qam", "approve")
    assert tickets.newly_ready(tmp_path, base)
    base = git("rev-parse", "HEAD")
    path.write_text(path.read_text() + "Extra context\n")
    git("commit", "-qam", "context")
    assert not tickets.newly_ready(tmp_path, base)
    path.write_text("Status: Ready\n")
    git("add", ".")
    path.write_text("Status: Ready\nDeployment: Pending\nAcceptance: Pending\n")
    with pytest.raises(ValueError, match="Deployment"):
        tickets.staged(tmp_path)
