"""Synthetic policy simulation. No model calls, writes or billing data."""

import json
import sys

request = json.load(sys.stdin)
if request["rule"] != "retain-uncertain":
    sys.exit("unsupported fixture rule")

task = request["task"]
local = task["scope"] == "local"
found = [name for name, state in task["candidates"].items() if state == "confirmed"]
if local and request["enabled"]:
    found.extend(name for name, state in task["candidates"].items() if state == "uncertain")

if local:
    checks = {"discard-refuted": "double-write" not in found, "check-stale-cache": "stale-cache" in found}
else:
    checks = {"evidence-only": "stale-cache" not in found, "report-guard": "missing-guard" in found}
print(json.dumps({"passed": [k for k, ok in checks.items() if ok], "found": found, "cost_usd": None}))
