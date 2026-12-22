#!/usr/bin/env python3
"""Compact extracts of the sessions that ran a command, for reading friction without the transcripts.

Usage: session-friction.py [--days 14] [--root ~/.claude/projects] [--command NAME ...] [--clip 300]
       session-friction.py --session <id prefix> [--root ...]

Emits JSON on stdout. Per session: the human messages after the first (corrections, nudges,
interrupts), each subagent's brief and report cut short with its review findings, the review
results a run reported or wrote to its ledger, review pushback in what the human typed, rework
signals there and in the ledger and Orca card, and tool errors. A finding can show up in both a
report and the ledger, so count one `source` at a time. Across sessions: tool errors by category with counts and an example, and secrets found, named by session,
date and kind, never by value. Secrets are redacted from every extract. `outside_commands` lists the
interactive sessions that ran no command by first prompt, with their follow-up redirects, and
`retyped_phrases` the phrases typed in several interactive sessions, commands or not. `--session`
gives one session's timeline instead. scheduled_runs includes attempts without a transcript.
"""

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_notes  # noqa: E402
import routines  # noqa: E402
import transcripts as tr  # noqa: E402

MAX_HUMANS = 40
MAX_SNIPPETS = 5
MAX_REWORK = 20
MIN_PHRASE_SESSIONS = 4
PHRASE_WORDS = range(2, 6)
# Long pastes (logs, diffs) would flood the phrase counts with text nobody typed twice.
MAX_TYPED_CHARS = 2000
WORD_RE = re.compile(r"[a-z0-9][a-z0-9'+/.-]*[a-z0-9]|[a-z0-9]")
STOPWORDS = set("""a an the to of in on at by for from with and or but so if then than as is are was be it its it's
this that these those i you we me my your our us he she they them do does did can could would should will
please just also there here what how when which who about into out up""".split())
# First prompts another program wrote: the opencode conductor's builders and Claude Code's helpers.
PROGRAM_PROMPTS = ("You are a subagent spawned", "Name this chat", "Generate a short git branch",
                   "Generate a single git commit message")
# Sessions started in a scratchpad or temp directory were started by an agent or a test.
SCRATCH_PROJECTS = ("-claude-runtime", "-private-tmp", "-tmp-")
ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.S)
# The first that matches names a follow-up that turned the session around.
REDIRECTS = [
    ("interrupted", re.compile(r"^\[interrupted\]")),
    ("negation", re.compile(r"^(no|nope|don'?t|do not|stop|wait)\b", re.I)),
    ("challenge", re.compile(r"\bwhy (did|didn'?t|are|is|not)\b|you (didn'?t|forgot|missed|ignored)", re.I)),
    ("still broken", re.compile(r"still (not|broken|fail|the same|getting)|not working|(doesn|didn)'?t work|same (error|issue)", re.I)),
    ("scope", re.compile(r"\binstead\b|not what|i (meant|said)|^(only|just)(\s*,|\s+(do|use|change|fix|keep|run|make|add"
                         r"|remove|update|edit|touch|look|check|the)\b)", re.I)),
    ("plain text for others", re.compile(
        r"(?=.*plainenglish).*\b(slack|channel|thread|dm|draft|send|post|message|repl(y|ies)|comments?|tickets?|issues?|epic|jira|MR|PR"
        r"|description|slides?|report|docs?|artifact|confluence|page|email|rewrite|curate)\b", re.I | re.S)),
    ("plainer", re.compile(r"plainenglish|didn'?t understand|too (long|verbose|dense)|shorter|more concise|simpler", re.I)),
]
SLASH_COMMAND = ("<command-name>", "<command-message>")
INTERRUPT = "[Request interrupted"
FINDING_RE = re.compile(r"\[\d+(?:\.\d+)?/10\]")
TABLE_RE = re.compile(r"\|\s*#\s*\|\s*Score", re.I)
TABLE_ROW_RE = re.compile(r"^\|\s*\d+\s*\|\s*([\d.]+)/10\s*\|\s*([\w-]+)", re.M)
PUSHBACK_RE = re.compile(
    r"false positive|not a (real )?bug|noise|wrong finding|disagree|did not apply|declined|not applied|refuted"
    r"|already (handled|guarded)|overrul", re.I)
REWORK_RE = re.compile(
    r"verify (failed|found)|pipeline (failed|is red|went red)|job [`\w:-]+ failed"
    r"|review (missed|did not catch|didn.t catch)|missed by the review|lenses? (missed|did not)", re.I)
