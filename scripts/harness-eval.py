#!/usr/bin/env python3
"""Replay each case with one rule disabled and enabled, using a trusted runner."""

import argparse
import json
import math
import subprocess
import time
from pathlib import Path


def labels(values):
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError("expected a list of labels")
    if len(set(values)) != len(values):
        raise ValueError("duplicate label")
    return set(values)


def validate(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError("expected a nonempty case list")
    labels([case["id"] for case in cases])
    for case in cases:
        if not case["task"] or not labels(case["checks"]):
            raise ValueError("each case needs a task and acceptance checks")
        labels(case["bugs"])


def metrics(case, row):
    missing = set(case["checks"]) - labels(row["passed"])
    if set(row["passed"]) - set(case["checks"]):
        raise ValueError("unknown check")
    cost = row["cost_usd"]
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("expected nonnegative cost or null")
    telemetry = {key: row.get(key) for key in ("cache_read", "cache_write", "peak_ctx")}
    if any(v is not None and (type(v) is not int or v < 0) for v in telemetry.values()):
        raise ValueError("expected nonnegative token counts or null")
    return {
        **telemetry,
        "completed": int(not missing),
        "missed_bugs": len(set(case["bugs"]) - labels(row["found"])),
        "failed_checks": len(missing),
        "cost_usd": cost,
        "duration_s": row["duration_s"],
    }


def score(case, before, after):
    off = metrics(case, before)
    on = metrics(case, after)
    lost = sorted(set(before["passed"]) - set(after["passed"]))
    return {"id": case["id"], "off": off, "on": on, "lost_checks": lost,
            "new_misses": sorted(set(case["bugs"]) & (set(before["found"]) - set(after["found"])))}


def run(command, case, rule, enabled):
    request = {"id": case["id"], "task": case["task"], "rule": rule, "enabled": enabled}
    start = time.monotonic()
    result = subprocess.run(command, input=json.dumps(request), text=True, stdout=subprocess.PIPE, check=True)
    elapsed = time.monotonic() - start
    return {**json.loads(result.stdout), "duration_s": elapsed}


def totals(pairs, mode):
    result = {}
    for key in pairs[0][mode]:
        values = [pair[mode][key] for pair in pairs]
        aggregate = max if key == "peak_ctx" else sum
        result[key] = None if None in values else aggregate(values)
    return result


def compare(cases, rule, command):
    validate(cases)
    pairs = []
    for index, case in enumerate(cases):
        order = (True, False) if index % 2 else (False, True)
        rows = {enabled: run(command, case, rule, enabled) for enabled in order}
        pairs.append(score(case, rows[False], rows[True]))
    off, on = totals(pairs, "off"), totals(pairs, "on")
    delta = {key: None if None in (off[key], on[key]) else on[key] - off[key] for key in off}
    delta["regressions"] = sum(len(pair["lost_checks"]) for pair in pairs)
    return {"rule": rule, "off": off, "on": on, "delta": delta, "pairs": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("rule")
    parser.add_argument("runner", nargs="+")
    args = parser.parse_args()
    try:
        report = compare(json.loads(args.cases.read_text()), args.rule, args.runner)
    except (OSError, KeyError, TypeError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
