#!/usr/bin/env python3
"""The only command a /glablitereview session may run.

The caller prepares one review directory, then starts Claude with `Bash(<this script> <dir>:*)`
as its only Bash rule, so the agent reads MR text but runs nothing beyond these verbs.

  glablite.py prepare <mr-url> [--dry-run] [--force-full] [--threshold N]
  glablite.py cleanup <dir>
  glablite.py <dir> <verb> ...   (see `glablite.py <dir> --help`)

Every argument is validated and reaches git, rg, glab or twg as one argv element after the
options this script sets, never through a shell or a git config or pager option.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import work_config

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "scripts/mr-review.py"
NATIVE = ROOT / "scripts/native-code-review.sh"
COMMAND = ROOT / "commands/glablitereview.md"
AGENT = ROOT / "agents/reviewer-haiku.md"
BINDINGS = ROOT / "local/glab-lens-bindings.md"
MARKER = re.compile(r"<!-- glablitereview: sha=([0-9a-f]{40}) threshold=\d+ -->")
URL = re.compile(r"https://gitlab\.com/([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)/-/merge_requests/([0-9]+)")
SHA = re.compile(r"[0-9a-f]{7,40}")
TICKET = re.compile(r"[A-Z]{2,10}-[0-9]+")
# A pager, external diff or textconv driver would run a command the MR can name.
GIT = ["git", "--no-pager", "-c", "core.fsmonitor=false"]
SAFE_DIFF = ["--no-ext-diff", "--no-textconv", "--no-color"]
SEARCH_EXCLUDES = ["node_modules", ".git", "dist", "bin", "obj", "vendor", ".terraform"]
OUTPUT_LIMIT = 200_000


class Refused(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Refused(message)


def text_argument(value, limit):
    require("\0" not in value and len(value) <= limit, "Argument too long or contains NUL")
    return value


def relative_path(value):
    text_argument(value, 500)
    require(value and not value.startswith(("/", "-")) and ".." not in Path(value).parts
            and "\n" not in value, f"Invalid path: {value}")
    return value


def run(args, cwd=None, env=None, timeout=120):
    done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    require(done.returncode == 0, f"{args[0]} failed: {done.stderr.strip()[-500:]}")
    return done.stdout


def emit(text):
    if len(text) > OUTPUT_LIMIT:
        text = text[:OUTPUT_LIMIT] + "\n[output truncated]"
    sys.stdout.write(text)


def work_settings():
    try:
        config = work_config.load("gitlab_group", "repo_root")
    except SystemExit as error:
        raise Refused(str(error)) from None
    return (config["gitlab_group"], Path(config["repo_root"]).expanduser(),
            config.get("excluded_review_projects", []))


def review_script(operation, out, session, *extra):
    raw = run([sys.executable, REVIEW, operation, out, session["project"], str(session["iid"]), *extra],
              timeout=600)
    return json.loads(raw)


# ---------- preparation, run by the caller before Claude starts ----------

def skipped(reason):
    return {"status": "skipped", "recap": {
        "status": "skipped", "verdict": "none", "risk": 0, "tier": "trivial", "lenses": [],
        "posted": 0, "resolved": 0, "tldr": "Not reviewed.", "reason": reason, "findings": [],
        "gaps": "", "nativeCostUsd": 0}}


def last_marker(notes, me, head, checkout):
    found = None
    for discussion in notes:
        for note in discussion.get("notes", []):
            match = MARKER.search(note.get("body") or "")
            if match and (note.get("author") or {}).get("username") == me:
                if found is None or note["created_at"] > found[1]:
                    found = (match.group(1), note["created_at"])
    if not found or found[0] == head:
        return found and found[0]
    ancestor = subprocess.run([*GIT, "-C", checkout, "merge-base", "--is-ancestor", found[0], head],
                              capture_output=True)
    # A rebase drops the reviewed commit, so the whole diff is new again.
    return found[0] if ancestor.returncode == 0 else None


def copy_context(out, repo_root, rest):
    context = out / "context"
    context.mkdir()
    if BINDINGS.exists():
        shutil.copy(BINDINGS, context / "glab-lens-bindings.md")
    parts = rest.split("/")
    for depth in range(len(parts)):
        source = repo_root.joinpath(*parts[:depth], "CLAUDE.md")
        if source.is_file():
            name = "-".join(parts[:depth]) or "root"
            shutil.copy(source, context / f"CLAUDE-{name}.md")


def agent_definition():
    _, front, body = AGENT.read_text().split("---", 2)
    fields = dict(line.split(": ", 1) for line in front.strip().splitlines() if ": " in line)
    return {"reviewer-haiku": {"description": fields["description"], "model": fields["model"],
                               "tools": ["Read", "Bash"], "prompt": body.strip()}}


def prompt(session, out):
    body = COMMAND.read_text().split("---", 2)[2].strip()
    flags = " --dry-run" if session["dry"] else ""
    return (f"{body}\n\n## This run\n\nStart every Bash command with the Tool line below, verbatim.\n"
            f"Arguments: {session['url']}{flags} --threshold {session['threshold']}\n"
            f"Review directory `OUT`: {out}\nTool: `{Path(__file__).resolve()} {out}`\n"
            f"Prepared: {json.dumps({k: session[k] for k in ('head', 'base', 'marker', 'me')})}\n")


def prepare(args):
    match = URL.fullmatch(args.url)
    require(match, "Expected a gitlab.com merge request URL")
    project, iid = match.group(1), int(match.group(2))
    group, repo_root, excluded = work_settings()
    if project in excluded:
        return skipped("The project is excluded from reviews.")
    require(project.startswith(group + "/"), f"{project} is outside {group}")
    rest = project[len(group) + 1:]
    clone = repo_root / rest
    require((clone / ".git").exists(), f"No local mirror at {clone}")
    out = Path(tempfile.mkdtemp(prefix="glablite.")).resolve()
    try:
        session = {"url": args.url, "project": project, "iid": iid, "dry": args.dry_run,
                   "threshold": args.threshold, "forceFull": args.force_full,
                   "repoRoot": str(repo_root), "rest": rest}
        state = review_script("refresh", out, session)["state"]
        if state != "opened":
            shutil.rmtree(out)
            return skipped(f"The MR is {state}.")
        prepared = review_script("prepare", out, session, str(clone))
        session["me"] = json.loads(run(["glab", "api", "user"], timeout=60))["username"]
        notes = json.loads((out / "notes.json").read_text())
        session["head"], session["base"] = prepared["head"], prepared["base"]
        session["marker"] = None if args.force_full else last_marker(notes, session["me"],
                                                                     session["head"], out / "head")
        copy_context(out, repo_root, rest)
        (out / "session.json").write_text(json.dumps(session))
        return {"status": "ready", "dir": str(out), "prompt": prompt(session, out),
                "agents": agent_definition(),
                "addDirs": [str(ROOT / "shared"), str(ROOT / "commands"), str(ROOT / "skills/glab-cli")]}
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        raise


def session_dir(value):
    out = Path(value)
    require(out.is_absolute() and str(out.resolve()) == value and out.name.startswith("glablite.")
            and (out / "session.json").is_file() and not out.stat().st_mode & 0o077,
            "Not a prepared review directory")
    return out


def cleanup(args):
    out = session_dir(args.dir)
    pid_file = out / "native.pid"
    if pid_file.exists():
        try:
            os.killpg(int(pid_file.read_text()), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, ValueError):
            pass
    shutil.rmtree(out)
    return {"removed": str(out)}


# ---------- verbs the review agent may run ----------

def checkout(out):
    return [*GIT, "-C", str(out / "head")]


def range_start(out, session, since_marker):
    if since_marker:
        require(session["marker"], "No earlier pass: review the full diff")
        return session["marker"]
    return session["base"]


def diff(out, session, args):
    start = range_start(out, session, args.since_marker)
    paths = [relative_path(p) for p in args.paths]
    stat = ["--stat=200"] if args.stat else []
    emit(run([*checkout(out), "diff", *SAFE_DIFF, *stat, start, session["head"], "--", *paths]))


def log(out, session, args):
    emit(run([*checkout(out), "log", "--no-color", "--format=fuller", "--stat",
              f"{session['base']}..{session['head']}"]))


def show(out, session, args):
    if args.sha == "HEAD":
        args.sha = session["head"]
    require(SHA.fullmatch(args.sha), "Expected a commit sha or HEAD")
    commits = run([*checkout(out), "rev-list", f"{session['base']}..{session['head']}"]).split()
    full = [c for c in commits if c.startswith(args.sha)]
    require(len(full) == 1, "The sha must name one commit of this MR")
    emit(run([*checkout(out), "show", *SAFE_DIFF, "--format=fuller", full[0]]))


def refresh(out, session, args):
    state = review_script("refresh", out, session)
    mr = json.loads((out / "mr.json").read_text())
    print(json.dumps({**state, "head": mr["sha"], "moved": mr["sha"] != session["head"]}))


def native_review(out, session, args):
    require(not (out / "native.pid").exists(), "The native review already started")
    start = session["marker"] or session["base"]
    process = subprocess.Popen(["bash", NATIVE, out / "head", start, session["head"], out],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    (out / "native.pid").write_text(str(process.pid))
    print(json.dumps({"started": True, "range": f"{start}..{session['head']}"}))


def native_wait(out, session, args):
    require((out / "native.pid").exists(), "Start it first with native-review")
    deadline = time.monotonic() + 900
    while not (out / "code-review.done").exists():
        require(time.monotonic() < deadline, "The native review timed out")
        time.sleep(5)
    cost = 0
    try:
        cost = json.loads((out / "code-review.json").read_text()).get("total_cost_usd") or 0
    except (OSError, ValueError):
        pass
    emit(f"nativeCostUsd: {cost}\n\n" + (out / "code-review.txt").read_text())


def sweep_target(session, within):
    repo_root = Path(session["repoRoot"]).resolve()
    own = repo_root / session["rest"]
    if not within:
        return repo_root, repo_root, own
    text_argument(within, 500)
    target = (repo_root / within).resolve()
    require(target.is_relative_to(repo_root) and target.is_dir(), f"{within} is no directory under {repo_root}")
    # rg searches a path it is given even when that path is hidden, so a .env stays out only here.
    require(not any(part.startswith(".") for part in target.relative_to(repo_root).parts),
            "Hidden directories are not searched")
    require(not target.is_relative_to(own),
            "That is the repo under review: search OUT/head with grep -rn, whose paths Read can open")
    return repo_root, target, own


def repositories(target, own, depth=4):
    """The git repos at or under target, nested ones included, so each is searched with its own
    .gitignore: the mirror root is a meta repo whose .gitignore lists every child repo."""
    if target == own:
        return []
    found = [target] if (target / ".git").exists() else []
    if depth == 0:
        return found
    children = sorted(c for c in target.iterdir() if c.is_dir() and not c.is_symlink()
                      and not c.name.startswith(".") and c.name not in SEARCH_EXCLUDES)
    return found + [repo for child in children for repo in repositories(child, own, depth - 1)]


def sweep(out, session, args):
    root, target, own = sweep_target(session, args.within)
    patterns = [text_argument(p, 200) for p in args.patterns]
    require(0 < len(patterns) <= 10 and all(p and "\n" not in p for p in patterns),
            "Give 1 to 10 one-line patterns")
    repos = [str(r.relative_to(root)) for r in repositories(target, own)]
    require(repos, "No repository under that directory")
    # Each repo's own .gitignore keeps secrets files out; a parent's would hide child repos.
    command = ["rg", "-n", "--no-heading", "--no-ignore-parent", "--no-config", "--fixed-strings",
               "--max-columns=300", "--max-count=20", "-g", "!**/*.lock"]
    for name in SEARCH_EXCLUDES:
        command += ["-g", f"!**/{name}/**"]
    for pattern in patterns:
        command += ["-e", pattern]
    done = subprocess.run([*command, "--", *repos], cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=300, env={**os.environ, "RIPGREP_CONFIG_PATH": ""})
    require(done.returncode in (0, 1), f"rg failed: {done.stderr.strip()[-500:]}")
    lines = done.stdout.splitlines()
    emit("\n".join(lines[:400]) + (f"\n[{len(lines) - 400} more hits]" if len(lines) > 400 else "") + "\n")


def ticket(out, session, args):
    require(TICKET.fullmatch(args.key), "Expected a Jira key such as ABC-123")
    emit(run(["twg", "jira", "workitem", "get", args.key], timeout=120))


def writable(session):
    require(not session["dry"], "Refused: this is a dry run, so nothing is written to GitLab or the cache")


def cache_check(out, session, args):
    writable(session)
    coverage = [text_argument(c, 50) for c in args.coverage.split(",") if c]
    config = {"path": "lite", "threshold": session["threshold"], "depth": "normal",
              "coverage": coverage, "reviewer": "glablitereview/opus/medium", "inputs": "none"}
    (out / "config.json").write_text(json.dumps(config))
    flags = ["--force-full"] if session["forceFull"] else []
    print(json.dumps(review_script("check", out, session, *flags)))


def cache_record(out, session, args):
    writable(session)
    config = json.loads((out / "config.json").read_text())
    review_script("refresh", out, session)
    (out / "result.json").write_text(json.dumps(
        {"status": "complete", "completed": config["coverage"], "findings": 0}))
    print(json.dumps(review_script("record", out, session)))


def own_notes(out, session):
    for discussion in json.loads((out / "notes.json").read_text()):
        first = discussion["notes"][0]
        if (first.get("author") or {}).get("username") == session["me"] and MARKER.search(first.get("body") or ""):
            yield discussion


def head_unmoved(out, session):
    review_script("refresh", out, session)
    mr = json.loads((out / "mr.json").read_text())
    require(mr["sha"] == session["head"], "The MR head moved: stop and report, post nothing")


def glab(session, *args):
    return run(["glab", *args, "-R", session["project"]], timeout=120)


def post_note(out, session, args):
    writable(session)
    path, body = relative_path(args.file), text_argument(args.body, 6000)
    anchor = f"{path}:{args.line}\t"
    anchors = (out / "anchors.tsv").read_text().splitlines()
    require(any(line.startswith(anchor) for line in anchors), "No added line at that anchor in anchors.tsv")
    head_unmoved(out, session)
    for discussion in own_notes(out, session):
        position = discussion["notes"][0].get("position") or {}
        require((position.get("new_path"), position.get("new_line")) != (path, args.line),
                "A thread of yours already sits at that anchor")
    marker = f"<!-- glablitereview: sha={session['head']} threshold={session['threshold']} -->"
    emit(glab(session, "mr", "note", "create", str(session["iid"]), "--file", path,
              "--line", str(args.line), "-m", f"{body.strip()}\n\n{marker}"))


def reply_resolve(out, session, args):
    writable(session)
    body = text_argument(args.body, 2000)
    require(re.fullmatch(r"[0-9a-f]{8,40}", args.discussion), "Expected a discussion id")
    head_unmoved(out, session)
    matches = [d for d in own_notes(out, session) if d["id"].startswith(args.discussion)]
    require(len(matches) == 1, "That id names no single thread of yours")
    require(not matches[0]["notes"][0].get("resolved"), "That thread is already resolved")
    iid, discussion = str(session["iid"]), matches[0]["id"]
    glab(session, "mr", "note", "create", iid, "--reply", discussion, "-m", body.strip())
    glab(session, "mr", "note", "resolve", iid, discussion)
    print(json.dumps({"resolved": discussion}))


def verbs():
    parser = argparse.ArgumentParser(prog="glablite.py <dir>", description="Review verbs")
    sub = parser.add_subparsers(dest="verb", required=True)
    p = sub.add_parser("diff", help="the MR diff, base..head, or marker..head with --since-marker")
    p.add_argument("--stat", action="store_true")
    p.add_argument("--since-marker", action="store_true")
    p.add_argument("paths", nargs="*")
    p.set_defaults(handler=diff)
    sub.add_parser("log", help="the MR's commits with messages").set_defaults(handler=log)
    p = sub.add_parser("show", help="one commit of the MR")
    p.add_argument("sha")
    p.set_defaults(handler=show)
    sub.add_parser("refresh", help="refetch mr.json and notes.json; reports a moved head").set_defaults(
        handler=refresh)
    sub.add_parser("native-review", help="start the native review in the background").set_defaults(
        handler=native_review)
    sub.add_parser("native-wait", help="wait up to 15 min and print the native review").set_defaults(
        handler=native_wait)
    p = sub.add_parser("sweep", help="search the local mirror, outside this repo, for literal strings")
    p.add_argument("--within", help="a directory under the mirror root, absolute or relative")
    p.add_argument("patterns", nargs="+")
    p.set_defaults(handler=sweep)
    p = sub.add_parser("ticket", help="read one Jira work item")
    p.add_argument("key")
    p.set_defaults(handler=ticket)
    p = sub.add_parser("cache-check", help="clean review cache lookup (not in dry runs)")
    p.add_argument("--coverage", required=True, help="comma-separated passes, e.g. native,haiku")
    p.set_defaults(handler=cache_check)
    sub.add_parser("cache-record", help="record a clean full pass (not in dry runs)").set_defaults(
        handler=cache_record)
    p = sub.add_parser("post-note", help="post one diff-anchored thread (not in dry runs)")
    p.add_argument("--file", required=True)
    p.add_argument("--line", required=True, type=int)
    p.add_argument("--body", required=True)
    p.set_defaults(handler=post_note)
    p = sub.add_parser("reply-resolve", help="reply to one of your threads and resolve it (not in dry runs)")
    p.add_argument("--discussion", required=True)
    p.add_argument("--body", required=True)
    p.set_defaults(handler=reply_resolve)
    return parser


def main(argv):
    if argv[:1] == ["prepare"]:
        parser = argparse.ArgumentParser(prog="glablite.py prepare")
        parser.add_argument("url")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--force-full", action="store_true")
        parser.add_argument("--threshold", type=int, default=7)
        try:
            result = prepare(parser.parse_args(argv[1:]))
        except (Refused, subprocess.TimeoutExpired, OSError, ValueError, KeyError) as error:
            # The caller shows this text to the user, so it carries the reason, not a traceback.
            result = {"status": "failed", "error": str(error)}
        print(json.dumps(result))
    elif argv[:1] == ["cleanup"] and len(argv) == 2:
        print(json.dumps(cleanup(argparse.Namespace(dir=argv[1]))))
    elif argv:
        out = session_dir(argv[0])
        args = verbs().parse_args(argv[1:])
        args.handler(out, json.loads((out / "session.json").read_text()), args)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Refused as error:
        sys.exit(str(error))
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError) as error:
        sys.exit(f"glablite: {error}")
