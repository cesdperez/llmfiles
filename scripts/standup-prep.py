"""Collect one team's GitLab evidence since a UTC date, sharing project and MR lookups."""

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import work_config

READ_ERRORS = (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, StopIteration)


def glab(path):
    result = subprocess.run(["glab", "api", path], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(result.stdout)


def pages(api, path):
    separator = "&" if "?" in path else "?"
    page = 1
    while True:
        rows = api(f"{path}{separator}per_page=100&page={page}")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("expected a list")
        yield from rows
        if len(rows) < 100:
            return
        page += 1


def recent(stamp, start):
    return datetime.fromisoformat(stamp).astimezone(timezone.utc).date() >= start


def history(api, handle, start):
    member = {"events": [], "fallback": [], "gaps": []}
    name = quote(handle, safe="")
    source = "user lookup"
    try:
        users = api(f"users?username={name}")
        uid = next(u["id"] for u in users if str(u["username"]).casefold() == handle.casefold())
        member["id"] = uid
        source = "events"
        events = pages(api, f"users/{uid}/events?after={start - timedelta(days=1)}")
        for event in events:
            if event.get("project_id") and recent(event["created_at"], start):
                member["events"].append(event)
        if not member["events"]:
            source = "authored MRs"
            path = f"merge_requests?scope=all&author_username={name}&updated_after={start}T00:00:00Z"
            for mr in pages(api, path):
                member["fallback"].append((mr["project_id"], mr["iid"]))
    except READ_ERRORS:
        member["gaps"].append(source)
    return member


def batch(keys, read):
    def attempt(key):
        try:
            return read(key)
        except READ_ERRORS:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(keys, pool.map(attempt, keys), strict=True))


def select_group(member, projects, group):
    def included(pid):
        path = projects[pid]
        if not path:
            member["gaps"].append(f"project {pid}")
        return path and path.startswith(group.rstrip("/") + "/")

    events = []
    for event in member["events"]:
        pid = event["project_id"]
        if not included(pid):
            continue
        note = event.get("note") or {}
        row = {"repo": projects[pid], "at": event["created_at"], "action": event.get("action_name"),
               "push": event.get("push_data"), "comment": note.get("body")}
        if event.get("target_type") == "MergeRequest":
            row["mr"] = (pid, event.get("target_iid"))
        elif note.get("noteable_type") == "MergeRequest":
            row["mr"] = (pid, note.get("noteable_iid"))
        else:
            row["title"] = event.get("target_title")
        events.append(row)
    member["events"] = events
    member["fallback"] = [key for key in member["fallback"] if included(key[0])]


def mr_path(key):
    pid, iid = key
    return f"projects/{pid}/merge_requests/{iid}"


def fallback_activity(api, key, uid, start):
    path = mr_path(key)
    commits = [{"title": c["title"], "author": c.get("author_name"), "sha": c.get("id")}
               for c in pages(api, path + "/commits") if recent(c["committed_date"], start)]
    notes = [n["body"] for n in pages(api, path + "/notes")
             if n["author"]["id"] == uid and not n.get("system") and recent(n["created_at"], start)]
    return {"commits": commits, "notes": notes}


def reference(key):
    return f"{key[0]}!{key[1]}"


def collect(handles, start, group, api=glab):
    members = batch(dict.fromkeys(handles), lambda h: history(api, h, start))
    ids = {e["project_id"] for m in members.values() for e in m["events"]}
    ids.update(pid for m in members.values() for pid, _ in m["fallback"])
    projects = batch(ids, lambda pid: api(f"projects/{pid}")["path_with_namespace"])
    for member in members.values():
        select_group(member, projects, group)

    def detail(key):
        if not key[1]:
            raise ValueError("missing MR number")
        mr = api(mr_path(key))
        if not isinstance(mr, dict):
            raise ValueError("expected an MR")
        fields = ("web_url", "source_branch", "target_branch", "created_at", "merged_at", "draft")
        return {"repo": projects[key[0]], "title": mr["title"], "state": mr["state"],
                "merged_by": (mr.get("merge_user") or mr.get("merged_by") or {}).get("username"),
                **{field: mr.get(field) for field in fields}}

    fallback = {key: m["id"] for m in members.values() for key in m["fallback"]}
    keys = {e["mr"] for m in members.values() for e in m["events"] if "mr" in e}
    details = batch(keys | fallback.keys(), detail)
    activity = batch(fallback, lambda k: fallback_activity(api, k, fallback[k], start))
    mrs = {reference(key): mr for key, mr in details.items() if mr}
    for member in members.values():
        refs = set()
        for event in member["events"]:
            if "mr" in event:
                event["mr"] = reference(event["mr"])
                refs.add(event["mr"])
        member["fallback"] = {reference(key): activity[key] for key in member["fallback"]}
        for ref, evidence in member["fallback"].items():
            refs.add(ref)
            if evidence is None:
                member["gaps"].append(f"commits or notes {ref}")
        member["gaps"].extend(f"MR {ref}" for ref in refs - mrs.keys())
        member["gaps"] = sorted(set(member["gaps"]))
    return {"start": str(start), "members": members, "mrs": mrs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("handles", nargs="+")
    args = parser.parse_args()
    group = work_config.load("gitlab_group")["gitlab_group"]
    print(json.dumps(collect(args.handles, args.start, group)))


if __name__ == "__main__":
    main()
