import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    "orca_cleanup", Path(__file__).resolve().parent.parent / "orca-cleanup.py"
)
oc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oc)

HOUR = 3600


def worktree(**overrides):
    facts = {
        "path": "/w/feature",
        "is_main": False,
        "exists": True,
        "pinned": False,
        "kept_path": False,
        "dirty": False,
        "merged": "ancestor of origin/main",
        "temp_root": False,
        "idle_s": 10 * HOUR,
        "agent_busy": False,
        "worker_live": False,
    }
    return {**facts, **overrides}


class WorktreeVerdict(unittest.TestCase):
    def test_merged_clean_idle_worktree_is_removed(self):
        self.assertEqual(oc.worktree_verdict(worktree())[0], "remove")

    def test_main_checkout_is_never_removed(self):
        self.assertIsNone(oc.worktree_verdict(worktree(is_main=True))[0])

    def test_unmerged_worktree_is_kept_silently(self):
        self.assertIsNone(oc.worktree_verdict(worktree(merged=None))[0])

    def test_merged_but_dirty_worktree_is_kept_and_reported(self):
        verdict, reason = oc.worktree_verdict(worktree(dirty=True))
        self.assertEqual(verdict, "keep")
        self.assertIn("uncommitted", reason)

    def test_busy_agent_keeps_worktree(self):
        self.assertEqual(oc.worktree_verdict(worktree(agent_busy=True))[0], "keep")

    def test_live_worker_keeps_worktree(self):
        self.assertEqual(oc.worktree_verdict(worktree(worker_live=True))[0], "keep")

    def test_recent_activity_keeps_worktree(self):
        self.assertEqual(oc.worktree_verdict(worktree(idle_s=HOUR))[0], "keep")

    def test_pinned_or_kept_path_keeps_worktree(self):
        self.assertEqual(oc.worktree_verdict(worktree(pinned=True))[0], "keep")
        self.assertEqual(oc.worktree_verdict(worktree(kept_path=True))[0], "keep")

    def test_stale_temp_worktree_is_removed_even_when_dirty_and_unmerged(self):
        facts = worktree(temp_root=True, dirty=True, merged=None, idle_s=30 * HOUR)
        self.assertEqual(oc.worktree_verdict(facts)[0], "force-remove")

    def test_never_committed_worktree_waits_three_days(self):
        self.assertIsNone(oc.worktree_verdict(worktree(empty=True, idle_s=30 * HOUR))[0])
        self.assertEqual(oc.worktree_verdict(worktree(empty=True, idle_s=80 * HOUR))[0], "remove")

    def test_fresh_temp_worktree_is_kept(self):
        facts = worktree(temp_root=True, dirty=True, merged=None, idle_s=2 * HOUR)
        self.assertIsNone(oc.worktree_verdict(facts)[0])


class HubLeads(unittest.TestCase):
    def test_lead_is_kept_while_a_child_is_kept(self):
        tree = {"lead": ["a", "b"], "a": [], "b": []}
        self.assertEqual(oc.prune_leads({"lead", "a"}, tree), {"a"})

    def test_lead_goes_when_every_child_goes(self):
        tree = {"lead": ["a"], "a": []}
        self.assertEqual(oc.prune_leads({"lead", "a"}, tree), {"lead", "a"})


class ComposeVerdict(unittest.TestCase):
    def test_project_of_missing_checkout_goes_down(self):
        project = {"name": "app", "working_dir": "/gone", "config_files": []}
        self.assertEqual(oc.compose_verdict(project, set(), set(), set().__contains__), "down")

    def test_project_of_removed_worktree_goes_down(self):
        project = {"name": "app", "working_dir": "/w/feature/api", "config_files": []}
        self.assertEqual(oc.compose_verdict(project, set(), {"/w/feature"}, {"/w/feature/api"}.__contains__), "down")

    def test_kept_project_never_goes_down(self):
        project = {"name": "stack", "working_dir": "/gone", "config_files": []}
        self.assertIsNone(oc.compose_verdict(project, {"stack"}, set(), set().__contains__))

    def test_kept_project_serving_a_missing_override_is_repaired(self):
        project = {"name": "stack", "working_dir": "/s", "config_files": ["/s/compose.yaml", "/gone/override.yaml"]}
        self.assertEqual(oc.compose_verdict(project, {"stack"}, set(), {"/s", "/s/compose.yaml"}.__contains__), "repair")

    def test_project_without_working_dir_label_is_left_alone(self):
        project = {"name": "supabase-stack", "working_dir": "", "config_files": []}
        self.assertIsNone(oc.compose_verdict(project, set(), set(), set().__contains__))

    def test_kept_project_without_working_dir_label_is_not_repaired(self):
        project = {"name": "stack", "working_dir": "", "config_files": ["/s/compose.yaml", "/gone/override.yaml"]}
        self.assertIsNone(oc.compose_verdict(project, {"stack"}, set(), {"/s/compose.yaml"}.__contains__))

    def test_project_of_live_checkout_is_left_alone(self):
        project = {"name": "app", "working_dir": "/repo", "config_files": ["/repo/compose.yaml"]}
        self.assertIsNone(oc.compose_verdict(project, set(), set(), {"/repo", "/repo/compose.yaml"}.__contains__))


