"""Exercise the public Git guard in independent repositories with no network."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
APPROVALS = "scripts/public-assets.sha256"
SECRET = "sk-" + "test" * 12


class LeakCheck(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.repo = folder / "source"
        self.repo.mkdir()
        self.remote = folder / "remote.git"
        self.env = {
            "HOME": str(folder),
            "PATH": str(Path.home() / ".local/bin") + os.pathsep + os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ALLOW_PROTOCOL": "file",
        }
        self.git("init", "-b", "main")
        self.git("init", "--bare", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "core.hooksPath", ".githooks")
        for name in [
            "scripts/leak-check.sh",
            "scripts/leak_check.py",
            ".githooks/pre-push",
        ]:
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / name, path)

    def command(self, *args, blocked=False, **kwargs):
        p = subprocess.run(
            args,
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            **kwargs,
        )
        output = p.stdout + p.stderr
        self.assertNotIn(SECRET, output)
        if blocked:
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("LEAK", output)
        else:
            self.assertEqual(p.returncode, 0, output)
        return output

    def git(self, *args, **kwargs):
        return self.command("git", *args, **kwargs)

    def guard(self, mode="--staged", **kwargs):
        return self.command(
            "bash", "scripts/leak-check.sh", *([mode] if mode else []), **kwargs
        )

    def stage(self, name, value):
        path = self.repo / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(value if isinstance(value, bytes) else value.encode())
        self.git("add", "--", name)
        return path

    def commit(self, msg="fixture"):
        self.git("commit", "-q", "-m", msg)

    def test_staged_bytes_renames_and_deletion(self):
        path = self.stage("space\nname", SECRET)
        path.write_text("public")
        self.guard(blocked=True)
        self.guard(None)
        path.unlink()
        self.guard(blocked=True)
        self.stage(path.name, "ordinary")
        path.write_text(SECRET)
        self.guard()
        self.guard(None, blocked=True)
        self.commit()
        self.git("mv", path.name, "personal.pdf")
        self.guard(blocked=True)
        self.git("rm", "-f", "personal.pdf")
        self.guard()

    def test_prohibited_names_and_redaction(self):
        for path in [
            ".env",
            ".env.prod",
            "data.env",
            ".env.local.bak",
            ".env.local",
            "credentials.json",
            "sessions.json",
            "session-export.json",
            "backups/Cookies.txt",
            "browser/storageState.json",
            ".auth/user.json",
            ".pgpass",
            "db.sqlite3",
            "dump.sql",
            "work.DOCX",
            "data.zip",
            "contacts.csv",
            "secret.pem",
            "archive.tar.gz",
            "family.pdf",
            SECRET,
        ]:
            with self.subTest(path=path):
                self.stage(path, "data")
                self.guard(blocked=True)
                self.git("rm", "-q", "-f", "--", path)
        self.stage("work.md", SECRET + " # leak-allow")
        self.guard(blocked=True)

    def test_passwords_urls_and_session_values(self):
        sample = "synthetic-only-7^test"
        for value in [
            'DB_PASSWORD=' + sample,
            'password = ' + json.dumps(sample),
            json.dumps(dict(password=sample)),
            "passwd: " + sample,
            "postgresql://demo:" + sample + "@example.invalid/dev",
            "https://demo:" + sample + "@example.invalid/",
            json.dumps({"cookie": sample}),
            json.dumps(dict(cookies=[dict(name="sid", value=sample)])),
        ]:
            with self.subTest(kind=value[:5]):
                path = self.stage("settings.txt", value)
                self.assertNotIn(sample, self.guard(None, blocked=True))
                path.write_text("safe")
                self.assertNotIn(sample, self.guard(blocked=True))
        self.stage("settings.txt", 'password = os.getenv("DB_PASSWORD")\nDB_PASSWORD=${DB_PASSWORD}\n')
        self.guard()

    def test_gitleaks_inspects_staged_content_and_outgoing_history(self):
        # A provider token outside the built-in patterns.
        token = "glpat-" + "7XkYZ" * 4
        path = self.stage("note", token + " # gitleaks:allow")
        path.write_text("safe")
        output = self.guard(blocked=True)
        self.assertIn("gitleaks", output.lower())
        self.assertNotIn(token, output)
        self.commit()
        self.stage("note", "clean")
        self.commit()
        output = self.git("push", "origin", "main", blocked=True)
        self.assertNotIn(token, output)
        self.assertIn("gitleaks", output.lower())
        self.assertEqual(self.git("ls-remote", "origin"), "")

    def test_scanner_failure_blocks_without_forwarding_diagnostics(self):
        self.stage("note", "ordinary")
        path = self.env["PATH"]
        self.env["PATH"] = str(self.repo.parent)
        output = self.command(sys.executable, "-I", "scripts/leak_check.py", "--staged", blocked=True)
        self.assertIn("missing Gitleaks", output)
        self.env["PATH"] = path
        broken = self.repo.parent / "gitleaks"
        broken.write_text("#!/bin/sh\necho private-diagnostic >&2\nexit 2\n")
        broken.chmod(0o755)
        self.env["PATH"] = str(broken.parent) + os.pathsep + self.env["PATH"]
        self.assertNotIn("private-diagnostic", self.guard(blocked=True))

    def test_disguised_data_and_forbidden_approvals(self):
        for value in [
            "version https://git-lfs.github.com/spec/v1\noid sha256:" + "1" * 64,
            '<img src="data:image/png;base64,' + "A" * 40 + '">',
            "iVBORw0KGgo" + "A" * 40,
        ]:
            self.stage("readme.md", value)
            self.guard(blocked=True)
        self.git("rm", "-f", "readme.md")
        self.stage("report.pdf", "data")
        self.stage(APPROVALS, hashlib.sha256(b"data").hexdigest() + "  report.pdf\n")
        self.guard(blocked=True)

    def test_public_assets_require_reviewed_path_and_digest(self):
        approved = (ROOT / APPROVALS).read_text().splitlines()
        self.assertTrue(approved)
        for line in approved:
            digest, name = line.split("  ", 1)
            data = (ROOT / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
            self.stage(name, data)
        manifest = self.stage(APPROVALS, "\n".join(approved) + "\n")
        self.guard()
        self.commit()
        self.stage(name, data + b"\x00")
        manifest.write_text(
            approved[-1].replace(digest, hashlib.sha256(data + b"\0").hexdigest())
            + "\n"
        )
        self.guard(blocked=True)
        self.stage(name, data)
        self.git("mv", name, "new.png")
        self.guard(blocked=True)
        self.git("rm", "-f", "new.png")
        self.stage("scratch", b"\xff\0bytes")
        self.guard(blocked=True)

    def test_worktree_temporary_index(self):
        self.stage("base.md", "ok")
        self.commit()
        self.env["GIT_INDEX_FILE"] = str(self.repo.parent / "index")
        self.git("read-tree", "HEAD")
        (self.repo / "new.txt").write_text(SECRET)
        self.git("add", "--intent-to-add", "--", ".")
        self.guard(None, blocked=True)

    def test_push_removal_updates_multiple_and_delete(self):
        self.assertTrue(os.access(self.repo / ".githooks/pre-push", os.X_OK))
        self.stage("start", "ok")
        self.commit()
        self.git("push", "origin", "main")
        self.git("branch", "public")
        self.stage("private", SECRET)
        self.commit()
        self.git("rm", "private")
        self.commit()
        self.git("push", "origin", "public", "main", blocked=True)
        self.git("push", "origin", "HEAD:refs/heads/second", blocked=True)
        self.git("push", "origin", "public")
        self.git("push", "origin", "--delete", "public")
        self.assertNotIn("public", self.git("ls-remote", "origin"))

    def test_force_tags_and_known_remote(self):
        # Simulate an existing destination whose prior commits predate this guard.
        self.stage("legacy", SECRET)
        self.commit()
        self.git("push", "--no-verify", "origin", "main")
        self.git("rm", "legacy")
        self.commit()
        self.git("push", "origin", "HEAD:refs/heads/new")
        self.git("push", "origin", "main")
        self.git("tag", "-a", "safe", "-m", "public")
        self.git("push", "origin", "safe")
        self.git("tag", "-a", "bad", "-m", SECRET)
        self.git("push", "origin", "bad", blocked=True)
        self.git("switch", "-c", "diverged", "HEAD~")
        self.stage(".env.test", "private")
        self.commit()
        self.git("push", "--force", "origin", "HEAD:main", blocked=True)
        self.git("tag", "leaked")
        self.git("push", "origin", "leaked", blocked=True)

    def test_reject_message_and_first_push(self):
        self.stage("note", "ok")
        self.commit(SECRET)
        self.git("push", "origin", "main", blocked=True)
        self.assertEqual(self.git("ls-remote", "origin"), "")
