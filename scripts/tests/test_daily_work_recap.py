import os
import unittest
from unittest.mock import patch

from transcript_fixtures import SCRIPTS, load_script

with patch.dict(os.environ, LLMFILES_WORK_CONFIG=str(SCRIPTS.parent / "local.example/work.json")):
    recap = load_script("daily-work-recap.py")


class SessionBatches(unittest.TestCase):
    def test_every_transcript_even_after_three_full_batches(self):
        sessions = [{"project": "api", "path": str(i), "bytes": 50} for i in range(27)]
        batches = list(recap.session_batches(sessions))
        self.assertEqual([len(batch) for batch in batches], [8, 8, 8, 3])
        self.assertEqual([row for batch in batches for row in batch], sessions)

    def test_separate_projects_and_large_histories(self):
        sessions = [{"project": project, "path": str(i), "bytes": size}
                    for i, (project, size) in enumerate([("web", 1), ("api", 1), ("web", 7), ("web", 12)])]
        batches = list(recap.session_batches(sessions, byte_limit=8))
        self.assertEqual([[row["path"] for row in batch] for batch in batches], [["1"], ["0", "2"], ["3"]])
        self.assertEqual(list(recap.session_batches([])), [])
