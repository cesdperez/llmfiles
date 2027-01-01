import contextlib
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    "scrub_secrets", Path(__file__).resolve().parent.parent / "scrub-secrets.py"
)
ss = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ss)

# Built from parts, so secret scanners do not flag this file.
GITLAB = "gl" + "pat-" + "Zk3vQ9sLw7TbXy2RmN4d"
ANTHROPIC = "sk-" + "ant-api03-" + "Qm7xVb2Lk9Rt4Wz8Np3Hs6Jd"
PLAIN = "q8Zt" + "R2vLm9XwK4sBn7Yc"
KEY_LINE = "b3Blbn" + "NzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtz"
DAY = 86400
SESSION = "0f8fad5b-d9cb-469f-a165-70867728950e"


def pem(newline):
    head, tail = "-----BEGIN " + "OPENSSH PRIVATE KEY-----", "-----END " + "OPENSSH PRIVATE KEY-----"
    return newline.join([head, KEY_LINE, KEY_LINE[::-1], tail])


@unittest.skipUnless(shutil.which("rg"), "needs ripgrep")
class ScrubCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()

    def write(self, path, text, age_days=0):
        target = self.home / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        stamp = time.time() - age_days * DAY
        os.utime(target, (stamp, stamp))
        return target

    def run_scrub(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.status = ss.main(["--home", str(self.home), *args])
        return out.getvalue()


class Redaction(ScrubCase):
    def test_dry_run_reports_and_changes_nothing(self):
        history = self.write(".zsh_history", f"glab login {GITLAB}\n")
        before = history.read_bytes()
        out = self.run_scrub()
        self.assertEqual(history.read_bytes(), before)
        self.assertIn("GitLab", out)
        self.assertNotIn(GITLAB, out)

    def test_apply_keeps_size_json_and_mtime(self):
        line = json.dumps({"text": f'first\n{GITLAB}\n"{ANTHROPIC}"'}) + "\n"
        path = self.write(f".claude/projects/p/{SESSION}.jsonl", line, age_days=2)
        before = path.stat()
        out = self.run_scrub("--apply")
        after = path.read_text()
        self.assertNotIn(GITLAB, after)
        self.assertNotIn(ANTHROPIC, after)
        self.assertIn("REDACTED", json.loads(after)["text"])
        self.assertEqual((path.stat().st_size, path.stat().st_mtime_ns), (before.st_size, before.st_mtime_ns))
        self.assertNotIn(GITLAB, out)
        self.assertEqual(self.status, 0)

    def test_append_by_a_live_session_survives(self):
        path = self.write(f".claude/projects/p/{SESSION}.jsonl", f"{GITLAB}\n")
        with path.open("a") as live:
            self.run_scrub("--apply")
            live.write("later\n")
        self.assertTrue(path.read_text().endswith("later\n"))
        self.assertNotIn(GITLAB, path.read_text())

    def test_private_key_body_goes_in_json_and_in_plain_text(self):
        inline = self.write(f".claude/projects/p/{SESSION}.jsonl", json.dumps({"t": pem("\n")}))
        plain = self.write(".claude/projects/p/x/tool-results/a.txt", pem("\n"))
        self.run_scrub("--apply")
        for path in (inline, plain):
            self.assertNotIn(KEY_LINE, path.read_text())
            self.assertIn("BEGIN", path.read_text())
        json.loads(inline.read_text())

    def test_code_after_a_key_header_is_left_alone(self):
        header = "-----BEGIN " + "PRIVATE KEY-----"
        code = (f'if "{header}" in text:\n    LoadSigningCertificate(internal/repository/keypair/store)\n'
                f"{header}\nKeyPairAggregateRepository projectionHandlerRegistration aggregateEventMapper\n")
        path = self.write(f".claude/projects/p/{SESSION}.jsonl", json.dumps({"t": code}))
        before = path.read_text()
        self.run_scrub("--apply")
        self.assertEqual(path.read_text(), before)

    def test_key_shown_with_line_numbers_goes_and_the_text_after_it_stays(self):
        lines = pem("\n").split("\n")[:3] + ["SomeIdentifierAfterATruncatedKey"]
        path = self.write(f".claude/projects/p/{SESSION}.jsonl",
                          json.dumps({"t": "\n".join(f"{n}\t{line}" for n, line in enumerate(lines, 1))}))
        self.run_scrub("--apply")
        self.assertNotIn(KEY_LINE, path.read_text())
        self.assertNotIn(KEY_LINE[::-1], path.read_text())
        self.assertIn("SomeIdentifierAfterATruncatedKey", path.read_text())

    def test_second_run_finds_nothing(self):
        self.write(".zsh_history", f"export API_TOKEN={PLAIN}\ncurl -H 'Authorization: Bearer {PLAIN}'\n")
        self.run_scrub("--apply")
        self.assertIn("No secrets found", self.run_scrub())

    def test_placeholders_and_references_are_left_alone(self):
        text = ("TOKEN=$GITLAB_TOKEN\nA_TOKEN=op://Employee/thing/credential\n"
                + "gl" + "pat-xxxxxxxxxxxxxxxxxxxx\nTOKEN=your-token-goes-here-please\n"
                + "postgres://postgres:postgres@localhost\n")
        path = self.write(".zsh_history", text)
        self.run_scrub("--apply")
        self.assertEqual(path.read_text(), text)


    def test_random_base64_is_not_a_token(self):
        noise = "Ab3+" + "hf" + "_" + "aB3dE" * 7 + "/AI" + "za" + "Zk3vQ9sLw7" * 4 + "+sk" + "Qm7xVb2Lk9" * 9
        path = self.write(".zsh_history", noise + "\n")
        self.run_scrub("--apply")
        self.assertEqual(path.read_text(), noise + "\n")

    def test_neighbouring_tokens_and_every_slack_form(self):
        bot, hook = "xo" + "xb-" + "8472951630-Zk3vQ9sLw7TbXy2R", "T0Q" + "8ZR2V/B0LM9XWK4/" + "Zk3vQ9sLw7TbXy2RmN4dPq8H"
        path = self.write(".zsh_history", f"{GITLAB} {ANTHROPIC} {bot} https://hooks.slack.com/services/{hook}\n")
        self.run_scrub("--apply")
        for value in (GITLAB, ANTHROPIC, bot, hook):
            self.assertNotIn(value, path.read_text())

    def test_private_key_counts_once_per_copy(self):
        self.write(".claude/projects/p/x/tool-results/a.txt", pem("\n"))
        self.assertRegex(self.run_scrub(), r"\| Private key \| 1 \(1 copy\)")


class CredentialFiles(ScrubCase):
    def test_words_dates_empty_and_sealed_values_are_not_secrets(self):
        self.write("projects/app/.env", "A_TOKEN=\nB_URL=q8ZtR2vLm9XwK4sBn7Yc\nC_SECRET=local-dev-secret-2024\n"
                   "E_SECRET=e2e_jumbox_klvpqd_wyfghz\nF_TOKEN=app.e2e_jumbox_klvpqd_wyfghz\nG_TOKEN=-my-dev-service-key-one-20240\n"
                   "D_SECRET=MasterkeyNeedsToHave32Characters\nTOKEN_DATE=2026-01-02T10:11:12.123Z\n")
        self.write("projects/app/sealed-secrets.yaml", f"kind: SealedSecret\napi_token: {PLAIN}\n")
        self.assertNotIn("project file", self.run_scrub())

    def test_file_tracked_by_git_says_so(self):
        self.write("projects/app/.env", f"API_TOKEN={PLAIN}\n")
        for command in (["init", "-q"], ["add", "-f", ".env"]):
            subprocess.run(["git", "-C", str(self.home / "projects/app"), *command], check=True)
        self.assertRegex(self.run_scrub(), r"~/projects/app/\.env`.*in git")

    def test_old_copies_share_one_row(self):
        for stamp in (1, 2, 3):
            self.write(f".claude/backups/.claude.json.backup.{stamp}", json.dumps({"api_token": PLAIN, "n": stamp}))
        self.assertEqual(self.run_scrub().count("backups"), 1)

    def test_credential_file_is_reported_not_changed(self):
        config = self.write(".config/tool/auth.json", json.dumps({"api_token": PLAIN}))
        out = self.run_scrub("--apply")
        self.assertIn(PLAIN, config.read_text())
        self.assertIn("~/.config/tool/auth.json", out)
        self.assertNotIn(PLAIN, out)

    def test_value_without_a_known_format_is_redacted_from_history(self):
        self.write(".config/tool/auth.json", json.dumps({"api_token": PLAIN}))
        history = self.write(".zsh_history", f"tool login {PLAIN}\n")
        self.run_scrub("--apply")
        self.assertNotIn(PLAIN, history.read_text())

    def test_denied_file_is_never_opened(self):
        self.write(".claude/settings.json", json.dumps({"permissions": {"deny": ["Read(**/.env.production)"]}}))
        self.write("projects/app/.env.production", f"API_TOKEN={PLAIN}\n")
        history = self.write(".zsh_history", f"tool login {PLAIN}\n")
        out = self.run_scrub("--apply")
        self.assertIn(PLAIN, history.read_text())
        self.assertNotIn(".env.production`", out)

    def test_env_file_in_a_project_is_reported(self):
        env = self.write("projects/app/.env", f"API_TOKEN={PLAIN}\n")
        self.assertIn("1 untracked project file", self.run_scrub("--apply"))
        self.assertIn(PLAIN, env.read_text())


    def test_login_a_tool_writes_itself_is_not_a_task(self):
        self.write(".config/twg/auth.conf", f"api_token={PLAIN}\n").chmod(0o600)
        out = self.run_scrub()
        self.assertIn("Can stay, because the tool itself writes its login there: twg.", out)
        self.assertNotIn("twg/auth.conf", out)


class Scratch(ScrubCase):
    def scratch(self, name, text, age_days=3):
        return self.write(f".claude/runtime/claude-1/p/{SESSION}/scratchpad/{name}", text, age_days)

    def test_old_loose_file_is_redacted_only_on_apply(self):
        self.write(".config/tool/auth.json", json.dumps({"api_token": PLAIN}))
        path = self.scratch("a.log", f"{GITLAB} {PLAIN}\n")
        out = self.run_scrub()
        self.assertIn("Would redact 1 agent scratch file", out)
        self.assertIn(GITLAB, path.read_text())
        self.assertIn("Redacted 1 agent scratch file", self.run_scrub("--apply"))
        self.assertNotIn(GITLAB, path.read_text())
        self.assertNotIn(PLAIN, path.read_text())
        self.assertNotIn("scratch file", self.run_scrub())

    def test_checkout_binary_shared_and_recent_files_are_left_alone(self):
        self.scratch("repo/.git/HEAD", "ref: refs/heads/main\n")
        shared = self.scratch("shared.txt", f"{GITLAB}\n")
        os.link(shared, self.home / "elsewhere.txt")
        kept = [shared, self.scratch("repo/src/a.ts", f"{GITLAB}\n"), self.scratch("a.bin", f"\0{GITLAB}\n"),
                self.scratch("now.txt", f"{GITLAB}\n", age_days=0)]
        out = self.run_scrub("--apply")
        for path in kept:
            self.assertIn(GITLAB, path.read_text())
        self.assertRegex(out, r"~/\.claude/runtime` \| 4 files")

    def test_value_seen_only_in_scratch_is_not_hunted_in_histories(self):
        self.write(".zsh_history", f"run {PLAIN}\n")
        self.scratch("fixture.env", f"API_TOKEN={PLAIN}\n")
        self.run_scrub("--apply")
        self.assertIn(PLAIN, (self.home / ".zsh_history").read_text())


class Deletion(ScrubCase):
    def test_old_claude_session_goes_and_memory_stays(self):
        old = self.write(f".claude/projects/p/{SESSION}.jsonl", "{}\n", age_days=40)
        nested = self.write(f".claude/projects/p/{SESSION}/subagents/agent-1.jsonl", "{}\n", age_days=40)
        memory = self.write(".claude/projects/p/memory/MEMORY.md", "x", age_days=400)
        self.run_scrub()
        self.assertTrue(old.exists())
        self.run_scrub("--apply")
        self.assertFalse(old.exists() or nested.exists() or nested.parent.parent.exists())
        self.assertTrue(memory.exists())

    def test_session_with_one_recent_file_stays(self):
        old = self.write(f".claude/projects/p/{SESSION}.jsonl", "{}\n", age_days=40)
        self.write(f".claude/projects/p/{SESSION}/subagents/agent-1.jsonl", "{}\n", age_days=1)
        self.run_scrub("--apply")
        self.assertTrue(old.exists())

    def test_codex_sessions_go_unless_active(self):
        old = self.write(".codex/sessions/2026/01/a.jsonl.zst", "x", age_days=2)
        active = self.write(".codex/sessions/2026/01/b.jsonl", f"{GITLAB}\n")
        self.run_scrub("--apply")
        self.assertFalse(old.exists())
        self.assertNotIn(GITLAB, active.read_text())


class Databases(ScrubCase):
    def make_db(self):
        path = self.home / ".local/share/opencode/opencode.db"
        path.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.executescript(
                "PRAGMA journal_mode=WAL; CREATE TABLE part(id TEXT PRIMARY KEY, data TEXT, raw BLOB) WITHOUT ROWID;"
                "CREATE TABLE credential(id TEXT PRIMARY KEY, value TEXT); CREATE TABLE fired(x);"
                "CREATE TRIGGER t AFTER UPDATE ON part BEGIN INSERT INTO fired VALUES(1); END;")
            db.execute("INSERT INTO part VALUES('1', ?, ?)", (f"token {GITLAB}", f"raw {GITLAB}".encode()))
            db.execute("INSERT INTO credential VALUES('1', ?)", (ANTHROPIC,))
            db.commit()
        return path

    def rows(self, path, sql):
        with contextlib.closing(sqlite3.connect(path)) as db:
            return db.execute(sql).fetchall()

    def test_closed_app_is_redacted_without_firing_triggers(self):
        path = self.make_db()
        self.run_scrub("--apply")
        (data, raw), = self.rows(path, "SELECT data, raw FROM part")
        self.assertIn("REDACTED", data)
        self.assertIsInstance(raw, bytes)
        self.assertNotIn(GITLAB.encode(), raw)
        self.assertEqual(self.rows(path, "SELECT * FROM fired"), [])
        self.assertEqual(self.rows(path, "SELECT value FROM credential"), [(ANTHROPIC,)])
        for file in path.parent.glob("opencode.db*"):
            self.assertNotIn(GITLAB.encode(), file.read_bytes())

    def test_open_app_is_left_alone_and_named(self):
        path = self.make_db()
        holder = subprocess.Popen(["tail", "-f", str(path)], stdout=subprocess.DEVNULL)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        while not ss.in_use(path):
            time.sleep(0.05)
        out = self.run_scrub("--apply")
        self.assertIn(GITLAB, self.rows(path, "SELECT data FROM part")[0][0])
        self.assertIn("close opencode", out.lower())


class CommandLines(ScrubCase):
    def test_no_child_process_gets_a_secret_in_its_arguments(self):
        self.write(".config/tool/auth.json", json.dumps({"api_token": PLAIN}))
        self.write(".zsh_history", f"{GITLAB} {PLAIN}\n")
        seen, popen = [], subprocess.Popen

        def spy(args, *rest, **kwargs):
            seen.append((" ".join(map(str, args)), str(kwargs.get("env"))))
            return popen(args, *rest, **kwargs)

        with mock.patch.object(subprocess, "Popen", side_effect=spy):
            self.run_scrub("--apply")
        self.assertTrue(seen)
        for command in seen:
            self.assertNotIn(GITLAB, "".join(command))
            self.assertNotIn(PLAIN, "".join(command))

    def test_details_file_holds_no_secret_and_is_private(self):
        self.write(".zsh_history", f"{GITLAB}\n")
        self.run_scrub()
        details = self.home / ".cache/scrub-secrets/last.json"
        self.assertNotIn(GITLAB, details.read_text())
        self.assertEqual(details.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
