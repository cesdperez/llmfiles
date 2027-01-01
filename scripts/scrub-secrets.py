#!/usr/bin/env python3
"""Find plaintext credentials on this Mac, redact them from histories, agent transcripts, scratch files and
agent databases, and list the credential files whose owner should move them to a secret store.

Usage: scrub-secrets.py [--apply] [--keep-days 30]

Prints Markdown tables with places, kinds and counts, never a value. Without --apply it changes
nothing. Details go to ~/.cache/scrub-secrets/last.json. Exits 1 when a copy it should have
redacted is still there.

A value reaches a child process only through a pipe, because endpoint monitoring and `ps` record
arguments and environments. Keep it that way: no value in a command, a variable or a temp file.
"""

import argparse
import base64
import collections
import contextlib
import dataclasses
import fnmatch
import itertools
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

DAY_S = 86400
MAX_WORKERS = 4
CODEX_ACTIVE_S = DAY_S
MAX_CREDENTIAL_FILE_BYTES = 2_000_000
SESSION_ID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")

# (kind, pattern). ripgrep and Python both compile these, so no lookaround. A group marks the value
# when the pattern holds more than the value. The first pattern that matches names the kind.
TOKEN_RULES = [
    ("Anthropic", r"sk-ant-[\w-]{20,}"),
    ("OpenRouter", r"sk-or-(?:v1-)?[A-Za-z0-9]{32,}"),
    ("OpenAI", r"sk-(?:proj|svcacct|admin)-[\w-]{20,}"),
    ("GitLab", r"gl(?:pat|oas|rt|dt|cbt|ptt|ft|soat|agent|imt)-[\w.-]{20,}"),
    ("GitHub", r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}"),
    ("Atlassian", r"AT[AC]TT3[\w=-]{60,}"),
    ("AWS access key ID", r"AKIA[A-Z2-7]{16}"),
    ("Cloudflare", r"cf(?:k|ut|at)_[A-Za-z0-9]{40,}"),
    ("Grafana", r"glsa_[A-Za-z0-9]{32}_[a-fA-F0-9]{8}|glc_[A-Za-z0-9+/]{32,}=*"),
    ("LaunchDarkly", r"(?:api|sdk)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
    ("1Password service account", r"ops_eyJ[\w-]{100,}"),
    ("PostHog", r"ph[xsa]_[A-Za-z0-9]{40,}"),
    ("npm", r"npm_[A-Za-z0-9]{36}"),
    ("Slack", r"xox[abeoprs]-[\w-]{20,}|xapp-[\w-]{20,}"),
    ("Slack", r"(?:https://)?hooks\.slack\.com/services/T\w+/B\w+/\w{20,}"),
    ("Stripe", r"[sr]k_(?:live|test)_[A-Za-z0-9]{20,}|whsec_[A-Za-z0-9+/=]{30,}"),
    ("Google", r"AIza[\w-]{35}|GOCSPX-[\w-]{28}|ya29\.[\w-]{40,}"),
    ("Supabase", r"sbp_[a-f0-9]{40}|sb_secret_[\w-]{20,}"),
    ("SonarQube", r"sq[upa]_[a-f0-9]{40}"),
    ("Databricks", r"dapi[a-f0-9]{32}"),
    ("Figma", r"figd_[\w-]{40,}"),
    ("Linear", r"lin_api_[A-Za-z0-9]{40}"),
    ("Hugging Face", r"hf_[A-Za-z0-9]{34}"),
    ("Docker Hub", r"dckr_pat_[\w-]{27}"),
    ("Sentry", r"sntry[su]_[\w+/=-]{40,}"),
    ("Telegram bot", r"(?:bot)?[0-9]{8,10}:AA[\w-]{33}"),
    ("Terraform Cloud", r"[A-Za-z0-9]{14}\.atlasv1\.[\w-]{60,}"),
    ("Azure key", r"(?:Account|SharedAccess)Key=[A-Za-z0-9+/]{40,}"),
    ("JWT", r"eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
    ("OpenAI", r"sk-[A-Za-z0-9]{32,}"),
    ("Sanity", r"sk[A-Za-z0-9]{80,}"),
]
# Without a boundary on both sides, random base64 (images, encrypted text) matches the short prefixes.
BOUNDARY = r"(?:^|[^A-Za-z0-9_+/-]|\\[nrt])"
TOKEN_RULES = [(kind, rf"{BOUNDARY}({p})\b") for kind, p in TOKEN_RULES]
Q = r"""["'\\]*"""
EQ = rf"{Q}[ \t]*[=:][ \t]*{Q}"
# The text around the value is the only evidence here, so the value also has to look random.
CONTEXT_RULES = [
    ("AWS secret key", rf"(?i)(?:aws_secret_access_key|SecretAccessKey){EQ}([a-z0-9/+]{{40}})"),
    ("AWS session token", rf"(?i)(?:aws_session_token|SessionToken){EQ}([a-z0-9/+=]{{100,}})"),
    ("GitLab", rf"(?i)PRIVATE-TOKEN{EQ}([\w.-]{{20,}})"),
    ("Authorization header", r"(?i)(?:bearer|authorization:\s*basic)\s+([\w.~+/-]{20,}=*)"),
    ("Password in a URL", r"""://[^\s:/@"'\\]{1,80}:([^\s:/@"'\\]{12,})@"""),
    ("Secret variable",
     rf"[A-Z][A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|API_?KEY|_PAT){EQ}([\w.~+/-]{{20,}}=*)"),
]
KEY_KIND = "Private key"
KEY_HEADER = r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
# What sits between two lines of a key: line breaks, string quotes, or the line numbers of a file listing.
KEY_GAP = rb"(?:[\s\\\"',]|\xe2\x86\x92|(?<![A-Za-z0-9+/=])[0-9]{1,5}(?=\s|\xe2\x86\x92))*"
KEY_BLOCK = re.compile(KEY_HEADER.encode() + KEY_GAP + rb"(?:[A-Za-z-]+: \S+\s+)*((?:" + KEY_GAP
                       + rb"[A-Za-z0-9+/=]{16,})+)")
KEY_RUN = re.compile(rb"[A-Za-z0-9+/=]{16,}")
KNOWN_KINDS = {kind for kind, _ in TOKEN_RULES + CONTEXT_RULES} | {KEY_KIND, "JWT, expired", "JWT, not expired"}
COMPILED = [(kind, re.compile(p.encode()), False) for kind, p in TOKEN_RULES] \
    + [(kind, re.compile(p.encode()), True) for kind, p in CONTEXT_RULES]

NAMED_SECRET = re.compile(
    rb"""(?im)["']?([\w.:/-]*(?:token|secret|passw(?:or)?d|api[_-]?key|credential|private[_-]?key|_auth)\w*)["']?"""
    rb"""[ \t]*[:=][ \t]*["']?([^\s"'#,;]{16,})""")
NOT_A_SECRET_NAME = re.compile(rb"(?i)(ur[il]|type|expir\w*|id|ids|name|path|file|endpoint|_at|helper|ref|date|scopes?)$")
PLACEHOLDER = re.compile(
    rb"(?i)redacted|example|placeholder|changeme|dummy|your[_-]|xxxx|\*\*\*|0000000|1234567|abcdef|fake|\.\.\.|-test-token")
NOT_A_VALUE = re.compile(rb"^(?:[$%<{(/.~]|op:|aws-sm:|https?:|[A-Za-z_]+\.[A-Za-z_]+(?:\.|\b[^-]))")
WORD = re.compile(rb"[A-Z]?[a-z]{2,}")
TIMESTAMP = re.compile(rb"^[0-9]{4}-[0-9]{2}-[0-9]{2}T")
SAFE_LITERAL = re.compile(rb"^[!#-\[\]-~]{12,}$")
ESCAPED_SPACE = re.compile(rb"\\[nrt]")


@dataclasses.dataclass(frozen=True)
class Secret:
    kind: str
    group: bytes  # the lines of one private key are several literals of one secret


@dataclasses.dataclass
class CredentialFile:
    path: Path
    kinds: tuple
    literals: frozenset
    advice: str
    tracked: bool = False


@dataclasses.dataclass(frozen=True)
class Copies:
    value: bytes
    count: int
    place: str
    action: str
    path: Path


# Recognising a value

def entropy(value):
    counts = collections.Counter(value)
    return -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())


def made_of_words(value):
    """local-dev-secret-2024, e2e_client_secret_name or MasterkeyNeedsToHave32Characters, but not a
    lowercase key with digits in it."""
    parts = [part for part in re.split(rb"[._-]", value) if part]
    plain = [part for part in parts if re.fullmatch(rb"[a-z]+|[A-Z]+|[0-9]+", part)]
    if len(parts) >= 3 and len(plain) >= len(parts) - 1:
        return True
    letters = sum(map(len, WORD.findall(value)))
    digits = len(re.findall(rb"[0-9]", value))
    return letters + digits >= 0.8 * len(value) and letters >= 0.6 * len(value) \
        and re.search(rb"[A-Z_.-]", value) and not re.search(rb"[a-z][0-9]+[a-z]", value)


def looks_random(value):
    return (not PLACEHOLDER.search(value) and not NOT_A_VALUE.match(value) and entropy(value) >= 3.3
            and not made_of_words(value) and not TIMESTAMP.match(value)
            and re.search(rb"[0-9]", value) and re.search(rb"[A-Za-z]", value))


def jwt_kind(value):
    with contextlib.suppress(ValueError, AttributeError):
        payload = value.split(b".")[1]
        expiry = json.loads(base64.urlsafe_b64decode(payload + b"=" * (-len(payload) % 4))).get("exp")
        if expiry and expiry < time.time():
            return "JWT, expired"
    return "JWT, not expired"


def add_literal(found, value, kind, group=None):
    if SAFE_LITERAL.match(value) and not PLACEHOLDER.search(value):
        found.setdefault(value, Secret(kind, group or value))


def add_private_keys(found, text):
    # Inside JSON the line break is a backslash and an n, and that n must not become part of a value.
    for block in KEY_BLOCK.finditer(ESCAPED_SPACE.sub(b"  ", text)):
        lines = key_lines(KEY_RUN.findall(block.group(1)))
        for line in lines:
            add_literal(found, line, KEY_KIND, group=lines[-1])


def key_lines(runs):
    """The lines of one key: all as long as the first, then a shorter last one. Code that only
    names the header is followed by identifiers and paths, which must stay."""
    first = runs[0]
    if len(first) < 40 or len(set(first)) < 20 or not re.search(rb"[0-9]", first):
        return []
    full = list(itertools.takewhile(lambda run: len(run) == len(first), runs))
    last = [run for run in runs[len(full):len(full) + 1] if len(run) < len(first) and re.search(rb"[0-9+=]", run)]
    return full + last


def add_matches(found, text):
    text = ESCAPED_SPACE.sub(b"\n", text)
    taken = []
    for kind, pattern, needs_random in COMPILED:
        for match in pattern.finditer(text):
            index = match.lastindex or 0
            value, span = match.group(index), match.span(index)
            if any(span[0] < end and start < span[1] for start, end in taken):
                continue
            if entropy(value) < 2.8 or (needs_random and not looks_random(value)):
                continue
            taken.append(span)
            add_literal(found, value, jwt_kind(value) if kind == "JWT" else kind)


# Running ripgrep

def feed(fd, chunks, errors):
    try:
        with os.fdopen(fd, "wb") as pipe:
            for chunk in chunks:
                pipe.write(chunk)
    except BrokenPipeError:
        pass
    except Exception as error:
        errors.append(error)


def ripgrep(options, patterns, targets, deny=(), stdin=None):
    """Yield (path, match) as bytes. Patterns and text go through pipes, never through arguments."""
    read_fd, write_fd = os.pipe()
    globs = [arg for pattern in deny for arg in ("-g", "!" + pattern)]
    command = ["rg", "--no-config", "--no-messages", "--no-unicode", "-a", "-o", "-H", "--null", "--no-line-number",
               "--no-heading", "--color=never", "--hidden", "--no-ignore", *globs, *options,
               "-f", f"/dev/fd/{read_fd}", "--", *map(str, targets)]
    process = subprocess.Popen(command, pass_fds=[read_fd], stdout=subprocess.PIPE,
                               stdin=subprocess.PIPE if stdin else subprocess.DEVNULL)
    os.close(read_fd)
    errors = []
    writers = [threading.Thread(target=feed, args=(write_fd, [b"\n".join(patterns) + b"\n"], errors))]
    if stdin:
        writers.append(threading.Thread(target=feed, args=(os.dup(process.stdin.fileno()), stdin, errors)))
        process.stdin.close()
    for writer in writers:
        writer.start()
    for line in process.stdout:
        path, _, match = line.rstrip(b"\n").partition(b"\0")
        yield path, match
    process.stdout.close()
    process.wait()
    for writer in writers:
        writer.join()
    if errors:
        raise errors[0]


def rule_patterns():
    return [pattern.encode() for _, pattern in TOKEN_RULES + CONTEXT_RULES] + [KEY_HEADER.encode()]


def merged(parts):
    """The first part that knows a value names it."""
    found = {}
    for part in parts:
        for value, secret in part.items():
            found.setdefault(value, secret)
    return found


def discover(targets, deny, options=()):
    """Every value the rules find under the targets, and {path: values}."""
    if not targets:
        return {}, {}
    found = {}
    paths, with_keys, seen = collections.defaultdict(set), set(), {}
    for path, match in ripgrep(options, rule_patterns(), targets, deny):
        if match.startswith(b"-----BEGIN"):
            with_keys.add(path)
            continue
        if match not in seen:
            seen[match] = {}
            add_matches(seen[match], match)
        found.update({v: s for v, s in seen[match].items() if v not in found})
        paths[path].update(seen[match])
    for path in with_keys:
        keys = {}
        with contextlib.suppress(OSError):
            add_private_keys(keys, Path(os.fsdecode(path)).read_bytes())
        found.update({v: s for v, s in keys.items() if v not in found})
        paths[path].update(keys)
    return found, {Path(os.fsdecode(path)): values for path, values in paths.items() if values}


def longest_first(found):
    # A value can be the start of a longer one, and the first alternative wins.
    return sorted(found, key=lambda value: (-len(value), value))


def locate(found, targets, deny, options=()):
    """{path: Counter(value)} for every copy of a known value under the targets."""
    copies = collections.defaultdict(collections.Counter)
    if found and targets:
        for path, value in ripgrep(["-F", *options], longest_first(found), targets, deny):
            copies[Path(os.fsdecode(path))][value] += 1
    return copies


# Places

HISTORY_PLACES = [
    ("Shell history", [
        ".zsh_history", ".zsh_sessions", ".bash_history", ".bash_sessions", ".sh_history", ".history", ".csh_history",
        ".tcsh_history", ".local/share/fish/fish_history", ".local/share/powershell/PSReadLine"]),
    ("REPL and editor history", [
        ".python_history", ".node_repl_history", ".psql_history", ".mysql_history", ".sqlite_history",
        ".rediscli_history", ".mongosh", ".lesshst", ".local/state/lesshst", ".viminfo", ".tig_history", ".irb_history",
        "Library/Application Support/Code/User/History"]),
    ("Claude Code", [
        ".claude/history.jsonl", ".claude/projects", ".claude/file-history", ".claude/paste-cache",
        ".claude/shell-snapshots", ".claude/archived-jobs", ".claude/debug", ".claude/telemetry", ".claude/plans",
        ".claude/rm-guard", ".claude/sessions", ".claude/cache"]),
    ("Codex", [
        ".codex/history.jsonl", ".codex/sessions", ".codex/archived_sessions", ".codex/log",
        ".codex/shell_snapshots", ".codex/session_index.jsonl"]),
    ("opencode", [".local/share/opencode/log", ".local/share/opencode/shell", ".local/share/opencode/tool-output"]),
    ("Orca", ["Library/Application Support/orca/" + name for name in (
        "logs", "agent-session-attachments", "chat-scratch", "acp-listing-sessions")]),
    ("Logs", ["Library/Logs", ".npm/_logs", ".local/state/gh", ".local/state/gcx"]),
]
# (label, program, globs)
DATABASES = [
    ("opencode", "opencode", [".local/share/opencode/opencode.db"]),
    ("Codex", "codex", [".codex/*.sqlite", ".codex/sqlite/*.db"]),
    ("Orca", "Orca", ["Library/Application Support/orca/agent-session-domain.db"]),
]
# An app's own live logins: redacting them signs the user out.
LOGIN_TABLE = re.compile(r"(?i)account|credential|env_secret|auth")

LOGIN_FILES = [
    ".aws/credentials", ".aws/config*", ".kube/config", ".docker/config.json", ".npmrc", ".yarnrc.yml", ".pypirc",
    ".netrc", ".git-credentials", ".gitconfig", ".zshrc", ".zprofile", ".zshenv", ".zlogin", ".bashrc",
    ".bash_profile", ".profile", ".claude.json", ".claude/settings*", ".claude/backups/*", ".codex/auth.json",
    ".codex/config.toml*", ".nuget/NuGet/NuGet.Config", ".microsoft/usersecrets/*/secrets.json", ".ssh/*",
    ".terraform.d/credentials.tfrc.json", ".local/share/opencode/auth.json",
    "Library/Application Support/glab-cli/*", "Library/Application Support/Code/User/settings.json",
]
CONFIG_SKIP = ["node_modules", "extensions", "node-compile-cache", "skills", "completions", "plugins"]
PROJECT_ROOTS = ["projects", "orca/workspaces", "llmfiles", "code", "src", "dev"]
PROJECT_FILES = [".env", ".env.*", ".envrc", ".mcp.json", "**/.git/config", "**/.claude/settings.local.json",
                 "*secrets.yaml", "*secrets.yml", "nuget.config", ".npmrc"]
NOTE_ROOTS = ["obsidian", "Desktop", "Documents", "Downloads"]
SCRATCH_ROOT = ".claude/runtime"
SCRATCH_OPTIONS = ["--max-filesize", "20M", "-g", "!node_modules", "-g", "!.git"]
SCRATCH_ACTIVE_S = DAY_S

STORE = "Move it to 1Password"
KEYCHAIN = "Personal: Mac Keychain. Work: 1Password"
OWN_LOGIN = "Leave it"
FILE_ADVICE = [
    ("*/.aws/*", "Use SSO instead of static keys. Temporary keys can stay"),
    ("*/.docker/config.json", 'Set `"credsStore": "osxkeychain"`, then log in again'),
    ("*/.codex/auth.json", 'Set `cli_auth_credentials_store = "keyring"` in Codex, then log in again'),
    ("*/glab-cli/*", "`glab auth login` with the keyring"),
    ("*/.config/gh/*", "`gh auth login` keeps it in the Keychain"),
    ("*/.ssh/*", "Add a passphrase: `ssh-keygen -p -f <file>`"),
    ("*/backups/*", "Old copy: delete it"),
    ("*.bak*", "Old copy: delete it"),
    *((f"*/{name}*", OWN_LOGIN) for name in (
        ".config/twg/", ".config/gcx/", ".config/elevate-access/", ".config/opencode/service.json",
        ".config/superProductivity/")),
    *((f"*/{root}/*", "Your own file: remove the value or delete the file") for root in NOTE_ROOTS),
    ("*/.git/config", "Remove the token from the remote URL"),
    ("*/.claude/runtime*", "Left alone: in a git checkout, binary, hard-linked or changed in the last day"),
    ("*/.npmrc", "1Password, through an `op run` wrapper"),
    ("*/.env*", "1Password. Local dev values can stay"),
    ("*/usersecrets/*", "1Password. Local dev values can stay"),
]
REVOKE = {
    "Anthropic": "console.anthropic.com, API keys", "OpenRouter": "openrouter.ai, Keys", "OpenAI": "platform.openai.com",
    "GitLab": "GitLab, Access tokens", "GitHub": "GitHub, Developer settings", "Atlassian": "id.atlassian.com, API tokens",
    "AWS access key ID": "IAM, unless already gone", "AWS secret key": "IAM, unless temporary",
    "Cloudflare": "Cloudflare, API Tokens", "LaunchDarkly": "LaunchDarkly, Authorization", KEY_KIND: "replace the key pair",
}
# action: (label after --apply, label in a dry run)
ACTIONS = {"redact": ("redacted", "redact"), "delete": ("deleted", "delete"),
           "wait": ("wait (app is open)",) * 2, "fail": ("failed",) * 2}
NO_REVOKE = {"JWT, expired": "None, expired", "AWS session token": "None, expires by itself"}


def deny_globs(home):
    """The user's Read deny rules as ripgrep globs: a script must not open what the agent may not."""
    globs = []
    for name in ("settings.json", "settings.local.json"):
        with contextlib.suppress(OSError, ValueError):
            settings = json.loads((home / ".claude" / name).read_text())
            for rule in settings.get("permissions", {}).get("deny", []):
                if match := re.fullmatch(r"Read\((.+)\)", rule):
                    pattern = re.sub(r"^\./", "**/", match.group(1))
                    globs.append(re.sub(r"^(~|//)", lambda m: str(home) if m.group() == "~" else "/", pattern))
    return globs


def denied(path, globs):
    return any(fnmatch.fnmatch(str(path), glob.replace("**", "*")) for glob in globs)


def existing(home, names):
    return [home / name for name in names if (home / name).exists()]


def place_of(path, home):
    for label, names in HISTORY_PLACES:
        if any(path.is_relative_to(home / name) for name in names):
            return label
    return "Other"


# Credential files

def login_paths(home, deny):
    paths = [p for name in LOGIN_FILES for p in home.glob(name)]
    for folder, subfolders, names in os.walk(home / ".config"):
        subfolders[:] = [s for s in subfolders if s not in CONFIG_SKIP]
        paths += [Path(folder, name) for name in names]
    roots = existing(home, PROJECT_ROOTS)
    if roots:
        globs = [arg for name in PROJECT_FILES for arg in ("-g", name)]
        listing = subprocess.run(
            ["rg", "--no-config", "--no-messages", "--files", "--hidden", "--no-ignore", "--null", *globs,
             "-g", "!node_modules", *map(str, roots)], stdout=subprocess.PIPE, check=False).stdout
        paths += [Path(os.fsdecode(p)) for p in listing.split(b"\0") if p]
    return [p for p in dict.fromkeys(paths) if p.is_file() and not denied(p, deny)]


def has_passphrase(text):
    body = b"".join(text.split(b"-----")[2].split()) if text.count(b"-----") >= 4 else b""
    with contextlib.suppress(ValueError):
        raw = base64.b64decode(body)
        if raw.startswith(b"openssh-key-v1\0"):
            return raw[19:23] != b"none"
    return b"ENCRYPTED" in text


def secrets_in_login_file(path):
    with contextlib.suppress(OSError):
        if path.stat().st_size > MAX_CREDENTIAL_FILE_BYTES:
            return {}
        text = path.read_bytes()
        found = {}
        if b"SealedSecret" in text:
            return found
        if not (path.parent.name == ".ssh" and has_passphrase(text)):
            add_private_keys(found, text)
        add_matches(found, text)
        for name, value in NAMED_SECRET.findall(text):
            if not NOT_A_SECRET_NAME.search(name) and looks_random(value) and not any(value in v for v in found):
                add_literal(found, value, name.decode(errors="replace").strip("/:.-"))
        word = text.strip()
        if not found and re.search(r"(?i)key|token|secret", path.name) and looks_random(word):
            add_literal(found, word, path.name)
        return found
    return {}


def advice_for(path):
    advice = next((text for glob, text in FILE_ADVICE if fnmatch.fnmatch(str(path), glob)), None)
    if advice is None:
        advice = STORE if "/projects/" in str(path) else KEYCHAIN
    readable = not str(path).endswith("/.git/config") and path.is_file() and path.stat().st_mode & 0o077
    return advice + (". `chmod 600`" if readable else "")


def credential_file(path, found, secrets):
    tracked = path.name != "config" and in_git(path)
    advice = "Value is in git: revoke it, then remove it" if tracked else advice_for(path)
    return CredentialFile(path, tuple(sorted({secrets[v].kind for v in found})), frozenset(found), advice, tracked)


def in_git(path):
    return subprocess.run(["git", "-C", str(path.parent), "ls-files", "--error-unmatch", "--", path.name],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0


def scan_login_files(home, deny):
    found, files = {}, []
    for path in login_paths(home, deny):
        values = secrets_in_login_file(path)
        if values:
            found = merged([found, values])
            files.append(credential_file(path, values, found))
    return found, files


def scan_notes(home, deny):
    """Notes and downloads: reported, never edited, because the user wrote them."""
    options = ["--max-filesize", "5M", "-g", "!node_modules", "-g", "!.git"]
    found, paths = discover(existing(home, NOTE_ROOTS), deny, options)
    return found, [credential_file(path, values, found) for path, values in paths.items()]


# Deleting

def files_in(entries):
    return [f for e in entries for f in ([e] if e.is_file() else e.rglob("*")) if f.is_file()]


def newest_mtime(files):
    return max((f.stat().st_mtime for f in files), default=0)


def old_claude_sessions(home, keep_days):
    """Files and folders of sessions with no recent file. Only names that are a session id count,
    because the same folders hold the agent's memory."""
    doomed = []
    for project in (home / ".claude/projects").glob("*"):
        sessions = collections.defaultdict(list)
        for entry in project.iterdir() if project.is_dir() else ():
            if SESSION_ID.match(entry.name.removesuffix(".jsonl")):
                sessions[entry.name.removesuffix(".jsonl")].append(entry)
        for entries in sessions.values():
            # A folder's own mtime also changes when something in it is deleted.
            if newest_mtime(files_in(entries)) < time.time() - keep_days * DAY_S:
                doomed.append(entries)
    return doomed


def closed_codex_sessions(home):
    files = [f for name in ("sessions", "archived_sessions") for f in (home / ".codex" / name).rglob("*.jsonl*")]
    # Codex compresses a session once it is closed.
    return [[f] for f in files if f.suffix == ".zst" or f.stat().st_mtime < time.time() - CODEX_ACTIVE_S]


def size_of(entries):
    return sum(f.stat().st_size for f in files_in(entries))


def delete(sessions):
    for entries in sessions:
        for entry in entries:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink(missing_ok=True)


# Redacting

def marker(kind, length):
    text = f"[REDACTED:{re.sub(r'[^A-Za-z0-9]+', '-', kind)}]".encode()
    return text.ljust(length, b"*") if len(text) <= length else b"*" * length


class Redactor:
    def __init__(self, found):
        self.found = found
        self.pattern = re.compile(b"|".join(map(re.escape, longest_first(found))))

    def text(self, value):
        return self.pattern.sub(lambda m: marker(self.found[m.group()].kind, len(m.group())), value)

    def dirty(self, value):
        return value is not None and self.pattern.search(value) is not None

    def file(self, path):
        """Overwrite in place with the same length. A rename would detach a session that still
        appends to the file, and a new mtime would reset its age."""
        with open(path, "r+b", buffering=0) as handle:
            before = os.fstat(handle.fileno())
            data = Path(path).read_bytes()
            for match in self.pattern.finditer(data):
                os.pwrite(handle.fileno(), marker(self.found[match.group()].kind, len(match.group())), match.start())
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


# Agent scratch files

def handle_scratch(found, home, deny, report):
    """Its values stay out of the search elsewhere, because most belong to test fixtures."""
    root = home / SCRATCH_ROOT
    targets = existing(home, [SCRATCH_ROOT])
    in_scratch, _ = discover(targets, deny, SCRATCH_OPTIONS)
    known = merged([found, in_scratch])
    copies = locate(known, targets, deny, SCRATCH_OPTIONS)
    redactable = [path for path in copies if is_disposable(path, root)]
    redactor = Redactor(known)
    for path in redactable:
        if report["applied"]:
            try:
                redactor.file(path)
            except OSError as error:
                report["notes"].append(f"Could not redact `{tilde(path, home)}`: {error.strerror}.")
                continue
        report["scratch"][path] = sorted({known[value].kind for value in copies[path]})
    if kept := len(copies) - len(redactable):
        report["files"].append(CredentialFile(root, (f"{kept} files",), frozenset(), advice_for(root)))


def is_disposable(path, root):
    """A checkout can hold unfinished work, a running agent can still need a recent file, and a
    hard link would carry the edit to a file outside the scratch folder."""
    with contextlib.suppress(OSError):
        stat = path.stat()
        return (stat.st_nlink == 1 and stat.st_mtime < time.time() - SCRATCH_ACTIVE_S
                and not in_checkout(path, root) and b"\0" not in path.read_bytes())
    return False


def in_checkout(path, root):
    return any((folder / ".git").exists() for folder in path.parents if folder.is_relative_to(root))


# Databases

def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def open_read_only(path):
    # A closed WAL database has no -shm file, and read-only mode cannot create one.
    mode = "mode=ro" if Path(f"{path}-wal").exists() else "immutable=1"
    return sqlite3.connect(f"{path.as_uri()}?{mode}", uri=True)


def text_columns(db):
    tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                        " AND sql NOT LIKE 'CREATE VIRTUAL%'").fetchall()
    for (table,) in tables:
        if not LOGIN_TABLE.search(table):
            columns = [name for _, name, kind, _, _, key, hidden in db.execute(f"PRAGMA table_xinfo({quoted(table)})")
                       if not key and not hidden and re.search(r"(?i)text|blob|json|char|^$", kind)]
            if columns:
                yield table, columns


def cells(db, table, columns):
    for row in db.execute(f"SELECT {', '.join(f'CAST({quoted(c)} AS BLOB)' for c in columns)} FROM {quoted(table)}"):
        for value in row:
            if value:
                yield value
                yield b"\n"


def cells_and_keys(source, keys):
    for value in source:
        if b"PRIVATE KEY" in value:
            add_private_keys(keys, value)
        yield value


def discover_in_database(path):
    found = {}
    for table, columns in database_tables(path):
        keys = {}
        source = cells_and_keys(rows_of(path, table, columns), keys)
        for _, match in ripgrep([], rule_patterns()[:-1], ["-"], stdin=source):
            add_matches(found, match)
        found = merged([found, keys])
    return found


def database_tables(path):
    with contextlib.closing(open_read_only(path)) as db:
        return list(text_columns(db))


def rows_of(path, table, columns):
    # Opens its own connection: ripgrep's writer thread runs this, and sqlite3 objects stay on one thread.
    with contextlib.closing(open_read_only(path)) as db:
        yield from cells(db, table, columns)


def locate_in_database(found, path):
    """{table: Counter(value)}"""
    copies = {}
    for table, columns in database_tables(path):
        source = rows_of(path, table, columns)
        counts = collections.Counter(v for _, v in ripgrep(["-F"], longest_first(found), ["-"], stdin=source))
        if counts:
            copies[table] = counts
    return copies


def redact_database(redactor, path, tables):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    with contextlib.closing(db):
        # The app's triggers would rebuild or drop derived rows for an edit it did not make.
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        db.execute("PRAGMA secure_delete=ON")
        db.create_function("scrub", 1, redactor.text, deterministic=True)
        db.create_function("dirty", 1, redactor.dirty, deterministic=True)
        columns_of = dict(text_columns(db))
        db.execute("BEGIN IMMEDIATE")
        try:
            for table in tables:
                for column in map(quoted, columns_of[table]):
                    blob = f"CAST({column} AS BLOB)"
                    db.execute(f"UPDATE {quoted(table)} SET {column} = CASE typeof({column}) WHEN 'text'"
                               f" THEN CAST(scrub({blob}) AS TEXT) ELSE scrub({blob}) END WHERE dirty({blob})")
            if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check failed, nothing changed")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        # Pages freed before this run keep their old content until the file is rebuilt.
        if locate(redactor.found, [path], ()):
            db.execute("VACUUM")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def in_use(path):
    """Whether any process has the database open. A program name does not tell: Orca leaves helpers
    named Orca running after it quits."""
    return bool(subprocess.run(["/usr/sbin/lsof", "-t", "--", str(path)], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, check=False).stdout)


# Reporting

def tilde(path, home):
    return "~/" + str(path.relative_to(home)) if path.is_relative_to(home) else str(path)


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + " --- |" * len(headers)]
    return "\n".join(lines + ["| " + " | ".join(map(str, row)) + " |" for row in rows])


