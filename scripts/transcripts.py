"""Streaming reads of Claude Code transcripts, shared by the /tunesetup scripts.

A projects root holds `<project>/<session>.jsonl` for main sessions and
`<project>/<session>/subagents/agent-*.jsonl` for their subagents, with the agent type in
the sibling `.meta.json`. Transcripts run to gigabytes a week, so they are read line by line.
"""

import bisect
import glob
import json
import os
import re
import subprocess
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DEFAULT_ROOT = os.path.expanduser("~/.claude/projects")
SETUP_REPO = os.path.expanduser("~/llmfiles")
REFLOG_DATE_RE = re.compile(r"@\{([^}]+)\}")
REPO = Path(__file__).resolve().parent.parent
COMMAND_RE = re.compile(r"<command-name>/?([\w:-]+)</command-name>")
DISPATCH_MARKERS = ("You are a dispatched worker", "Dispatch ID", "Dispatch id")
# Text Claude Code or another agent puts in a user turn; a human message never starts with these.
NOT_HUMAN = ("<task-notification", "<system-reminder", "Another Claude session", "<agent-message",
             "──── From: ", "Base directory", "**Role:**", "<local-command", "Caveat",
             "This session is being continued", "<bash-", "[Request interrupted by user for tool use]",
             "<subagent sessionID=", "<system-update>", "The server restarted while you were working")
SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?(</system-reminder>|$)", re.S)
# OpenCode replays earlier history between these, one text block per message.
CHECKPOINT_OPEN, CHECKPOINT_CLOSE = "<conversation-checkpoint>", "</conversation-checkpoint>"
# OpenCode forwards a command's body as a user turn headed by its name.
FORWARDED_COMMAND_RE = re.compile(r"# /[\w:-]+[ \t]*\n[ \t]*\n")
# Prompts that start a session for a command without typing it, as (pattern, command).
IMPLIED_COMMANDS = [
    (re.compile(r"\s*Read `?" + re.escape("~/llmfiles/opencode/fullconduct.md")), "fullconduct"),
    # /locallensedreview runs `claude -p "/code-review high"`, which records the prompt as plain text.
    (re.compile(r"\s*/code-review\b"), "locallensedreview"),
]
ORCA_WORKER = "orca-worker"
AGENT_TOOLS = ("Agent", "Task")
# CLIs whose first word alone says too little, so a command is keyed by its subcommand too.
MULTIWORD = {"glab", "gh", "git", "npm", "pnpm", "npx", "yarn", "orca", "gcx", "twg", "aws", "docker", "dotnet",
             "kubectl", "playwright-cli", "cf", "uv", "python3", "bun", "make", "helm", "sp", "claude", "codex"}
SETUP_STATEMENT_RE = re.compile(r"""^(cd|source|export|set)\b|^\w+=(\$?\(.*\)|"[^"]*"|'[^']*')$|^(\w+=\S*\s*)+$""")
ENV_PREFIX_RE = re.compile(r"^(\w+=\S*\s+)+")
SUBCOMMAND_RE = re.compile(r"^[a-z][\w:.-]*$")
PROGRAM_RE = re.compile(r"^[\w.+][\w.+-]*$")

# Redaction runs in this order, so an anthropic key is gone before the openai pattern sees it.
# Separate patterns, each starting with a literal, because one alternation scans a hundred times slower.
SECRET_PATTERNS = [
    ("anthropic key", r"sk-ant-[A-Za-z0-9_-]{20,}"),
    ("openai key", r"sk-(?:(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{32,})"),
    ("github token", r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}"),
    ("gitlab token", r"glpat-[A-Za-z0-9_-]{20,}"),
    ("aws access key", r"AKIA[0-9A-Z]{16}"),
    ("slack token", r"xox[abprs]-[A-Za-z0-9-]{10,}"),
    ("google key", r"AIza[0-9A-Za-z_-]{35}"),
    ("jwt", r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    # A digit tells a token from prose such as "Bearer token-from-the-environment".
    ("bearer token", r"Bearer\s+(?=[A-Za-z0-9._~+/=-]*\d)[A-Za-z0-9._~+/=-]{20,}"),
    # Through the END line, or to the end of the text when the key was cut before it.
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?s:.*?-----END [A-Z ]*PRIVATE KEY-----|.*)"),
]
SECRET_RES = [(kind, re.compile(pattern)) for kind, pattern in SECRET_PATTERNS]
HOME = os.path.expanduser("~")
REDACTED_RE = re.compile(r"\[[a-z ]+ redacted\]")


def repo_commands():
    return {p.stem for p in (REPO / "commands").glob("*.md")}