class ComposeTeardown(unittest.TestCase):
    """The teardown removes a whole project with its volumes, so every container has to agree."""

    def clean(self, *working_dirs):
        containers = [{"Id": str(n), "Name": f"/app-{n}", "Config": {"Labels": {
            "com.docker.compose.project": "app", **({"com.docker.compose.project.working_dir": d} if d else {})}}}
            for n, d in enumerate(working_dirs)]
        cleanup = oc.Cleanup(True, {})
        with mock.patch.object(oc, "run", side_effect=[(0, "ids", ""), (0, json.dumps(containers), ""), (0, "", "")]):
            cleanup.containers()
        return [e["target"] for e in cleanup.done], [e["target"] for e in cleanup.kept]

    def test_goes_down_once_when_every_checkout_is_gone(self):
        self.assertEqual(self.clean("/gone/a", "/gone/b"), (["app"], []))

    def test_is_kept_and_reported_while_one_container_may_be_in_use(self):
        with tempfile.TemporaryDirectory() as live:
            for dirs in (("/gone", live), (live, "/gone"), ("/gone", None)):
                with self.subTest(dirs=dirs):
                    self.assertEqual(self.clean(*dirs), ([], ["app"]))

    def test_a_project_with_no_missing_checkout_is_not_reported(self):
        with tempfile.TemporaryDirectory() as live:
            self.assertEqual(self.clean(live, None), ([], []))


class ComposeVolumes(unittest.TestCase):
    """A stopped stack with the same project name shares the project label, so that label proves nothing."""

    PROJECT = {"com.docker.compose.project": "app"}
    VOLUMES = {
        "app_db": {**PROJECT, "com.docker.compose.volume": "db"},
        "supabase_db_app": {**PROJECT, "com.supabase.cli.project": "app"},
        "anonymous": {"com.docker.volume.anonymous": ""},
        "other_db": {"com.docker.compose.project": "other", "com.docker.compose.volume": "db"},
        "shared-cache": None,
    }

    def clean(self, dry_run=False, failing=None):
        """Take down project `app` on a fake docker that holds VOLUMES, and return the cleanup and its commands."""
        container = {"Id": "1", "Name": "/app-1", "Config": {"Labels": {
            **self.PROJECT, "com.docker.compose.project.working_dir": "/gone"}},
            "Mounts": [{"Type": "volume", "Name": "app_db"}, {"Type": "volume", "Name": "anonymous"},
                       {"Type": "volume", "Name": "other_db"}, {"Type": "volume", "Name": "shared-cache"},
                       {"Type": "bind", "Source": "/gone/src"}]}
        calls = []

        def docker(cmd, cwd=None):
            calls.append(cmd)
            if failing and cmd[1:3] == failing:
                return 1, "", "docker failed"
            if cmd[1] == "ps":
                return 0, "1", ""
            if cmd[1] == "inspect":
                return 0, json.dumps([container]), ""
            if cmd[1:3] == ["volume", "ls"]:
                return 0, "app_db\nsupabase_db_app", ""
            if cmd[1:3] == ["volume", "inspect"]:
                return 0, json.dumps([{"Name": n, "Labels": self.VOLUMES[n]} for n in cmd[3:]]), ""
            return 0, "", ""

        cleanup = oc.Cleanup(dry_run, {})
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(oc, "LOG", Path(tmp) / "log.jsonl"), \
                mock.patch.object(oc, "run", side_effect=docker):
            cleanup.containers()
        return cleanup, [c for c in calls if c[1] == "compose" or c[1:3] == ["volume", "rm"]]

    def test_removes_only_volumes_compose_made_for_the_project(self):
        cleanup, commands = self.clean()
        self.assertEqual(commands[-1], ["docker", "volume", "rm", "anonymous", "app_db"])
        self.assertEqual([e["target"] for e in cleanup.kept], ["other_db", "shared-cache", "supabase_db_app"])
        self.assertEqual(cleanup.errors, [])

    def test_compose_itself_is_never_asked_to_remove_volumes(self):
        _, commands = self.clean()
        self.assertEqual(commands[0], ["docker", "compose", "-p", "app", "down", "--remove-orphans"])

    def test_a_dry_run_removes_nothing_and_reports_the_kept_volumes(self):
        cleanup, commands = self.clean(dry_run=True)
        self.assertEqual(commands, [])
        self.assertEqual([e["target"] for e in cleanup.kept], ["other_db", "shared-cache", "supabase_db_app"])

    def test_unreadable_volumes_leave_the_project_up(self):
        for failing in (["volume", "ls"], ["volume", "inspect"]):
            with self.subTest(failing=failing):
                cleanup, commands = self.clean(failing=failing)
                self.assertEqual(commands, [])
                self.assertEqual([e["target"] for e in cleanup.errors], ["app"])

    def test_a_failed_teardown_removes_no_volume(self):
        cleanup, commands = self.clean(failing=["compose", "-p"])
        self.assertEqual(len(commands), 1)
        self.assertEqual([e["target"] for e in cleanup.errors], ["app"])


