import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from transcript_fixtures import SCRIPTS, load_script


class Helpers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "work.json"
        roster = self.root / "team directory.yaml"
        roster.write_text("""teams:
- id: team
  members: [{gitlab: Me}, {gitlab: a}, {gitlab: b}, {gitlab: B}, {gitlab: c}, {name: x}]
- id: other
  members: [{gitlab: outsider}]
""")
        self.config.write_text(
            json.dumps(
                dict(team_id="team", platform_directory=str(roster), repo_root=tmp.name)
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                LLMFILES_WORK_CONFIG=str(self.config),
                HOME=tmp.name,
                PATH=tmp.name + os.pathsep + os.environ["PATH"],
            )
        )

    def fake(self, body):
        cli = self.root / "glab"
        cli.write_text(
            f"#!{sys.executable}\nimport sys,json\npath=sys.argv[-1]\n" + body
        )
        cli.chmod(0o700)

    def cli(self, name, *args, error=False):
        result = subprocess.run(
            [sys.executable, SCRIPTS / name, *args], capture_output=True, text=True
        )
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_refresh_reads_all_pages_and_invalidates_stale_files_on_failure(self):
        self.fake("""
if path == 'projects/g%2Fp/merge_requests/3':
    print(json.dumps(dict(iid=3,state='opened',web_url='https://gitlab.com/g/p/-/merge_requests/3')))
elif path.endswith('discussions?per_page=100&page=1'):
    print(json.dumps([dict(id=i, notes=[{}]) for i in range(100)]))
elif path.endswith('page=2'):
    print('[]')
else: sys.exit(1)
""")
        args = ("refresh", self.root, "g/p", "3")
        self.assertEqual(self.cli("mr-review.py", *args)["state"], "opened")
        self.assertEqual(len(json.loads((self.root / "notes.json").read_text())), 100)
        self.fake("print('{' if 'discussions' in path else '{}')")
        self.cli("mr-review.py", *args, error=True)
        for file in ["mr.json", "notes.json"]:
            self.assertFalse((self.root / file).exists())

    def test_rank_only_roster_excluding_self_by_merge_time(self):
        self.fake("""
from datetime import datetime, timezone, timedelta
now=datetime.now(timezone.utc)
if path == 'user': print('{"username":"me"}')
elif path.startswith('projects/g%2Fp/merge_requests?state=merged&updated_after='):
    rows = [('Me',0),('outsider',1),('B',3),('a',100),('c',1),('c',2)]
    print(json.dumps([dict(author=dict(username=u), merged_at=(now-timedelta(days=d)).isoformat()) for u,d in rows]))
else: sys.exit(1)
""")
        self.assertEqual(
            self.cli("glab-reviewers.py", "g/p"),
            [{"username": "c", "merged": 2}, {"username": "b", "merged": 1}],
        )
        self.fake("print('{}')")
        self.cli("glab-reviewers.py", "g/p", error=True)

    def test_live_status_ids_only_and_no_creation(self):
        db = self.root / "state.db"
        self.cli("orca-status.py", db, error=True)
        self.assertFalse(db.exists())
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("create table profile_state_documents(domain, payload)")
            labels = ["IMPLEMENT", "Review", "Verify", "MR", "Green"]
            statuses = [dict(id=str(i), label=s) for i, s in enumerate(labels)] + [
                dict(id="completed", label="Done")
            ]
            conn.execute(
                "insert into profile_state_documents values ('ui',?)",
                (json.dumps(dict(workspaceStatuses=statuses)),),
            )
        self.assertEqual(
            self.cli("orca-status.py", db),
            ["0", "0", "0", "1", "2", "3", "4", "4", "completed"],
        )
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute(
                "update profile_state_documents set payload=?",
                (
                    json.dumps(
                        dict(workspaceStatuses=[dict(id="in-review", label="Review")])
                    ),
                ),
            )
        self.assertEqual(
            self.cli("orca-status.py", db), [None] * 5 + ["in-review"] * 3 + [None]
        )

    def test_queue_cli_keeps_all_assignments_in_serial_mode(self):
        self.fake("""
if path == '/user':
    print('{"id": 7, "username": "me"}')
elif path.startswith('/merge_requests?'):
    row = dict(project_id=1, references=dict(full='g/p!1'), author=dict(name='author'),
               title='fix', web_url='url', created_at='2026-01-01', updated_at='2026-01-02',
               source_branch='work', target_branch='main')
    print(json.dumps([dict(row, iid=i) for i in [1,2]]))
elif path.endswith('/approvals'):
    print('{"user_has_approved":false}')
elif path.endswith('/changes'):
    print('{"changes":[]}')
elif 'discussions' in path:
    print('[]')
else:
    print('{"references":{"full":"g/p!1"}}')
""")
        result = self.cli("glab-review-queue.py", "--limited", "--max-idle-days", "0")
        self.assertEqual(result["suggested_concurrency"], 1)
        self.assertEqual([mr["iid"] for mr in result["queue"]], [1, 2])

    def test_queue_limits_and_pressure(self):
        queue = load_script("glab-review-queue.py")
        self.assertEqual(queue.width([], 8), 0)
        self.assertEqual(queue.width([{}] * 6, 2), 2)
        self.assertEqual(queue.width([{}] * 2, 6), 2)
        self.assertLess(queue.width([dict(changes_count="1000+")] * 6, 6), 6)
        self.assertEqual(queue.width([{}] * 6, 6, limited=True), 1)
        self.fake("sys.exit('HTTP 429 Too Many Requests')")
        with self.assertRaises(queue.RateLimited):
            queue.api("/user")
