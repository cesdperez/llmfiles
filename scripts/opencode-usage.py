#!/usr/bin/env python3
"""Tokens, outcomes and wall time of opencode sessions, by agent and model.

Usage: opencode-usage.py [--since 7d|24h|YYYY-MM-DD]

Reads the opencode session API and prints JSON. The default window is 7 days.
"""

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone


def opencode_get(path):
    result = subprocess.run(["opencode", "api", "GET", path], capture_output=True, text=True)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        sys.exit(f"cannot read opencode {path}: {result.stdout or result.stderr}".strip())


def since(value):
    unit = {"h": "hours", "d": "days"}.get(value[-1:])
    try:
        if unit:
            return datetime.now(timezone.utc) - timedelta(**{unit: float(value[:-1])})
        moment = datetime.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected 7d, 24h or an ISO date") from error
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def ratio(part, whole):
    return round(part / whole, 2) if whole else None


def average(values):
    return round(sum(values) / len(values), 1) if values else None


def sessions_since(start):
    cutoff = start.timestamp() * 1000
    cursor = None
    while True:
        page = opencode_get("/api/session?limit=200" + (f"&cursor={cursor}" if cursor else ""))
        for data in page.get("data", []):
            # The list is sorted by last update, newest first.
            if data["time"]["updated"] < cutoff:
                return
            yield data
        cursor = (page.get("cursor") or {}).get("next")
        if not cursor or not page.get("data"):
            return


def usage(args):
    start = args.since or datetime.now(timezone.utc) - timedelta(days=7)
    groups = defaultdict(list)
    for data in sessions_since(start):
        model = data.get("model") or {}
        name = f"{model.get('providerID')}/{model.get('id')}" + (f"#{model['variant']}" if model.get("variant") else "")
        groups[(data.get("agent") or "unknown", name, model.get("providerID") or "unknown")].append(data)
    agents, providers = [], defaultdict(int)
    for (agent, model, provider), group in sorted(groups.items()):
        tokens = [data.get("tokens") or {} for data in group]
        fresh = sum(t.get("input", 0) + t.get("output", 0) + t.get("reasoning", 0) for t in tokens)
        providers[provider] += fresh
        outcomes = [data.get("outcome") for data in group]
        agents.append({
            "agent": agent, "model": model, "sessions": len(group),
            "failed": outcomes.count("failed"), "interrupted": outcomes.count("interrupted"),
            "tokens": fresh,
            "cache_read": sum((t.get("cache") or {}).get("read", 0) for t in tokens),
            "avg_wall_s": average([((data["time"].get("idle") or data["time"]["updated"]) - data["time"]["created"]) / 1000 for data in group]),
        })
    total = sum(providers.values())
    print(json.dumps({
        "since": start.isoformat(timespec="seconds"),
        "agents": sorted(agents, key=lambda entry: -entry["tokens"]),
        "provider_token_split": {name: {"tokens": tokens, "share": ratio(tokens, total)} for name, tokens in sorted(providers.items())},
    }, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", type=since)
    usage(parser.parse_args())


if __name__ == "__main__":
    main()
