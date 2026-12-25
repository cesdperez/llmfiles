#!/usr/bin/env python3
"""Say which package versions are too young to install, from the registry's own dates.

Usage: release-age.py <npm|crates> [--days 3] <name>@<version>...
       ... | release-age.py <npm|crates>        one name@version per line

Emits JSON on stdout: {"days", "young": [...], "old": [...], "unknown": [...]}, each entry with
"package" and "published". Treat "unknown" as young: the registry did not confirm a date.
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

# crates.io refuses a request without a User-Agent.
HEADERS = {"User-Agent": "release-age-check"}


def fetch(url):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def npm_date(name, version):
    return fetch(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}")["time"][version]


def crates_date(name, version):
    quoted = f"{urllib.parse.quote(name)}/{urllib.parse.quote(version)}"
    return fetch(f"https://crates.io/api/v1/crates/{quoted}")["version"]["created_at"]


REGISTRIES = {"npm": npm_date, "crates": crates_date}


def published(registry, package):
    name, _, version = package.rpartition("@")
    try:
        date = REGISTRIES[registry](name, version)
        return datetime.fromisoformat(date.replace("Z", "+00:00"))
    except (OSError, KeyError, ValueError) as error:
        print(f"{package}: {error!r}", file=sys.stderr)
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("registry", choices=REGISTRIES)
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--days", type=float, default=3)
    args = parser.parse_args()
    packages = sorted(set(args.packages or sys.stdin.read().split()))
    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    result = {"days": args.days, "young": [], "old": [], "unknown": []}
    with ThreadPoolExecutor(max_workers=4) as pool:
        dates = pool.map(lambda package: published(args.registry, package), packages)
        for package, date in zip(packages, dates, strict=True):
            group = "unknown" if date is None else "young" if date > cutoff else "old"
            result[group].append({"package": package, "published": date and date.isoformat()})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