ERROR_KINDS = [
    (r"denied by a built-in Claude Code safety check", "safety-check denial"),
    (r"permission|not allowed|denied", "permission denied"),
    (r"hook", "hook block"),
    (r"File has not been read yet", "edit before read"),
    (r"modified since", "file modified since read"),
    (r"String to replace not found|old_string", "edit string not found"),
    (r"does not exist|No such file|ENOENT", "file not found"),
    (r"session limit|rate_limit|usage limit", "usage limit"),
    (r"timed out|timeout", "timeout"),
    (r"InputValidationError|Invalid tool parameters", "tool input invalid"),
    (r"Blocked:", "blocked command"),
    (r"interrupted", "interrupted"),
    (r"too large|exceeds maximum", "output too large"),
]


def clip(text, n):
    text = re.sub(r"\s+", " ", tr.redact(text)).strip()
    return text if len(text) <= n else text[:n] + "..."


def snippets(text, pattern, width=160):
    text = tr.redact(text)
    return [clip(text[max(0, m.start() - width):m.end() + width], 2 * width + 40) for m in pattern.finditer(text)]


def error_kind(tool, message, cmd):
    head = message[:400]
    if kinds := routines.problems(head):
        return f"{tool}: {kinds[0]}"
    if "Exit code" in head:
        return f"{tool}: exit nonzero [{tr.bash_head(cmd)}]"
    for pattern, label in ERROR_KINDS:
        if re.search(pattern, head, re.I):
            return f"{tool}: {label}"
    return f"{tool}: other"


def error_message_key(message):
    m = re.search(r"Reason: \[([^\]]+)\]", message)
    if m:
        return "classifier: " + m.group(1)
    return re.sub(r"[0-9a-f]{6,}|\d+", "N", re.sub(r"\s+", " ", message))[:90]


def classify_human(text):
    """'human', 'command' for a typed slash command, or None for text no person wrote."""
    head = text.lstrip()
    if not head or head.startswith(tr.NOT_HUMAN):
        return None
    return "command" if head.startswith(SLASH_COMMAND) else "human"


def windowed(path, cutoff):
    """Each record with its raw line and whether its timestamp falls in the period."""
    with open(path, "rb") as fh:
        for raw in fh:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            ts = tr.parse_ts(d.get("timestamp"))
            yield d, ts, raw, ts is not None and ts >= cutoff


class FileFindings:
    """Tool errors and secrets of one transcript, from records inside the period."""

    def __init__(self):
        self.secrets = Counter()
        self.errors = []
        self._tools = {}
        self.problems = set()

    def feed(self, d, raw):
        line = raw.decode("utf-8", "replace")
        for kind, pattern in tr.SECRET_RES:
            for _ in pattern.finditer(line):
                self.secrets[kind] += 1
        content = (d.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and d.get("type") == "assistant":
                self.problems.update(routines.problems(b.get("text") or ""))
            if b.get("type") == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                self._tools[b.get("id")] = (b.get("name"), tr.redact(inp.get("command", "") or ""))
            elif b.get("type") == "tool_result" and b.get("is_error"):
                tool, cmd = self._tools.get(b.get("tool_use_id"), ("?", ""))
                message = tr.redact(tr.tool_result_text(b))
                self.problems.update(routines.problems(message))
                self.errors.append((error_kind(tool, message, cmd), error_message_key(message), cmd, message))


class MainExtract:
    def __init__(self, known, clip_n):
        self.head, self.clip_n = tr.SessionHead(known), clip_n
        self.humans, self.tables, self.pushback, self.rework = [], [], [], []
        self.interrupts, self.seen_first, self.first_ts = 0, False, None
        self.entry = None
        self.typed, self.follow_ups, self.redirects = [], 0, Counter()

    def feed(self, d, ts, in_window):
        self.head.feed(d)
        if not in_window:
            return
        self.first_ts = self.first_ts or ts
        self.entry = self.entry or d.get("entrypoint")
        content = (d.get("message") or {}).get("content")
        if d.get("type") == "user":
            self.user_text(tr.human_text(d), d.get("timestamp") or "")
        elif d.get("type") == "assistant" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "text":
                    self.assistant_text(b.get("text", ""))
                elif isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("input"), dict):
                    self.tool_input(b["input"])

    def user_text(self, text, at):
        kind = classify_human(text)
        if kind is None:
            return
        if kind == "command":
            self.typed += [tr.redact(a.strip())[:MAX_TYPED_CHARS] for a in ARGS_RE.findall(text) if a.strip()]
        # A coordinator wrote the dispatch preamble, yet it is the session's first message.
        if kind == "human" and not tr.is_dispatched(text):
            if text.lstrip().startswith(INTERRUPT):
                self.interrupts += 1
                text = "[interrupted]"
            else:
                self.typed.append(tr.redact(text)[:MAX_TYPED_CHARS])
            if self.seen_first:
                self.follow_ups += 1
                kind = next((k for k, pattern in REDIRECTS if pattern.search(text.strip())), None)
                if kind:
                    self.redirects[kind] += 1
            if self.seen_first and len(self.humans) < MAX_HUMANS:
                self.humans.append({"at": at[:16], "text": clip(text, self.clip_n)})
            self.pushback += snippets(text, PUSHBACK_RE)
            self.rework += snippets(text, REWORK_RE)
        self.seen_first = True

    def assistant_text(self, text):
        if TABLE_RE.search(text):
            text = tr.redact(text)
            rows = TABLE_ROW_RE.findall(text)
            i = text.lower().find("### summary")
            tail = text[i:] if i >= 0 else text[-400:]
            self.tables.append({"source": "report", "kept": [{"score": float(s), "lens": lens} for s, lens in rows],
                                "summary": clip(tail, 2 * self.clip_n)})
        else:
            self.add_review(text, "report")

    def tool_input(self, inp):
        self.add_review(review_notes.ledger_text(inp), "ledger")
        self.rework += [clip(line, self.clip_n) for line in review_notes.rework(inp)]

    def add_review(self, text, source):
        found = review_notes.review(text, source)
        if found:
            found["summary"] = clip(found["summary"], self.clip_n)
            # A run that rewrites its whole ledger repeats the findings already in it.
            if found not in self.tables:
                self.tables.append(found)

    def result(self):
        return {"dispatched": self.head.dispatched, "humans": self.humans, "interrupts": self.interrupts,
                "review_tables": self.tables, "review_pushback": self.pushback[:MAX_SNIPPETS],
                "rework": self.rework[:MAX_REWORK]}


