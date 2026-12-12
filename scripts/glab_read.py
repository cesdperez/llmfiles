"""Read GitLab REST objects and paginated collections through glab."""

import json
import subprocess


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