class ProcessVerdict(unittest.TestCase):
    def test_server_in_missing_dir_is_killed(self):
        self.assertTrue(oc.should_kill({"command": "node", "cwd": "/gone"}, set(), set().__contains__))

    def test_server_in_removed_worktree_is_killed(self):
        proc = {"command": "node", "cwd": "/w/feature/web"}
        self.assertTrue(oc.should_kill(proc, {"/w/feature"}, {"/w/feature/web"}.__contains__))

    def test_shell_is_never_killed(self):
        self.assertFalse(oc.should_kill({"command": "zsh", "cwd": "/gone"}, set(), set().__contains__))

    def test_process_in_live_dir_is_left_alone(self):
        self.assertFalse(oc.should_kill({"command": "node", "cwd": "/repo"}, set(), {"/repo"}.__contains__))

    def test_sibling_path_with_shared_prefix_is_not_inside(self):
        proc = {"command": "node", "cwd": "/w/feature-2"}
        self.assertFalse(oc.should_kill(proc, {"/w/feature"}, {"/w/feature-2"}.__contains__))


class BranchVerdict(unittest.TestCase):
    def branch(self, **overrides):
        facts = {"name": "feat/x", "checked_out": False, "is_base": False, "kept": False,
                 "merged": "ancestor of origin/main", "age_s": HOUR}
        return {**facts, **overrides}

    def test_merged_branch_is_deleted(self):
        self.assertEqual(oc.branch_verdict(self.branch()), "delete")

    def test_checked_out_base_or_kept_branch_stays(self):
        for facts in (self.branch(checked_out=True), self.branch(is_base=True), self.branch(kept=True)):
            self.assertIsNone(oc.branch_verdict(facts))

    def test_unmerged_branch_stays(self):
        self.assertIsNone(oc.branch_verdict(self.branch(merged=None)))

    def test_old_agent_scratch_branch_is_deleted_unmerged(self):
        facts = self.branch(name="worktree-agent-abc", merged=None, age_s=20 * 24 * HOUR)
        self.assertEqual(oc.branch_verdict(facts), "delete")

    def test_recent_agent_scratch_branch_stays(self):
        facts = self.branch(name="worktree-opencode-x", merged=None, age_s=2 * 24 * HOUR)
        self.assertIsNone(oc.branch_verdict(facts))


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class MergedEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "config", "user.name", "t")
        self.commit("base.txt", "base")

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, name, text):
        (self.repo / name).write_text(text)
        git(self.repo, "add", name)
        git(self.repo, "commit", "-q", "-m", name)
        return git(self.repo, "rev-parse", "HEAD")

    def test_ancestor_of_base_is_merged(self):
        git(self.repo, "switch", "-q", "-c", "feat")
        tip = self.commit("a.txt", "a")
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "-q", "--ff-only", "feat")
        self.assertIn("ancestor", oc.merged_evidence(self.repo, "feat", tip, "main", lookup_mr=False))

    def test_cherry_picked_commits_are_merged(self):
        git(self.repo, "switch", "-q", "-c", "feat")
        tip = self.commit("a.txt", "a")
        git(self.repo, "switch", "-q", "main")
        self.commit("other.txt", "other")
        git(self.repo, "cherry-pick", tip)
        self.assertIn("patch", oc.merged_evidence(self.repo, "feat", tip, "main", lookup_mr=False))

    def test_unmerged_branch_has_no_evidence(self):
        git(self.repo, "switch", "-q", "-c", "feat")
        tip = self.commit("a.txt", "a")
        self.assertIsNone(oc.merged_evidence(self.repo, "feat", tip, "main", lookup_mr=False))


class TempRoots(unittest.TestCase):
    def test_claude_scratchpad_is_a_temp_root(self):
        path = str(Path.home() / ".claude/runtime/claude-502/x/scratchpad/eval/repo")
        self.assertTrue(oc.under_temp_root(path))

    def test_orca_workspace_is_not(self):
        self.assertFalse(oc.under_temp_root(str(Path.home() / "orca/workspaces/repo/feat")))


if __name__ == "__main__":
    unittest.main()
