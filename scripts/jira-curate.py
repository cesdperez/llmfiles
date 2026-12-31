#!/usr/bin/env python3
"""Compare my Jira tickets with my GitLab work, for /curatejiras.

Usage: jira-curate.py gather [--since DATE]
       jira-curate.py record --at ISO [--link MR_REF=KEY ...]

`gather` emits JSON on stdout and changes nothing. The window starts at the last recorded run, or
10 days ago when there is none. It covers my open tickets, the tickets I closed in the window and
the tickets my MRs in the window name. Each carries the MRs that name its key in the title or
source branch, and "suggested": the status those MRs imply if no work remains. "jira_mr_count" is
Jira's own count, and can exceed the list when an MR names the key only in its description.
"no_ticket" lists my MRs in the window with no ticket, and "branches" the branches I pushed that
never had an MR.
"errors" lists failed lookups, so missing data is never mistaken for missing work.

`record` moves the ledger in local/curatejiras.json forward, and remembers which ticket covers an
MR that names none.
"""

import argparse
import json
import os
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import work_config


WORK = work_config.load("gitlab_group", "jira_base_url", "team_jira_project")
LEDGER = Path(__file__).resolve().parent.parent / "local" / "curatejiras.json"
FIRST_RUN_DAYS = 10
# How far back to look for earlier MRs of a ticket that is still open.
HISTORY_DAYS = 120
MAIN_BRANCHES = {"main", "master"}
KEY = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{1,9}-[1-9]\d{0,5})(?!\d)", re.I)
PROD_ENV = re.compile(r"(^|[-/])prod(uction)?$", re.I)
SPRINT = "customfield_10020"
DEVELOPMENT = "customfield_10000"
JIRA_MR_COUNT = re.compile(r"pullrequest=\{[^}]*stateCount=(\d+)")
FIELDS = f"summary,status,priority,issuetype,parent,assignee,description,{SPRINT},{DEVELOPMENT}"


class CommandError(Exception):
    pass


