"""Rank up to two eligible team reviewers for a GitLab project."""

import argparse
import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import work_config
from glab_read import glab, pages


def reviewers(project):
    team = work_config.load("team_id")["team_id"]
    (roster,) = [t for t in work_config.load_directory()["teams"] if t["id"] == team]
    me = glab("user")["username"]
    if not isinstance(me, str) or not me.strip():
        raise ValueError("Missing authenticated username")
    eligible = {}
    for member in roster["members"]:
        handle = member.get("gitlab")
        if (
            handle
            and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", handle)
            and handle.lower() != me.lower()
        ):
            eligible.setdefault(handle.lower(), handle)
    if not eligible:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=90)
    path = f"projects/{quote(project, safe='')}/merge_requests?state=merged&updated_after={quote(cutoff.isoformat())}"
    counts = Counter(
        mr["author"]["username"].lower()
        for mr in pages(glab, path)
        if datetime.fromisoformat(mr["merged_at"]) >= cutoff
    )
    ranked = sorted(eligible, key=lambda name: (-counts[name], name))
    return [{"username": eligible[name], "merged": counts[name]} for name in ranked[:2]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="full namespace/project path")
    try:
        print(json.dumps(reviewers(parser.parse_args().project)))
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError):
        parser.exit(1, "Cannot verify roster, identity or merged MR history\n")
