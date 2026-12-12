"""Read the configured Orca board and map fullsend stages 0 through 8 to status IDs."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

DB = (
    Path.home()
    / "Library/Application Support/orca/profiles/local-default/profile-state.db"
)


def stage_ids(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        ((payload,),) = db.execute(
            "SELECT payload FROM profile_state_documents WHERE domain = 'ui'"
        )
    statuses = json.loads(payload)["workspaceStatuses"]
    ids = {s["id"] for s in statuses}
    stages = ["implement"] * 3 + ["review", "verify", "mr", "green", "green"]
    labels = {}
    for s in statuses:
        label = s["label"].casefold()
        labels[label] = s["id"] if label not in labels else None
    if all(labels.get(stage) for stage in stages):
        plan = [labels[stage] for stage in stages]
    else:
        plan = ["in-progress"] * 5 + ["in-review"] * 3
    return [status if status in ids else None for status in [*plan, "completed"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, nargs="?", default=DB)
    try:
        print(json.dumps(stage_ids(parser.parse_args().database)))
    except (sqlite3.Error, OSError, TypeError, KeyError, ValueError, AttributeError):
        parser.exit(1, "Orca board unavailable, omit --workspace-status\n")