class SubagentExtract:
    def __init__(self, path, clip_n):
        self.path, self.clip_n = path, clip_n
        self.brief, self.report, self.first, self.last = None, "", None, None

    def feed(self, d, ts, in_window):
        if not in_window:
            return
        self.first, self.last = self.first or ts, ts
        content = (d.get("message") or {}).get("content")
        if d.get("type") == "user" and self.brief is None:
            self.brief = tr.text_of(content)
        if d.get("type") == "assistant" and isinstance(content, list):
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text", "").strip():
                    self.report = b["text"]
                elif b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
                    self.report = (b.get("input") or {}).get("message", "") or self.report

    def result(self):
        meta = tr.subagent_meta(self.path)
        return {
            "type": tr.subagent_type(self.path, meta), "description": meta.get("description"),
            "minutes": round((self.last - self.first) / 60, 1) if self.first else None,
            "brief_chars": len(self.brief or ""), "brief": clip(self.brief, self.clip_n),
            "report_chars": len(self.report), "report": clip(self.report, self.clip_n),
            "findings": len(FINDING_RE.findall(self.report)),
        }


def read_file(path, cutoff, extract):
    """One pass over a transcript, feeding its extract and its errors and secrets."""
    findings = FileFindings()
    for d, ts, raw, in_window in windowed(path, cutoff):
        extract.feed(d, ts, in_window)
        if in_window:
            findings.feed(d, raw)
    return findings


