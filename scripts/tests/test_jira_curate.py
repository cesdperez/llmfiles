import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
CONFIG = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
json.dump({"gitlab_group": "acme", "team_jira_project": "PE",
           "jira_base_url": "https://acme.atlassian.net/browse/"}, CONFIG)
CONFIG.close()
with mock.patch.dict(os.environ, {"LLMFILES_WORK_CONFIG": CONFIG.name}):
    SPEC = importlib.util.spec_from_file_location("jira_curate", SCRIPTS / "jira-curate.py")
    jc = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(jc)
os.unlink(CONFIG.name)

NOW = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)


def mr(state="merged", draft=False, deploy="in prod"):
    return {"state": state, "draft": draft, "deploy": deploy}


def merged(sha="abc"):
    return {"state": "merged", "project_id": 1, "merge_commit_sha": sha}


class RunJson(unittest.TestCase):
    def run_with(self, stdout="", stderr="", code=0, **options):
        result = subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)
        with mock.patch.object(jc.subprocess, "run", return_value=result):
            return jc.run_json(["glab", "api", "user"], **options)

    def test_ignores_stderr_noise_and_accepts_the_named_exit_codes(self):
        self.assertEqual(self.run_with('{"ok": 1}', "Update available"), {"ok": 1})
        self.assertEqual(self.run_with('{"ok": 1}', code=3, ok_codes=(0, 3)), {"ok": 1})

    def test_failures_surface_stderr(self):
        with self.assertRaisesRegex(jc.CommandError, "401"):
            self.run_with(stderr="401 Unauthorized", code=1)
        with self.assertRaisesRegex(jc.CommandError, "no JSON.*warn"):
            self.run_with("key: value", "warn")


class Suggest(unittest.TestCase):
    def test_status_follows_the_mrs(self):
        opened, draft = mr("opened", deploy=None), mr("opened", True, None)
        for mrs, status in [
            ([], None),
            ([mr()], "Done"),
            ([mr(deploy="no prod environment")], "Done"),
            ([mr(), mr(deploy="waiting")], "Ready to Deploy"),
            ([mr(), opened], "In Review"),
            ([opened, draft], "In Progress"),
            ([mr(deploy="unknown")], None),
        ]:
            with self.subTest(mrs=mrs):
                self.assertEqual(jc.suggest(mrs), status)


class Window(unittest.TestCase):
    def test_starts_at_the_last_run_else_ten_days_ago(self):
        last = "2026-12-29T08:00:00+00:00"
        self.assertEqual(jc.window_start({"last_run": last}, None, NOW), jc.parse_time(last))
        self.assertEqual(jc.window_start({}, None, NOW), NOW - timedelta(days=10))
        self.assertEqual(jc.window_start({"last_run": last}, "2026-12-01", NOW),
                         datetime(2026, 12, 1, tzinfo=timezone.utc))


class Keys(unittest.TestCase):
    def test_reads_title_and_branch_only(self):
        found = jc.keys_in({"title": "fix(PE-1, LX-22): x", "source_branch": "feat/con-3-y",
                            "description": "see PE-9"})
        self.assertEqual(found, {"PE-1", "LX-22", "CON-3"})

    def test_a_moved_ticket_answers_to_its_old_key(self):
        items = [{"input": "IS-1", "ok": True, "data": {"key": "LX-2"}},
                 {"input": "CVE-2026", "ok": False}]
        with mock.patch.object(jc, "read_workitems", return_value={"items": items}):
            found, current = jc.get_tickets({"IS-1", "CVE-2026"})
        self.assertEqual((list(found), current), (["LX-2"], {"IS-1": "LX-2"}))

    def test_reads_a_single_ticket(self):
        with mock.patch.object(jc, "read_workitems", return_value=[{"key": "PE-1"}]):
            self.assertEqual(jc.get_tickets({"PE-1"})[1], {"PE-1": "PE-1"})


class Deploy(unittest.TestCase):
    def state(self, prod, base=None):
        # A commit carries a "message" field, which must not read as an API error.
        with mock.patch.object(jc, "run_json",
                               return_value={"id": base, "message": "a commit"}):
            return jc.deploy_state(merged(), prod)

    def test_state(self):
        self.assertEqual(self.state({"sha": "new"}, base="abc"), "in prod")
        self.assertEqual(self.state({"sha": "old"}, base="old"), "waiting")
        self.assertEqual(self.state({}), "waiting")
        self.assertEqual(self.state(None), "no prod environment")
        self.assertEqual(self.state(jc.CommandError("x")), "unknown")

    def test_prod_environment_names(self):
        names = ["prod", "production", "sites-production", "staging", "product-demo", "dr"]
        self.assertEqual([n for n in names if jc.PROD_ENV.search(n)], names[:3])


class Record(unittest.TestCase):
    def test_keeps_earlier_links(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(jc, "LEDGER", Path(folder) / "ledger.json"):
            jc.record("2026-12-30T10:00:00+00:00", ["acme/app!1=PE-1"])
            jc.record("2026-12-31T10:00:00+00:00", ["acme/app!2=PE-2"])
            self.assertEqual(jc.load_ledger(), {
                "last_run": "2026-12-31T10:00:00+00:00",
                "links": {"acme/app!1": "PE-1", "acme/app!2": "PE-2"}})


if __name__ == "__main__":
    unittest.main()