def display_kind(kind):
    return kind if kind in KNOWN_KINDS else "Other secret from a config file"


def secret_rows(report):
    """One row per kind, over every place."""
    kinds = collections.defaultdict(list)
    for copy in report["copies"]:
        secret = report["found"][copy.value]
        kinds[display_kind(secret.kind)].append((secret.group, copy))
    in_use = {report["found"][v].group for f in report["files"] for v in f.literals}
    rows = []
    for kind, copies in kinds.items():
        groups = {group for group, _ in copies}
        next_step = NO_REVOKE.get(kind) or "Revoke" + (f" ({REVOKE[kind]})" if kind in REVOKE else "")
        if kind not in NO_REVOKE and (live := len(groups & in_use)):
            next_step += f". {live} still in a file below"
        total = count_copies(copies)
        found = f"{len(groups)} ({total} cop{'y' if total == 1 else 'ies'})"
        rows.append((kind in NO_REVOKE, -len(groups), kind, [kind, found, done_text(copies, report["applied"]), next_step]))
    return [row for *_, row in sorted(rows)]


def count_copies(copies):
    """Every line of a private key is a literal, so one copy of the key counts as its most frequent line."""
    per_group = collections.defaultdict(collections.Counter)
    for group, copy in copies:
        per_group[group][copy.value] += copy.count
    return sum(max(counts.values()) for counts in per_group.values())


