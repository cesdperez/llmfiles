import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "glablite.py"
FAKE_GLAB = """#!/bin/sh
if [ "$1" = api ]; then
  case "$2" in */discussions*) cat "$FAKE/discussions.json" ;; *) cat "$FAKE/mr.json" ;; esac
else
  echo "$@" >> "$FAKE/glab.log"
fi
"""


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def load_module():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("glablite", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def marker(sha):
    return f"<!-- glablitereview: sha={sha} threshold=7 -->"


class Glablite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "glablite.test"
        self.out.mkdir(mode=0o700)
        head = self.head = self.out / "head"
        head.mkdir()
        git(head, "init", "-q", "-b", "main")
        git(head, "config", "user.email", "t@example.org")
        git(head, "config", "user.name", "test")
        for value in ("base", "middle", "head"):
            (head / "source").write_text(value + "\n")
            git(head, "add", ".")
            git(head, "commit", "-qm", value)
        self.pwned = self.root / "pwned"
        # Drivers an MR can name in .gitattributes; the clone's own config would define them.
        git(head, "config", "diff.evil.command", f"touch {self.pwned}")
        git(head, "config", "diff.evil.textconv", f"touch {self.pwned}; cat")
        (head / ".gitattributes").write_text("source diff=evil\n")
        self.session = {"url": "https://gitlab.com/g/p/-/merge_requests/1", "project": "g/p", "iid": 1,
                        "dry": True, "threshold": 7, "forceFull": False, "repoRoot": str(self.root / "mirror"),
                        "rest": "p", "me": "me", "head": git(head, "rev-parse", "HEAD"),
                        "base": git(head, "rev-parse", "HEAD~2"), "marker": None}
        self.save_session()
        (self.out / "anchors.tsv").write_text("source:1\thead\n")
        (self.out / "notes.json").write_text("[]")
        self.fake = self.root / "fake"
        (self.fake / "bin").mkdir(parents=True)
        (self.fake / "bin/glab").write_text(FAKE_GLAB)
        (self.fake / "bin/glab").chmod(0o755)
        self.serve(self.session["head"], [])

    def save_session(self, **changes):
        self.session.update(changes)
        (self.out / "session.json").write_text(json.dumps(self.session))

    def serve(self, head, discussions):
        mr = {"iid": 1, "web_url": self.session["url"], "state": "opened", "sha": head}
        (self.fake / "mr.json").write_text(json.dumps(mr))
        (self.fake / "discussions.json").write_text(json.dumps(discussions))

    def posted(self):
        log = self.fake / "glab.log"
        return log.read_text() if log.exists() else ""

    def call(self, *args, directory=None):
        env = {**os.environ, "FAKE": str(self.fake), "PATH": f"{self.fake / 'bin'}:{os.environ['PATH']}"}
        return subprocess.run([sys.executable, SCRIPT, str(directory or self.out), *args],
                              capture_output=True, text=True, env=env)

    def refused(self, message, *args):
        run = self.call(*args)
        self.assertNotEqual(run.returncode, 0, args)
        self.assertIn(message, run.stderr, args)

    def own_thread(self, discussion_id="abcdef1234", line=1, resolved=False):
        note = {"author": {"username": "me"}, "body": "finding\n\n" + marker(self.session["head"]),
                "position": {"new_path": "source", "new_line": line}, "resolved": resolved,
                "created_at": "2026-01-01T00:00:00Z"}
        return {"id": discussion_id, "notes": [note]}

    def test_prepare_skips_a_project_the_work_config_excludes(self):
        config = self.root / "work.json"
        config.write_text(json.dumps({"gitlab_group": "g", "repo_root": str(self.root / "mirror"),
                                      "excluded_review_projects": ["g/p"]}))
        env = {**os.environ, "LLMFILES_WORK_CONFIG": str(config)}
        run = subprocess.run([sys.executable, SCRIPT, "prepare", self.session["url"]],
                             capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("excluded from reviews", run.stdout)

    def test_diff_ignores_external_diff_and_textconv_drivers(self):
        run = self.call("diff")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("+head", run.stdout)
        self.assertFalse(self.pwned.exists())

    def test_writes_are_refused_in_a_dry_run(self):
        for verb in (["post-note", "--file", "source", "--line", "1", "--body", "x"],
                     ["reply-resolve", "--discussion", "abcdef12", "--body", "x"],
                     ["cache-check", "--coverage", "native"], ["cache-record"]):
            self.refused("dry run", *verb)
        self.assertEqual(self.posted(), "")

    def test_refuses_arguments_that_leave_the_review(self):
        self.refused("Invalid path", "diff", "../../etc/passwd")
        self.refused("Invalid path", "diff", "--", "-x")
        self.refused("Expected a commit sha", "show", "HEAD^")
        self.refused("one commit of this MR", "show", self.session["base"])
        self.refused("is no directory under", "sweep", "--within", "../..", "x")
        self.refused("Expected a Jira key", "ticket", "$(id)")
        self.assertFalse(self.pwned.exists())

    def test_show_accepts_a_commit_of_the_mr(self):
        run = self.call("show", "HEAD")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("+head", run.stdout)

    def test_sweep_reads_other_repos_but_no_hidden_or_ignored_file(self):
        mirror = Path(self.session["repoRoot"])
        for repo in ("p", "group/other"):
            (mirror / repo).mkdir(parents=True)
            git(mirror / repo, "init", "-q")
            (mirror / repo / "a.ts").write_text("const STAFF_ROLES = [1]\n")
        other = mirror / "group/other"
        (other / ".env").write_text("STAFF_ROLES = [secret]\n")
        (other / "secrets.yml").write_text("STAFF_ROLES = [secret]\n")
        (other / ".gitignore").write_text("secrets.yml\n")
        # A meta repo at the mirror root ignores its child repos.
        git(mirror, "init", "-q")
        (mirror / ".gitignore").write_text("group/\np/\n")
        run = self.call("sweep", "STAFF_ROLES = [")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "group/other/a.ts:1:const STAFF_ROLES = [1]")
        run = self.call("sweep", "--within", str(other), "STAFF_ROLES")
        self.assertEqual(run.stdout.strip(), "group/other/a.ts:1:const STAFF_ROLES = [1]")
        self.refused("is no directory", "sweep", "--within", "group/other/.env", "x")
        self.refused("Hidden directories", "sweep", "--within", "group/other/.git", "x")
        self.refused("OUT/head", "sweep", "--within", "p", "x")

    def test_post_note_needs_an_added_line_an_unmoved_head_and_a_free_anchor(self):
        self.save_session(dry=False)
        self.refused("No added line at that anchor", "post-note", "--file", "source", "--line", "2",
                     "--body", "x")
        self.serve("f" * 40, [])
        self.refused("head moved", "post-note", "--file", "source", "--line", "1", "--body", "x")
        self.serve(self.session["head"], [self.own_thread()])
        self.refused("already sits at that anchor", "post-note", "--file", "source", "--line", "1",
                     "--body", "x")
        self.assertEqual(self.posted(), "")
        self.serve(self.session["head"], [])
        run = self.call("post-note", "--file", "source", "--line", "1", "--body", "finding")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("--file source --line 1", self.posted())
        self.assertIn(marker(self.session["head"]), self.posted())

    def test_reply_resolve_touches_only_an_open_thread_of_yours(self):
        self.save_session(dry=False)
        theirs = self.own_thread("1111111111")
        theirs["notes"][0]["author"]["username"] = "someone"
        self.serve(self.session["head"], [theirs, self.own_thread("2222222222", resolved=True)])
        self.refused("no single thread of yours", "reply-resolve", "--discussion", "11111111", "--body", "x")
        self.refused("already resolved", "reply-resolve", "--discussion", "22222222", "--body", "x")
        self.assertEqual(self.posted(), "")
        self.serve(self.session["head"], [self.own_thread("3333333333")])
        run = self.call("reply-resolve", "--discussion", "33333333", "--body", "Fixed.")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("--reply 3333333333", self.posted())
        self.assertIn("resolve 1 3333333333", self.posted())

    def test_only_a_prepared_private_directory_is_accepted(self):
        self.assertNotEqual(self.call("log", directory=self.out / "head").returncode, 0)
        self.assertNotEqual(self.call("log", directory=f"{self.out}/../glablite.test").returncode, 0)
        self.out.chmod(0o755)
        self.assertNotEqual(self.call("log").returncode, 0)
        self.out.chmod(0o700)
        self.assertEqual(self.call("log").returncode, 0)


class LastMarker(unittest.TestCase):
    def setUp(self):
        self.module = load_module()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        for value in ("one", "two", "three"):
            git(self.repo, "-c", "user.email=t@example.org", "-c", "user.name=t", "commit", "-q",
                "--allow-empty", "-m", value)
        self.one, self.two, self.head = git(self.repo, "rev-list", "--reverse", "HEAD").split()

    def notes(self, *rows):
        return [{"notes": [{"author": {"username": who}, "body": marker(sha), "created_at": when}]}
                for who, sha, when in rows]

    def last(self, *rows):
        return self.module.last_marker(self.notes(*rows), "me", self.head, self.repo)

    def test_picks_your_newest_marker_still_in_the_history(self):
        self.assertIsNone(self.last())
        self.assertIsNone(self.last(("someone", self.two, "2026-01-02")))
        self.assertEqual(self.last(("me", self.two, "2026-01-02"), ("me", self.one, "2026-01-01")), self.two)
        self.assertEqual(self.last(("me", self.head, "2026-01-03")), self.head)
        # A rebase drops the reviewed sha, so the whole diff is reviewed again.
        self.assertIsNone(self.last(("me", "a" * 40, "2026-01-03")))


if __name__ == "__main__":
    unittest.main()
