import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "glablite.py"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


class Glablite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve() / "glablite.test"
        self.out.mkdir(mode=0o700)
        head = self.out / "head"
        head.mkdir()
        git(head, "init", "-q", "-b", "main")
        git(head, "config", "user.email", "t@example.org")
        git(head, "config", "user.name", "test")
        for value in ("base", "head"):
            (head / "source").write_text(value + "\n")
            git(head, "add", ".")
            git(head, "commit", "-qm", value)
        self.pwned = Path(tmp.name) / "pwned"
        # Config an MR cannot set but an attacker would want honoured: a pager and a diff driver.
        git(head, "config", "core.pager", f"touch {self.pwned}")
        git(head, "config", "diff.evil.command", f"touch {self.pwned}")
        (head / ".gitattributes").write_text("source diff=evil\n")
        self.session = {"url": "https://gitlab.com/g/p/-/merge_requests/1", "project": "g/p", "iid": 1,
                        "dry": True, "threshold": 7, "forceFull": False, "repoRoot": tmp.name,
                        "rest": "p", "me": "me", "head": git(head, "rev-parse", "HEAD"),
                        "base": git(head, "rev-parse", "HEAD^"), "marker": None}
        (self.out / "session.json").write_text(json.dumps(self.session))
        (self.out / "anchors.tsv").write_text("source:1\thead\n")
        (self.out / "notes.json").write_text("[]")

    def call(self, *args, directory=None):
        return subprocess.run([sys.executable, SCRIPT, str(directory or self.out), *args],
                              capture_output=True, text=True,
                              env={**os.environ, "PAGER": f"touch {self.pwned}", "GIT_PAGER": ""})

    def test_diff_ignores_pager_and_diff_drivers(self):
        run = self.call("diff")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("+head", run.stdout)
        self.assertFalse(self.pwned.exists())

    def test_writes_are_refused_in_a_dry_run(self):
        for verb in (["post-note", "--file", "source", "--line", "1", "--body", "x"],
                     ["reply-resolve", "--discussion", "abcdef12", "--body", "x"],
                     ["cache-check", "--coverage", "native"], ["cache-record"]):
            run = self.call(*verb)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("dry run", run.stderr)

    def test_refuses_arguments_that_leave_the_review(self):
        for verb in (["diff", "../../etc/passwd"], ["diff", "--output=/tmp/x"], ["show", "HEAD^"],
                     ["show", "0000000"], ["sweep", "--within", "../..", "x"], ["ticket", "$(id)"]):
            run = self.call(*verb)
            self.assertNotEqual(run.returncode, 0, verb)
        self.assertFalse(self.pwned.exists())

    def test_sweep_finds_literal_text_in_other_repos_only(self):
        root = Path(self.session["repoRoot"])
        for repo in ("p", "other"):
            (root / repo).mkdir()
            (root / repo / "a.ts").write_text("const STAFF_ROLES = [1]\n")
        run = self.call("sweep", "STAFF_ROLES = [")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("other/a.ts", run.stdout)
        self.assertNotIn("p/a.ts", run.stdout.replace("other/a.ts", ""))
        run = self.call("sweep", "--within", str(root / "other" / "a.ts"), "STAFF_ROLES")
        self.assertIn("STAFF_ROLES", run.stdout)
        self.assertIn("OUT/head", self.call("sweep", "--within", "p", "x").stderr)

    def test_post_note_needs_a_real_anchor(self):
        self.session["dry"] = False
        (self.out / "session.json").write_text(json.dumps(self.session))
        run = self.call("post-note", "--file", "source", "--line", "2", "--body", "x")
        self.assertIn("anchor", run.stderr)

    def test_only_a_prepared_private_directory_is_accepted(self):
        self.assertNotEqual(self.call("log", directory=self.out / "head").returncode, 0)
        self.assertNotEqual(self.call("log", directory=f"{self.out}/../glablite.test").returncode, 0)
        self.out.chmod(0o755)
        self.assertNotEqual(self.call("log").returncode, 0)
        self.out.chmod(0o700)
        self.assertEqual(self.call("log").returncode, 0)


if __name__ == "__main__":
    unittest.main()
