"""Org-specific settings, kept out of the public repo in an untracked file.

Copy local.example/work.json to local/work.json and fill it in, or point
LLMFILES_WORK_CONFIG at another path.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "local" / "work.json"

# GitLab projects the review queue and /glablitereview leave alone.
EXCLUDED_REVIEW_PROJECTS = ("acme/web/specs",)


def load(*required):
    path = Path(os.environ.get("LLMFILES_WORK_CONFIG", DEFAULT_PATH)).expanduser()
    try:
        config = json.loads(path.read_text())
    except FileNotFoundError:
        sys.exit(f"missing {path}. Copy local.example/work.json there and fill it in.")
    missing = [key for key in required if not config.get(key)]
    if missing:
        sys.exit(f"{path} lacks: {', '.join(missing)}")
    return config


def load_directory():
    work = load("platform_directory")
    # Ruby ships with macOS and parses YAML in its stdlib; Python does not.
    path = Path(work["platform_directory"]).expanduser()
    script = "puts JSON.generate(YAML.load_file(ARGV[0]))"
    out = subprocess.run(
        ["ruby", "-ryaml", "-rjson", "-e", script, str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)