def done_text(copies, applied):
    by_action = collections.defaultdict(list)
    for group, copy in copies:
        by_action[copy.action].append((group, copy))
    order = [action for action in ACTIONS if action in by_action]
    labels = [ACTIONS[action][0 if applied else 1] for action in order]
    if len(order) == 1:
        return labels[0]
    return ", ".join(f"{count_copies(by_action[a])} {label}" for a, label in zip(order, labels, strict=True))


def file_rows(files, home):
    """One row per file, except old copies and untracked project files, which share one each."""
    files = [f for f in files if f.advice != OWN_LOGIN]
    untracked = [f for f in files if is_project_file(f, home) and not f.tracked]
    groups = collections.defaultdict(list)
    for file in files:
        if file not in untracked:
            old_copy = file.advice.startswith("Old copy")
            groups[(file.advice, file.path.parent if old_copy else file.literals)].append(file)
    rows = []
    for group in sorted(groups.values(), key=lambda g: (not g[0].tracked, str(g[0].path))):
        first = min(group, key=lambda f: len(str(f.path)))
        kinds = ", ".join(first.kinds[:3]) + (f", +{len(first.kinds) - 3}" if len(first.kinds) > 3 else "")
        more = f" (+{len(group) - 1} more)" if len(group) > 1 else ""
        rows.append([f"`{tilde(first.path, home)}`{more}", kinds, first.advice])
    if untracked:
        kinds = {display_kind(kind) for file in untracked for kind in file.kinds}
        rows.append([f"{len(untracked)} untracked project file{'s' * (len(untracked) > 1)} (`.env` and similar)",
                     f"{len(kinds)} kinds", "1Password. Local dev values can stay"])
    return rows


