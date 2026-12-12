import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "mr-review.py"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


class MRReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, GIT_CONFIG_NOSYSTEM="1")
        env.start()
        self.addCleanup(env.stop)
        repo = self.root / "mirror"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.email", "t@example.org")
        git(repo, "config", "user.name", "test")
        git(repo, "remote", "add", "origin", str(repo))
        for value in ("base", "head"):
            (repo / "source").write_text(value + "\n")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", value)
        head = git(repo, "rev-parse", "HEAD")
        base = git(repo, "rev-parse", "HEAD^")
        git(repo, "update-ref", "refs/merge-requests/1/head", head)
        git(repo, "branch", "target", base)
        (repo / "source").write_text("private work")
        self.repo = repo
        self.mr = dict(iid=1, web_url="https://gitlab.com/group/p/-/merge_requests/1",
                       sha=head, target_branch="target", state="opened",
                       diff_refs=dict(head_sha=head, base_sha=base))
        self.config = dict(path="fast", threshold=7, coverage=["fast"], depth="normal",
                           inputs="none", reviewer="test")
        self.result = dict(status="complete", completed=["fast"], findings=0)
        self.out = self.root / "review"
        self.prepare()

    def save(self, name, data):
        (self.out / name).write_text(json.dumps(data))

    def prepare(self):
        self.out.mkdir()
        self.save("mr.json", self.mr)
        self.save("notes.json", [])
        self.call("prepare", self.repo)

    def call(self, operation, *args, error=False, project="group/p"):
        run = subprocess.run(
            [sys.executable, SCRIPT, operation, self.out, project, "1", *args],
            capture_output=True, text=True,
        )
        if error:
            self.assertNotEqual(run.returncode, 0)
        else:
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)

    def check(self, *args):
        self.save("config.json", self.config)
        return self.call("check", *args)["hit"]

    def record(self):
        self.save("result.json", self.result)
        return self.call("record")["stored"]

    def test_isolated_checkout_and_single_claim(self):
        first = self.out
        self.out = self.root / "parallel"
        self.prepare()
        self.call("claim")
        self.call("claim", error=True)
        self.out = first
        self.call("claim")
        self.assertEqual((self.repo / "source").read_text(), "private work")
        self.assertEqual((first / "anchors.tsv").read_text(), "source:1\thead\n")
        self.assertIn("+head", (first / "diff.patch").read_text())

    def test_wrong_project_or_changed_head_base_or_artifacts(self):
        self.call("claim", project="group/other", error=True)
        for key in ("sha", "base", "anchors", "checkout", "target"):
            with self.subTest(key=key):
                self.out = self.root / key
                self.prepare()
                if key == "sha":
                    self.save("mr.json", {**self.mr, "sha": "0"*40})
                elif key == "base":
                    self.save("mr.json", {**self.mr, "diff_refs": {**self.mr["diff_refs"], "base_sha": "1"*40}})
                elif key == "anchors":
                    (self.out / "anchors.tsv").write_text("")
                elif key == "checkout":
                    (self.out / "head/source").write_text("wrong")
                else:
                    git(self.repo, "branch", "-f", "target", "HEAD")
                self.call("claim", error=True)

    def test_both_paths_and_changed_inputs(self):
        for path in ("fast", "lensed"):
            self.config["path"] = path
            self.config["coverage"] = self.result["completed"] = [path]
            self.assertFalse(self.check())
            self.assertTrue(self.record())
            self.assertTrue(self.check())
            for key, value in dict(threshold=8, depth="max", coverage=["other"], inputs="updated").items():
                old = self.config[key]
                self.config[key] = value
                self.assertFalse(self.check())
                self.config[key] = old
                self.assertFalse(self.check())
                self.assertTrue(self.record())
                self.assertTrue(self.check())
        self.save("notes.json", [{"notes": [{"body": "question"}]}])
        self.assertFalse(self.check())

    def test_reuse_across_runs_and_invalidation_by_project_head_and_base(self):
        self.assertFalse(self.check())
        self.assertTrue(self.record())
        self.out = self.root / "next"
        self.prepare()
        self.assertTrue(self.check())
        self.mr["web_url"] = "https://gitlab.com/group/q/-/merge_requests/1"
        self.save("mr.json", self.mr)
        self.call("claim", project="group/q", error=True)
        self.mr["web_url"] = "https://gitlab.com/group/p/-/merge_requests/1"
        base = self.mr["sha"]
        git(self.repo, "commit", "--allow-empty", "-qm", "identical tree")
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/merge-requests/1/head", head)
        self.mr["sha"] = self.mr["diff_refs"]["head_sha"] = head
        self.out = self.root / "new-head"
        self.prepare()
        self.assertFalse(self.check())
        self.assertTrue(self.record())
        git(self.repo, "branch", "-f", "target", base)
        self.mr["diff_refs"]["base_sha"] = base
        self.out = self.root / "new-base"
        self.prepare()
        self.assertFalse(self.check())

    def test_missing_shard_and_corrupt_entry(self):
        self.config.update(path="lensed", coverage=["security", "correctness/a", "correctness/b"])
        self.assertFalse(self.check())
        self.result["completed"] = ["security", "correctness/a"]
        self.assertFalse(self.record())
        self.assertFalse(self.check())
        self.result["completed"] = self.config["coverage"]
        self.assertTrue(self.record())
        self.assertTrue(self.check())
        entry, = (self.root / ".cache/llmfiles/mr-reviews").iterdir()
        entry.write_bytes(b"corrupt")
        self.assertFalse(self.check())
        self.assertTrue(self.record())
        self.save("notes.json", None)
        self.call("check", error=True)

    def test_bypass_and_incomplete_results(self):
        for changes in (dict(status="partial"), dict(status="failed"), dict(completed=[]), dict(findings=1)):
            self.assertFalse(self.check())
            self.assertTrue(self.record())
            self.assertFalse(self.check("--force-full"))
            old = self.result
            self.result = {**old, **changes}
            self.assertFalse(self.record())
            self.result = old
            self.assertFalse(self.check())
        self.assertTrue(self.record())
        self.assertFalse(self.check("--requested"))

    def test_remote_head_moves_after_metadata_refresh(self):
        self.assertFalse(self.check())
        self.assertTrue(self.record())
        git(self.repo, "update-ref", "refs/merge-requests/1/head", "HEAD^")
        self.call("check", error=True)
        self.call("claim", error=True)

    def test_changed_during_review(self):
        self.assertFalse(self.check())
        self.save("mr.json", {**self.mr, "description": "changed intent"})
        self.assertFalse(self.record())