def cutoff_for(days, now=None):
    return (now or time.time()) - days * 86400


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def tool_result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def redact(text):
    """Text with every secret replaced by its kind, and the home directory shortened to ~."""
    text = (text or "").replace(HOME, "~")
    for kind, pattern in SECRET_RES:
        text = pattern.sub(f"[{kind} redacted]", text)
    return text


def records(path):
    with open(path, "rb") as fh:
        for raw in fh:
            try:
                yield json.loads(raw)
            except ValueError:
                continue


def transcript_files(root, cutoff):
    """Main and subagent transcripts touched since the cutoff, as (path, kind)."""
    for path in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        if os.path.getmtime(path) < cutoff:
            continue
        depth = len(os.path.relpath(path, root).split(os.sep))
        yield path, "main" if depth == 2 else "sub"


def session_of(path, root):
    """(project directory, session id) of a main or subagent transcript."""
    project, session = os.path.relpath(path, root).split(os.sep)[:2]
    return project, session.removesuffix(".jsonl")


def main_path_of(sub_path, root):
    project, session = session_of(sub_path, root)
    return os.path.join(root, project, session + ".jsonl")


def subagent_paths(root, project, session):
    return sorted(glob.glob(os.path.join(root, project, session, "subagents", "agent-*.jsonl")))


def subagent_meta(sub_path):
    try:
        with open(sub_path.removesuffix(".jsonl") + ".meta.json") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def subagent_type(sub_path, meta):
    if meta.get("agentType"):
        return meta["agentType"]
    return "workflow-agent" if f"{os.sep}workflows{os.sep}" in sub_path else "unknown"


def project_label(project_dir):
    """Project directory name without the encoded home prefix, so output holds no user name."""
    home = "-" + os.path.expanduser("~").strip("/").replace("/", "-").replace(".", "-") + "-"
    return project_dir[len(home):] if project_dir.startswith(home) else project_dir


def bash_head(cmd):
    """The program a shell command runs, plus its subcommand for MULTIWORD CLIs.

    Setup statements (cd, source, export, assignments) are skipped, so one-off values and
    paths never become part of the key."""
    statements = [s.strip() for s in re.split(r"&&|;|\n", cmd) if s.strip()]
    rest = [s for s in statements if not SETUP_STATEMENT_RE.match(s)]
    words = ENV_PREFIX_RE.sub("", rest[0]).split() if rest else []
    if not words:
        return "(setup only)" if statements else "(empty)"
    head = os.path.basename(words[0])
    if not PROGRAM_RE.match(head):
        return "(unparsed)"
    if head == "agent-browser":
        action = words[3:4] if words[1:2] == ["--session"] else words[1:2]
        return f"{head} {action[0]}" if action and SUBCOMMAND_RE.match(action[0]) else head
    if head in MULTIWORD:
        return " ".join([head] + [w for w in words[1:3] if SUBCOMMAND_RE.match(w)][:2])
    return head


def commands_in(record, known):
    """Command names a record invokes: a typed slash command or a Skill call naming one."""
    message = record.get("message") or {}
    content = message.get("content")
    if record.get("type") == "user" and not record.get("isMeta"):
        return [n.split(":")[-1] for n in COMMAND_RE.findall(text_of(content)) if n.split(":")[-1] in known]
    if record.get("type") == "assistant" and isinstance(content, list):
        return [
            b["input"]["skill"]
            for b in content
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Skill"
            and isinstance(b.get("input"), dict) and b["input"].get("skill") in known
        ]
    return []


def is_dispatched(text):
    return any(m in text[:2000] for m in DISPATCH_MARKERS)


def implied_command(first_prompt):
    """The command a session ran without a slash command or Skill call, from its first prompt."""
    for pattern, command in IMPLIED_COMMANDS:
        if pattern.match(first_prompt or ""):
            return command
    return None


def primary_command(commands, first_prompt, dispatched):
    """The command a session belongs to, tagged when an Orca coordinator dispatched it."""
    primary = commands[0] if commands else implied_command(first_prompt)
    if primary is None:
        return ORCA_WORKER if dispatched else "(none)"
    return primary + ("[fleet-worker]" if dispatched else "")