def is_project_file(file, home):
    return any(file.path.is_relative_to(home / root) for root in PROJECT_ROOTS)


def deletion_lines(report):
    verb = "Deleted" if report["applied"] else "Would delete"
    return [f"- {verb} {len(sessions)} {label} ({size / 1e6:.0f} MB)."
            for label, sessions, size in report["deletions"] if sessions]


def scratch_lines(report):
    count = len(report["scratch"])
    verb = "Redacted" if report["applied"] else "Would redact"
    return [f"- {verb} {count} agent scratch file{'s' * (count > 1)} in `~/{SCRATCH_ROOT}`."] if count else []


def render(report, home, details):
    parts = [f"scrub-secrets, {'applied' if report['applied'] else 'dry run, nothing changed'}"]
    rows = secret_rows(report)
    parts.append(table(["Secret", "Found", "Done" if report["applied"] else "Would do", "Next"], rows)
                 if rows else "No secrets found in histories or transcripts.")
    if files := file_rows(report["files"], home):
        parts.append(table(["File with a secret in it", "Holds", "Next"], files))
    own_logins = sorted({f.path.parent.name for f in report["files"] if f.advice == OWN_LOGIN})
    if own_logins:
        parts.append(f"Can stay, because the tool itself writes its login there: {', '.join(own_logins)}.")
    notes = deletion_lines(report) + scratch_lines(report) + [f"- Every path is in `{tilde(details, home)}`."] + [f"- {note}" for note in report["notes"]]
    return "\n\n".join(parts + (["\n".join(notes)] if notes else []))