def run_json(cmd, env=None, ok_codes=(0,)):
    # stdout only: twg and glab write progress and warnings to stderr, which breaks JSON parsing.
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if result.returncode not in ok_codes:
        raise CommandError(f"{' '.join(cmd[:4])} exited {result.returncode}: {result.stderr.strip()}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise CommandError(f"{' '.join(cmd[:4])} printed no JSON ({error}): {result.stderr.strip()}") from None


def twg(*args, ok_codes=(0,)):
    # TWG_AGENT_DEFAULTS switches the output to YAML, whatever -o says.
    env = {k: v for k, v in os.environ.items() if k != "TWG_AGENT_DEFAULTS"}
    return run_json(["twg", *args, "-o", "json"], env, ok_codes)


def query_tickets(jql):
    issues, cursor = [], []
    while True:
        page = twg("jira", "workitem", "query", "--jql", jql, "--fields", f"summary,{SPRINT}",
                   "-n", "100", *cursor)
        issues += page["data"]["issues"]
        info = page.get("pageInfo") or {}
        if not info.get("hasNextPage") or not info.get("nextCursor"):
            return issues
        cursor = ["--after", info["nextCursor"]]


def parse_time(text):
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def load_ledger():
    return json.loads(LEDGER.read_text()) if LEDGER.exists() else {}


def window_start(ledger, since, now):
    if since:
        return parse_time(since)
    if ledger.get("last_run"):
        return parse_time(ledger["last_run"])
    return now - timedelta(days=FIRST_RUN_DAYS)


def keys_in(mr):
    return {k.upper() for k in KEY.findall(f"{mr['title']} {mr['source_branch']}")}


def suggest(mrs):
    if not mrs:
        return None
    waiting = [mr for mr in mrs if mr["state"] == "opened"]
    if any(mr["draft"] for mr in waiting):
        return "In Progress"
    if waiting:
        return "In Review"
    states = [mr["deploy"] for mr in mrs]
    if "unknown" in states:
        return None
    return "Ready to Deploy" if "waiting" in states else "Done"


def api(path):
    for attempt_left in (1, 0):
        try:
            return run_json(["glab", "api", path])
        except CommandError:
            if not attempt_left:
                raise


def pages(path):
    page = 1
    while True:
        batch = api(f"{path}&per_page=100&page={page}")
        yield from batch
        if len(batch) < 100:
            return
        page += 1


def in_group(mr):
    return mr["references"]["full"].startswith(WORK["gitlab_group"] + "/")


def my_mrs(now):
    """All my open MRs, and those merged in the last HISTORY_DAYS."""
    mine = "merge_requests?scope=created_by_me"
    edges = [now - timedelta(days=d) for d in range(0, HISTORY_DAYS + 1, 15)]
    paths = [f"{mine}&state=opened"] + [
        f"{mine}&state=merged&updated_after={quote(old.isoformat())}"
        f"&updated_before={quote(new.isoformat())}" for new, old in zip(edges[:-1], edges[1:], strict=True)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        batches = list(pool.map(lambda path: list(pages(path)), paths))
    return {mr["references"]["full"]: mr for batch in batches for mr in batch if in_group(mr)}


def search_mrs(key):
    base = (f"groups/{quote(WORK['gitlab_group'], safe='')}/merge_requests?scope=all"
            f"&non_archived=false&search={quote(key)}")
    return [mr for state in ("merged", "opened") for mr in pages(f"{base}&state={state}")
            if key in keys_in(mr)]


def in_window(mr, since):
    # A comment also updates an old MR, so the merge date decides.
    return mr["state"] == "opened" or parse_time(mr["merged_at"]) >= since


def branches_without_mr(since, me, mrs):
    known = {(mr["project_id"], mr["source_branch"]) for mr in mrs}
    found = {}
    # The events filter excludes the day it names.
    after = (since - timedelta(days=1)).date().isoformat()
    for event in pages(f"users/{me['id']}/events?action=pushed&after={after}"):
        push = event.get("push_data") or {}
        spot = (event["project_id"], push.get("ref"))
        if (push.get("ref_type") != "branch" or push.get("action") == "removed"
                or spot in known or spot[1] in MAIN_BRANCHES
                or parse_time(event["created_at"]) < since):
            continue
        found.setdefault(spot, {"project_id": spot[0], "branch": spot[1],
                                "last_commit": push.get("commit_title"),
                                "pushed_at": event["created_at"]})

    def never_had_mr(spot):
        return not api(f"projects/{spot[0]}/merge_requests?state=all"
                       f"&source_branch={quote(spot[1], safe='')}")

    with ThreadPoolExecutor(max_workers=6) as pool:
        return [found[spot] for spot, keep in zip(found, pool.map(never_had_mr, found), strict=True)
                if keep]


def prod_deploy(project_id):
    """The newest successful prod deploy, {} when there never was one, None when there is no prod."""
    envs = pages(f"projects/{project_id}/environments?states=available")
    newest = []
    for env in (e["name"] for e in envs if PROD_ENV.search(e["name"])):
        newest += api(
            f"projects/{project_id}/deployments?environment={quote(env)}&status=success"
            "&order_by=updated_at&sort=desc&per_page=1") or [{}]
    return max(newest, key=lambda d: d.get("updated_at", "")) if newest else None


def deploy_state(mr, prod):
    if mr["state"] != "merged":
        return None
    if isinstance(prod, Exception):
        return "unknown"
    if prod is None:
        return "no prod environment"
    sha = mr.get("merge_commit_sha") or mr.get("squash_commit_sha") or mr.get("sha")
    if not prod or not sha:
        return "waiting"
    try:
        base = api(
            f"projects/{mr['project_id']}/repository/merge_base?refs[]={sha}&refs[]={prod['sha']}")
    except CommandError:
        return "unknown"
    return "in prod" if base["id"] == sha else "waiting"


def get_tickets(keys):
    """Tickets by key, and the current key of every key asked for. A ticket that moved project
    answers to its old key too, and a key that is no ticket, such as CVE-2026, is left out."""
    found, current, keys = {}, {}, sorted(keys)
    for start in range(0, len(keys), 50):
        data = read_workitems(keys[start:start + 50])
        # twg wraps the tickets in items only when it was asked for more than one.
        items = data["items"] if "items" in data else [
            {"ok": True, "input": keys[start], "data": data[0]}]
        for item in (i for i in items if i.get("ok")):
            found[item["data"]["key"]] = item["data"]
            current[item["input"]] = item["data"]["key"]
    return found, current


def read_workitems(keys):
    # twg exits 3 when some keys are not tickets, and still prints the ones it found.
    return twg("jira", "workitem", "get", *keys, "--fields", FIELDS, ok_codes=(0, 3))["data"]


def plain_text(node):
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(plain_text(n) for n in node)
    if not isinstance(node, dict):
        return ""
    text = node.get("text", "") + plain_text(node.get("content"))
    return text + "\n" if node.get("type") in {"paragraph", "heading", "listItem"} else text


def jira_mr_count(issue):
    match = JIRA_MR_COUNT.search(issue.get(DEVELOPMENT) or "")
    return int(match.group(1)) if match else 0


def describe_ticket(issue, mrs, account_id):
    status, assignee = issue.get("status") or {}, issue.get("assignee") or {}
    return {
        "key": issue["key"],
        "summary": issue.get("summary"),
        "type": (issue.get("issuetype") or {}).get("name"),
        "status": status.get("name"),
        "suggested": suggest(mrs),
        "priority": (issue.get("priority") or {}).get("name"),
        "parent": (issue.get("parent") or {}).get("key"),
        "assignee": assignee.get("displayName"),
        "mine": bool(assignee) and assignee.get("accountId") == account_id,
        "sprints": [f"{s['name']} ({s['state']})" for s in issue.get(SPRINT) or []],
        "description": plain_text(issue.get("description")).strip(),
        "jira_mr_count": jira_mr_count(issue),
        "mrs": sorted(mrs, key=lambda m: m["merged_at"] or "9"),
    }


def active_sprint(issues):
    active = [s for i in issues for s in i.get(SPRINT) or [] if s["state"] == "active"]
    if not active:
        return None
    top = Counter(s["id"] for s in active).most_common(1)[0][0]
    sprint = next(s for s in active if s["id"] == top)
    return {k: sprint.get(k) for k in ("id", "name", "startDate", "endDate")}


def attempt(errors, label, call, *args):
    try:
        return call(*args)
    except CommandError as error:
        errors.append({"lookup": label, "error": str(error)})
        return error


def gather(since_arg):
    now, ledger, errors = datetime.now(timezone.utc), load_ledger(), []
    since = window_start(ledger, since_arg, now)
    links = ledger.get("links", {})
    me = api("user")
    account_id = twg("whoami")["data"]["accountId"]
    day = since.date().isoformat()
    mine = query_tickets(
        "assignee = currentUser() AND (statusCategory != Done "
        f"OR statusCategoryChangedDate >= '{day}')")
    sprint = active_sprint(query_tickets(
        f"project = {WORK['team_jira_project']} AND sprint in openSprints()"))

    by_ref = my_mrs(now)
    named = {ref: keys_in(mr) or {links.get(ref)} - {None} for ref, mr in by_ref.items()}
    recent = {ref for ref, mr in by_ref.items() if in_window(mr, since)}
    issues, current = get_tickets({i["key"] for i in mine} | {k for ref in recent for k in named[ref]})
    named = {ref: {current.get(k, k) for k in keys} for ref, keys in named.items()}
    per_key = {key: {ref for ref in named if key in named[ref]} for key in issues}

    # GitLab rate-limits its search, so it runs only where Jira counts more MRs than mine.
    short = [key for key, issue in issues.items()
             if jira_mr_count(issue) > len(per_key[key])
             and (issue.get("issuetype") or {}).get("name") != "Epic"]
    failed = set()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for key, found in zip(short, pool.map(
                lambda key: attempt(errors, key, search_mrs, key), short), strict=True):
            if isinstance(found, Exception):
                failed.add(key)
                continue
            for mr in found:
                by_ref.setdefault(mr["references"]["full"], mr)
                per_key[key].add(mr["references"]["full"])
        used = recent.union(*per_key.values())
        by_ref = {ref: mr for ref, mr in by_ref.items() if ref in used}
        projects = {mr["project_id"] for mr in by_ref.values() if mr["state"] == "merged"}
        prods = dict(zip(projects, pool.map(
            lambda p: attempt(errors, f"project {p}", prod_deploy, p), projects), strict=True))
        deploys = dict(zip(by_ref, pool.map(
            lambda mr: deploy_state(mr, prods.get(mr["project_id"])), by_ref.values()), strict=True))

    def describe_mr(ref):
        mr = by_ref[ref]
        return {"ref": ref, "title": mr["title"], "url": mr["web_url"], "state": mr["state"],
                "draft": mr["draft"], "author": mr["author"]["username"],
                "merged_at": mr.get("merged_at"), "target": mr["target_branch"],
                "deploy": deploys[ref],
                "last_prod_deploy": (prods.get(mr["project_id"]) or {}).get("updated_at")
                if deploys[ref] == "waiting" else None}

    tickets = []
    for key, issue in issues.items():
        entry = describe_ticket(issue, [describe_mr(r) for r in per_key[key]], account_id)
        if key in failed:
            entry["suggested"] = None
        tickets.append(entry)
    pushes = attempt(errors, "pushes", branches_without_mr, since, me, list(by_ref.values()))
    return {
        "gathered_at": now.isoformat(), "since": since.isoformat(), "active_sprint": sprint,
        "tickets": tickets,
        "no_ticket": [describe_mr(ref) for ref in sorted(recent) if not named[ref] & set(issues)],
        "branches": pushes if isinstance(pushes, list) else [],
        "errors": errors,
    }


def record(at, links):
    ledger = load_ledger()
    ledger["last_run"] = parse_time(at).isoformat()
    ledger.setdefault("links", {}).update(link.split("=", 1) for link in links)
    LEDGER.write_text(json.dumps(ledger, indent=2) + "\n")
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("gather").add_argument("--since")
    recorder = commands.add_parser("record")
    recorder.add_argument("--at", required=True, help="gathered_at of the run that was applied")
    recorder.add_argument("--link", action="append", default=[], metavar="MR_REF=KEY")
    args = parser.parse_args()
    result = gather(args.since) if args.command == "gather" else record(args.at, args.link)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