def human_text(record):
    """What a person typed in a user turn, or "" for a turn no person wrote.

    Tool results, meta turns, compaction summaries, injected skill bodies, notifications and
    system reminders attached to the turn are left out."""
    if record.get("type") != "user" or record.get("isMeta") or record.get("isCompactSummary"):
        return ""
    content = (record.get("message") or {}).get("content")
    blocks = [content] if isinstance(content, str) else [
        b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
    kept = [b for b in (SYSTEM_REMINDER_RE.sub("", b).strip() for b in outside_checkpoints(blocks))
            if b and not b.startswith(NOT_HUMAN) and not FORWARDED_COMMAND_RE.match(b)]
    return "\n".join(kept)


def outside_checkpoints(blocks):
    inside = False
    for b in blocks:
        if b.lstrip().startswith(CHECKPOINT_OPEN):
            inside = True
        if not inside:
            yield b
        elif CHECKPOINT_CLOSE in b:
            inside = False
            yield b.split(CHECKPOINT_CLOSE, 1)[1]


class SessionHead:
    """How a session began, read from every record of its file, so a session resumed into the
    period keeps its command: when it started, the commands it ran, what a person first typed, and
    whether an Orca coordinator dispatched it."""

    def __init__(self, known=frozenset()):
        self.known, self.commands, self.first_prompt, self.dispatched = known, [], None, False
        self.start = None

    def feed(self, record):
        if self.start is None:
            self.start = parse_ts(record.get("timestamp"))
        self.commands += commands_in(record, self.known)
        if record.get("type") == "user":
            self.dispatched = self.dispatched or is_dispatched(text_of((record.get("message") or {}).get("content")))
            self.first_prompt = self.first_prompt or human_text(record) or None

    def command(self):
        return primary_command(self.commands, self.first_prompt, self.dispatched)


class SetupRevs:
    """Which commit main of the installed setup repo pointed at over time, so each session can
    name the setup it started on. Shas are full, for ancestry checks."""

    def __init__(self, repo=SETUP_REPO, branch="main"):
        self.repo, self.branch = repo, branch
        self.timeline = self._timeline()
        self._times = [ts for ts, _ in self.timeline]
        self._mainline = self._identities(branch)
        self._by_identity = defaultdict(list)
        for sha, identity in self._mainline.items():
            self._by_identity[identity].append(sha)
        self._descendants, self._histories = {}, {}

    def _git(self, *args):
        result = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True)
        return result.stdout if result.returncode == 0 else ""

    def _timeline(self):
        moves = []
        reflog = self._git("reflog", "show", "--date=iso-strict", "--format=%H %gd", f"refs/heads/{self.branch}")
        for line in reversed(reflog.splitlines()):
            sha, _, selector = line.partition(" ")
            m = REFLOG_DATE_RE.search(selector)
            if m and parse_ts(m.group(1)) is not None:
                moves.append((parse_ts(m.group(1)), sha))
        oldest = min((ts for ts, _ in moves), default=float("inf"))
        # Before the reflog starts, a commit's date stands in for when main reached it.
        for line in reversed(self._git("log", "--first-parent", self.branch, "--format=%H %cI").splitlines()):
            sha, _, stamp = line.partition(" ")
            ts = parse_ts(stamp)
            if ts is not None and ts < oldest:
                moves.append((ts, sha))
        # Moves in the same second keep the order git recorded them in, not sha order.
        return sorted(moves, key=lambda m: m[0])

    def _identities(self, *args):
        """Each listed commit's author time and subject, which a history rewrite leaves alone."""
        lines = self._git("log", "--format=%H%x1f%at %s", *args).splitlines()
        return dict(line.split("\x1f", 1) for line in lines)

    def at(self, ts):
        """The commit main pointed at at that moment, or None before its history."""
        if ts is None:
            return None
        i = bisect.bisect_right(self._times, ts) - 1
        return self.timeline[i][1] if i >= 0 else None

    def resolve(self, ref):
        """The full sha on main of a commit ref. A sha a rewrite took off main gives the commit that
        replaced it. None when main holds no single match, or for anything else, such as a settings key."""
        sha = self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").strip()
        if not sha or sha in self._mainline:
            return sha or None
        matches = self._by_identity.get(self._identities("-1", sha).get(sha), [])
        return matches[0] if len(matches) == 1 else None

    def contains(self, rev, commit):
        """Whether rev has commit in its history. A rev from before a rewrite of main holds a commit
        when it holds the one that commit replaced."""
        if rev in self._mainline:
            if commit not in self._descendants:
                path = self._git("rev-list", "--ancestry-path", f"{commit}..{self.branch}").split()
                self._descendants[commit] = set(path) | ({commit} if commit in self._mainline else set())
            return rev in self._descendants[commit]
        if rev not in self._histories:
            history = self._identities(rev)
            self._histories[rev] = set(history) | set(history.values())
        return commit in self._histories[rev] or self._mainline.get(commit) in self._histories[rev]

    def first_containing(self, commits):
        """When main first held all the commits, or None if it never did."""
        return next((ts for ts, sha in self.timeline if all(self.contains(sha, c) for c in commits)), None)
