import unittest
from collections import Counter
from datetime import date

from transcript_fixtures import load_script

prep = load_script("standup-prep.py")
DAY = date(2026, 4, 17)
STAMP = "2026-04-17T12:00:00Z"


class Standup(unittest.TestCase):
    def setUp(self):
        self.calls = Counter()
        event = {"project_id": 7, "target_type": "MergeRequest", "target_iid": 3,
                 "action_name": "approved", "created_at": STAMP}
        self.data = {
            "users?username=a": [{"username": "a", "id": 1}],
            "users?username=b": [{"username": "b", "id": 2}],
            "users/1/events?after=2026-04-16&per_page=100&page=1": [event] * 100,
            "users/1/events?after=2026-04-16&per_page=100&page=2": [
                dict(event, project_id=8), dict(event, created_at="2026-04-16T23:59:59Z"),
                dict(event, target_type="Note", target_iid=None,
                     note={"noteable_type": "MergeRequest", "noteable_iid": 3, "body": "review"})],
            "users/2/events?after=2026-04-16&per_page=100&page=1": [],
            "merge_requests?scope=all&author_username=b&updated_after=2026-04-17T00:00:00Z&per_page=100&page=1":
                [{"project_id": 7, "iid": 3, "title": "stale"}],
            "projects/7": {"path_with_namespace": "org/sub/repo"},
            "projects/8": {"path_with_namespace": "org-other/repo"},
            "projects/7/merge_requests/3": {"title": "actual", "state": "opened", "target_branch": "release"},
            "projects/7/merge_requests/3/commits?per_page=100&page=1":
                [{"title": "fix", "committed_date": STAMP}, {"title": "old", "committed_date": "2025-01-01T00:00:00Z"}],
            "projects/7/merge_requests/3/notes?per_page=100&page=1":
                [{"body": "mine", "author": {"id": 2}, "created_at": STAMP},
                 {"body": "other", "author": {"id": 1}, "created_at": STAMP}],
        }

    def api(self, path):
        self.calls[path] += 1
        return self.data[path]

    def test_shared_reads_pagination_group_and_fallback(self):
        report = prep.collect(["a", "b", "a"], DAY, "org", self.api)
        self.assertEqual(len(report["members"]["a"]["events"]), 101)
        self.assertEqual(report["members"]["a"]["events"][-1]["comment"], "review")
        self.assertEqual(set(report["mrs"]), {"7!3"})
        self.assertEqual(report["mrs"]["7!3"]["title"], "actual")
        self.assertEqual(max(self.calls.values()), 1)
        fallback = report["members"]["b"]["fallback"]["7!3"]
        self.assertEqual([c["title"] for c in fallback["commits"]], ["fix"])
        self.assertEqual(fallback["notes"], ["mine"])

    def test_partial_failure_is_not_inactivity(self):
        del self.data["projects/7/merge_requests/3"]
        self.data["users?username=missing"] = []
        report = prep.collect(["missing", "a"], DAY, "org", self.api)
        self.assertTrue(report["members"]["missing"]["gaps"])
        self.assertTrue(report["members"]["a"]["gaps"])
        self.assertNotIn("7!3", report["mrs"])

    def test_inaccessible_project_never_leaks_event_text(self):
        del self.data["projects/7"]
        report = prep.collect(["a"], DAY, "org", self.api)
        self.assertEqual(report["members"]["a"]["events"], [])
        self.assertEqual(report["members"]["a"]["gaps"], ["project 7"])
        self.assertFalse(any("/merge_requests/" in path for path in self.calls))

    def test_failed_feed_does_not_trigger_empty_history_fallback(self):
        del self.data["users/2/events?after=2026-04-16&per_page=100&page=1"]
        report = prep.collect(["b"], DAY, "org", self.api)
        self.assertEqual(report["members"]["b"]["gaps"], ["events"])
        self.assertFalse(any("merge_requests" in path for path in self.calls))
