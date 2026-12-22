import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CHECK = Path(__file__).resolve().parents[2] / "hooks" / "check-repo.py"
spec = importlib.util.spec_from_file_location("check_repo", CHECK)
repo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repo)


class DisallowedTools(unittest.TestCase):
    def check(self, field):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewer.md"
            path.write_text("---\nname: reviewer\ndescription: Reviews code\nmodel: opus\neffort: high\n"
                            + field + "\n---\n")
            with patch.object(repo, "ROOT", path.parent), patch.object(repo, "tracked", return_value=[path]), \
                    patch.object(repo, "errors", []):
                repo.check_agents()
                return repo.errors

    def test_valid_formats(self):
        for field in ("disallowedTools: Edit, Workflow, mcp__*",
                      'disallowedTools: [Read, "Bash(git push *)"]',
                      "disallowedTools:\n  - Agent\n  - Write  # protects files"):
            with self.subTest(field=field):
                self.assertEqual(self.check(field), [])

    def test_reports_each_unknown_name(self):
        for field in ("disallowedTools: Reaad, Edit, Writ",
                      "disallowedTools:\n  - Reaad\n  - Edit\n  - Writ"):
            with self.subTest(field=field):
                errors = self.check(field)
                self.assertEqual(len(errors), 2)
                self.assertIn("`Reaad`", errors[0])
                self.assertIn("`Writ`", errors[1])

    def test_skips_empty_names_and_null(self):
        for field in ("disallowedTools: Edit, Write,", "disallowedTools:"):
            with self.subTest(field=field):
                self.assertEqual(self.check(field), [])


class AgentFrontmatter(unittest.TestCase):
    def check(self, field):
        return DisallowedTools.check(self, field)

    def test_reports_ruby_parse_error(self):
        errors = self.check("extra: &a x\nother: *a")
        self.assertEqual(len(errors), 1)
        self.assertIn("alias", errors[0])
        self.assertNotIn("from ", errors[0])

    def test_reports_non_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewer.md"
            path.write_text("---\n- a\n- b\n---\n")
            with patch.object(repo, "ROOT", path.parent), patch.object(repo, "errors", []):
                self.assertIsNone(repo.frontmatter(path, agent=True))
                self.assertIn("must be a YAML mapping", repo.errors[0])

    def test_missing_ruby_fails_instead_of_crashing(self):
        run = subprocess.run

        def no_ruby(args, **kwargs):
            if args[0] == "ruby":
                raise FileNotFoundError(args[0])
            return run(args, **kwargs)

        with patch.object(repo.subprocess, "run", side_effect=no_ruby):
            errors = self.check("disallowedTools: Edit")
        self.assertEqual(len(errors), 1)
        self.assertIn("ruby", errors[0])


class OpencodePins(unittest.TestCase):
    def check(self, name, model):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            claude, wrapper = root / "agents/worker.md", root / f"opencode/agents/{name}.md"
            claude.parent.mkdir()
            wrapper.parent.mkdir(parents=True)
            claude.write_text("---\nname: worker\ndescription: Works\nmodel: opus\neffort: medium\n---\n")
            wrapper.write_text(f"---\ndescription: Works\nmode: subagent\nmodel: {model}\n---\n")
            files = {"agents/*.md": [claude], "opencode/agents/*.md": [wrapper]}
            with patch.object(repo, "ROOT", root), patch.object(repo, "tracked", side_effect=files.get), \
                    patch.object(repo, "errors", []):
                repo.check_opencode_agents()
                return repo.errors

    def test_the_claude_pin_and_another_provider_pass(self):
        for model in ("claude-agent/opus#medium", "openai/gpt-6.3-astra#high"):
            with self.subTest(model=model):
                self.assertEqual(self.check("worker", model), [])

    def test_a_different_claude_model_or_effort_is_reported(self):
        for model in ("claude-agent/opus#high", "claude-agent/sonnet#medium"):
            with self.subTest(model=model):
                errors = self.check("worker", model)
                self.assertEqual(len(errors), 1)
                self.assertIn("`claude-agent/opus#medium`", errors[0])

    def test_only_a_listed_agent_may_lack_a_claude_counterpart(self):
        self.assertEqual(self.check("reviewer-opus", "claude-agent/opus#high"), [])
        self.assertIn("has no Claude agent", self.check("conductor", "claude-agent/opus#medium")[0])