def date_of(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else None


class ErrorTally:
    def __init__(self):
        self.by_kind, self.sessions, self.messages, self.example = Counter(), defaultdict(set), defaultdict(Counter), {}
        self.by_command = defaultdict(Counter)

    def add(self, session, command, errors):
        for kind, key, cmd, message in errors:
            self.by_kind[kind] += 1
            self.by_command[command][kind] += 1
            self.sessions[kind].add(session)
            self.messages[kind][key] += 1
            self.example.setdefault((kind, key), (cmd, message))

    def result(self):
        return {
            "tool_errors": [
                {"kind": kind, "count": n, "sessions": len(self.sessions[kind]),
                 "top": [{"message": key, "count": c, "example_cmd": clip(self.example[(kind, key)][0], 150),
                          "example_error": clip(self.example[(kind, key)][1], 200)}
                         for key, c in self.messages[kind].most_common(3)]}
                for kind, n in self.by_kind.most_common()
            ],
            "tool_errors_by_command": {k: dict(v.most_common(10)) for k, v in self.by_command.items()},
        }


def programmatic(main, project):
    first = (main.head.first_prompt or "").lstrip()
    return (project.startswith(SCRATCH_PROJECTS) or main.head.dispatched or (main.entry or "").startswith("sdk") or first.startswith(PROGRAM_PROMPTS)
            or tr.implied_command(first) is not None)


def session_row(path, root, cutoff, known, clip_n, revs):
    """A main session's extract, its subagents' extracts, and the errors and secrets across them."""
    main = MainExtract(known, clip_n)
    findings = [read_file(path, cutoff, main)]
    project, session = tr.session_of(path, root)
    agents = []
    for sub in tr.subagent_paths(root, project, session):
        extract = SubagentExtract(sub, clip_n)
        findings.append(read_file(sub, cutoff, extract))
        if extract.first:
            agents.append(extract.result())
    errors = [e for f in findings for e in f.errors]
    secrets = sum((f.secrets for f in findings), Counter())
    typing = {"entry": main.entry, "first": main.head.first_prompt, "typed": main.typed, "follow_ups": main.follow_ups,
              "redirects": main.redirects, "interactive": not programmatic(main, tr.project_label(project))}
    row = {"session": session, "project": tr.project_label(project), "date": date_of(main.first_ts),
           "commands": main.head.commands, "command": main.head.command(),
           "setup_rev": revs.at(main.head.start), **main.result(), "tool_errors": len(errors), "agents": agents}
    row["problems"] = sorted(set().union(*(f.problems for f in findings)))
    return row, errors, secrets, main.head.start, typing


def collect(root, days, wanted=None, clip_n=300, now=None, known=None, revs=None):
    """The extracts of the period's sessions, read once for one or more reports."""
    known = tr.repo_commands() if known is None else known
    wanted = set(wanted or known | {c for _, c in tr.IMPLIED_COMMANDS} | {tr.ORCA_WORKER})
    cutoff = tr.cutoff_for(days, now)
    revs = tr.SetupRevs() if revs is None else revs
    rows = []
    for path, kind in tr.transcript_files(root, cutoff):
        if kind != "main":
            continue
        row, errors, found, start, typing = session_row(path, root, cutoff, known, clip_n, revs)
        if row["date"]:
            rows.append((row, errors, found, start, typing))
    return {"days": days, "wanted": wanted, "rows": rows}


def scheduled_runs(path, cutoff, wanted):
    if not path or not path.is_file():
        return []
    runs = {}
    for row in tr.records(path):
        if not isinstance(row, dict):
            continue
        command, start, event = row.get("command"), row.get("start"), row.get("event")
        if command not in ("dailyworkrecap", "glabsummary", "orcacleanup") or (wanted and command not in wanted):
            continue
        ts = tr.parse_ts(start) if isinstance(start, str) else None
        if ts is None or ts < cutoff or not isinstance(event, str):
            continue
        statuses = ("completed", "failed", "timeout")
        if event not in (*statuses, "started", "tool error", "budget exhausted", *routines.PROBLEMS):
            continue
        run = runs.setdefault((command, ts), {
            "command": command, "start": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
            "status": "unfinished", "problems": [],
        })
        if event in statuses:
            run["status"] = event
        elif event != "started" and event not in run["problems"]:
            run["problems"].append(event)
    return list(runs.values())


def analyze(root, days, wanted=None, clip_n=300, now=None, known=None, revs=None, events=None):
    out = report(collect(root, days, wanted, clip_n, now, known, revs))
    out["scheduled_runs"] = scheduled_runs(events, tr.cutoff_for(days, now), wanted)
    return out


def report(scanned, keep=None):
    """The extracts and tallies over the sessions whose (start, setup_rev) keep accepts, or all of them."""
    days, wanted = scanned["days"], scanned["wanted"]
    sessions, secrets, tally, typings = [], [], ErrorTally(), []
    for row, errors, found, start, typing in scanned["rows"]:
        if keep and not keep(start, row["setup_rev"]):
            continue
        typings.append((row, typing))
        if row["command"].removesuffix("[fleet-worker]") not in wanted:
            continue
        tally.add(row["session"], row["command"], errors)
        secrets += [{"session": row["session"], "date": row["date"], "kind": k, "count": n} for k, n in found.items()]
        sessions.append(row)
    sessions.sort(key=lambda s: (s["command"], s["date"]))
    return {"days": days, "sessions_by_command": dict(Counter(s["command"] for s in sessions)),
            **tally.result(), "secrets": secrets, "outside_commands": outside_commands(typings),
            "retyped_phrases": retyped_phrases(typings), "sessions": sessions}


def outside_commands(typings):
    """The sessions that ran no command: a person's by first prompt, a program's as a count."""
    none = [(row, t) for row, t in typings if row["command"] == "(none)"]
    people = sorted(((row, t) for row, t in none if t["interactive"]), key=lambda rt: rt[0]["date"])
    return {
        "programmatic": len(none) - len(people),
        "redirects": dict(sum((t["redirects"] for _, t in people), Counter())),
        "sessions": [{"session": row["session"], "project": row["project"], "date": row["date"], "entry": t["entry"],
                      "first": clip(t["first"], 200), "follow_ups": t["follow_ups"],
                      "redirects": sum(t["redirects"].values())} for row, t in people],
    }


def phrases_in(text):
    return set().union(*map(phrases_between_redactions, tr.REDACTED_RE.split(text)))


def phrases_between_redactions(text):
    words = WORD_RE.findall(text.lower())
    return {" ".join(words[i:i + n]) for n in PHRASE_WORDS for i in range(len(words) - n + 1)
            if words[i] not in STOPWORDS and words[i + n - 1] not in STOPWORDS}


def retyped_phrases(typings, top=40):
    """Phrases a person typed in MIN_PHRASE_SESSIONS interactive sessions or more, counted once per
    session, without a shorter phrase that only ever appears inside a longer one."""
    counts, commands = Counter(), defaultdict(Counter)
    for row, t in typings:
        if not t["interactive"]:
            continue
        for phrase in set().union(*map(phrases_in, t["typed"])):
            counts[phrase] += 1
            commands[phrase][row["command"]] += 1
    common = {p: n for p, n in counts.items() if n >= MIN_PHRASE_SESSIONS}
    kept = [p for p, n in common.items()
            if not any(len(q) > len(p) and f" {p} " in f" {q} " and common[q] == n for q in common)]
    kept.sort(key=lambda p: (-common[p], -len(p.split()), p))
    return [{"phrase": p, "sessions": common[p], "commands": dict(commands[p].most_common(3))} for p in kept[:top]]


def timeline(root, prefix, clip_n=300):
    """One session's events in order: human and assistant text, agent briefs and reports, errors."""
    matches = glob.glob(os.path.join(root, "*", prefix + "*.jsonl"))
    if len(matches) != 1:
        return {"error": f"{len(matches)} sessions match {prefix!r}"}
    events, names, last_text = [], {}, None
    for d in tr.records(matches[0]):
        at = (d.get("timestamp") or "")[:16]
        content = (d.get("message") or {}).get("content")
        if d.get("type") == "assistant" and isinstance(content, list):
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text", "").strip():
                    last_text = (at, b["text"])
                elif b.get("type") == "tool_use":
                    names[b.get("id")] = b.get("name")
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    if b.get("name") in tr.AGENT_TOOLS:
                        events.append({"at": at, "kind": f"agent brief [{inp.get('subagent_type')}]",
                                       "text": clip(f"{inp.get('description')}: {inp.get('prompt', '')}", clip_n)})
                    elif b.get("name") == "Skill":
                        events.append({"at": at, "kind": "skill", "text": clip(f"{inp.get('skill')} {inp.get('args', '')}", 150)})
        elif d.get("type") == "user" and not d.get("isMeta"):
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    text = tr.tool_result_text(b)
                    name = names.get(b.get("tool_use_id"), "?")
                    if b.get("is_error"):
                        events.append({"at": at, "kind": f"error [{name}]", "text": clip(text, 200)})
                    elif name in tr.AGENT_TOOLS and "Async agent launched" not in text:
                        events.append({"at": at, "kind": "agent report", "text": clip(text, clip_n)})
            text = tr.text_of(content)
            kind = classify_human(text)
            if kind:
                if last_text:
                    events.append({"at": last_text[0], "kind": "assistant", "text": clip(last_text[1], clip_n)})
                    last_text = None
                events.append({"at": at, "kind": kind, "text": clip(text, clip_n)})
    if last_text:
        events.append({"at": last_text[0], "kind": "assistant", "text": clip(last_text[1], clip_n)})
    return {"session": os.path.basename(matches[0]).removesuffix(".jsonl"), "events": events}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=float, default=14)
    ap.add_argument("--root", default=tr.DEFAULT_ROOT)
    ap.add_argument("--command", action="append", help="limit to sessions whose first command is this")
    ap.add_argument("--clip", type=int, default=300, help="characters kept per message, brief or report")
    ap.add_argument("--events", type=Path, help="routine events.jsonl (defaults to launchd logs with the default root)")
    ap.add_argument("--session", help="print one session's timeline instead")
    a = ap.parse_args()
    if not a.events and a.root == tr.DEFAULT_ROOT:
        a.events = routines.LOG_DIR / "events.jsonl"
    out = timeline(a.root, a.session, a.clip) if a.session else analyze(a.root, a.days, a.command, a.clip, events=a.events)
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