def save_details(report, home, details):
    """Every path and kind, for the follow-up. Values never leave this process."""
    kinds = collections.defaultdict(collections.Counter)
    for copy in report["copies"]:
        kinds[tilde(copy.path, home)][report["found"][copy.value].kind] += copy.count
    copies = [{"path": path, "kinds": dict(counts)} for path, counts in sorted(kinds.items())]
    files = [{"path": tilde(f.path, home), "kinds": f.kinds, "in_git": f.tracked, "next": f.advice} for f in report["files"]]
    details.parent.mkdir(parents=True, exist_ok=True)
    details.unlink(missing_ok=True)
    with os.fdopen(os.open(details, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
        json.dump({"applied": report["applied"], "copies": copies, "credential_files": files,
                   "scratch": {tilde(path, home): kinds for path, kinds in report["scratch"].items()},
                   "notes": report["notes"]}, handle, indent=2)


# The run

def database_paths(home):
    for label, program, globs in DATABASES:
        for path in sorted(p for glob in globs for p in home.glob(glob)):
            yield label, program, path


def attempt(work, path):
    try:
        return work(path), None
    except sqlite3.Error as error:
        return {}, error


def discover_all(home, deny, history, notes):
    databases = list(database_paths(home))
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        scans = [pool.submit(attempt, discover_in_database, path) for _, _, path in databases]
        in_history = pool.submit(discover, history, deny, ["-z"])
        noted = pool.submit(scan_notes, home, deny)
        logins, files = scan_login_files(home, deny)
    results = [scan.result() for scan in scans]
    for (label, _, path), (_, error) in zip(databases, results, strict=True):
        if error:
            notes.append(f"Could not read the {label} database `{tilde(path, home)}`: {error}.")
    found = merged([logins, noted.result()[0], in_history.result()[0], *(values for values, _ in results)])
    return found, files + noted.result()[1]


def handle_files(copies, doomed, redactor, home, report):
    for path, counts in copies.items():
        if any(path.is_relative_to(entry) for entry in doomed):
            action = "delete"
        else:
            action = "redact"
            if report["applied"]:
                try:
                    redactor.file(path)
                except OSError as error:
                    action = "fail"
                    report["notes"].append(f"Could not redact `{tilde(path, home)}`: {error.strerror}.")
        record(report, place_of(path, home), action, path, counts)


def handle_databases(redactor, home, report):
    databases = list(database_paths(home))
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        located = list(pool.map(lambda d: attempt(partial(locate_in_database, redactor.found), d[2]), databases))
    for (label, program, path), (tables, error) in zip(databases, located, strict=True):
        if not tables and not error:
            continue
        action = "redact"
        try:
            if error:
                raise error
            if in_use(path):
                action = "wait"
                report["notes"].append(f"Close {program} and run this again to clean `{tilde(path, home)}`.")
            elif report["applied"]:
                redact_database(redactor, path, tables)
        except sqlite3.Error as error:
            action = "fail"
            report["notes"].append(f"Could not clean `{tilde(path, home)}`: {error}.")
        record(report, label, action, path, sum(tables.values(), collections.Counter()))


def record(report, place, action, path, counts):
    report["copies"] += [Copies(value, count, place, action, path) for value, count in counts.items()]


def leftovers(found, history, deny, report, home):
    left = locate(found, [p for p in history if p.exists()], deny, ["-z"])
    if left:
        names = ", ".join(f"`{tilde(p, home)}`" for p in list(left)[:3])
        report["notes"].append(f"{len(left)} files still hold a copy, written during the run: {names}. Run it again.")
    return bool(left)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Find and redact plaintext credentials on this Mac.")
    parser.add_argument("--apply", action="store_true", help="redact and delete; without it nothing changes")
    parser.add_argument("--keep-days", type=float, default=30, help="delete Claude Code sessions idle for longer")
    parser.add_argument("--home", type=Path, default=Path.home(), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not shutil.which("rg"):
        sys.exit("ripgrep not found. Install it with `brew install ripgrep`.")
    home, deny = args.home, deny_globs(args.home)
    report = {"applied": args.apply, "copies": [], "notes": [], "deletions": [], "scratch": {}}

    history = existing(home, [name for _, names in HISTORY_PLACES for name in names])
    found, report["files"] = discover_all(home, deny, history, report["notes"])
    report["found"] = found
    for label, sessions in (("Claude Code sessions idle for over %g days" % args.keep_days,
                             old_claude_sessions(home, args.keep_days)),
                            ("closed Codex sessions", closed_codex_sessions(home))):
        report["deletions"].append((label, sessions, sum(map(size_of, sessions))))
    failed = False
    if found:
        redactor = Redactor(found)
        doomed = [entry for _, sessions, _ in report["deletions"] for entries in sessions for entry in entries]
        handle_files(locate(found, history, deny, ["-z"]), doomed, redactor, home, report)
        handle_databases(redactor, home, report)
    handle_scratch(found, home, deny, report)
    if args.apply:
        for _, sessions, _ in report["deletions"]:
            delete(sessions)
        failed = bool(found) and leftovers(found, history, deny, report, home)

    details = home / ".cache/scrub-secrets/last.json"
    save_details(report, home, details)
    print(render(report, home, details))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
