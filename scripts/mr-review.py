"""Prepare and claim an isolated GitLab checkout or reuse a complete clean review."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from glab_read import glab, pages

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def refresh(out, project, iid):
    require(out.is_dir() and not out.stat().st_mode & 0o077, "Expected private review directory")
    metadata, discussions = out / "mr.json", out / "notes.json"
    metadata.unlink(missing_ok=True)
    discussions.unlink(missing_ok=True)
    path = f"projects/{quote(project, safe='')}/merge_requests/{iid}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(glab, path)
        notes = list(pages(glab, path + "/discussions"))
        mr = future.result()
    require(mr["iid"] == iid and mr["web_url"] == f"https://gitlab.com/{project}/-/merge_requests/{iid}",
            "Wrong project or MR")
    require(mr["state"] in ("opened", "closed", "merged"), "Unexpected MR state")
    require(all(isinstance(d.get("notes"), list) and d["notes"] for d in notes), "Incomplete discussions")
    discussions.write_text(json.dumps(notes))
    metadata.write_text(json.dumps(mr))
    return {"state": mr["state"], "discussions": len(notes)}


def identity(mr, project, iid):
    url = f"https://gitlab.com/{project}/-/merge_requests/{iid}"
    require(mr["web_url"] == url and mr["iid"] == iid and mr["state"] == "opened",
            "Wrong project, MR or state")
    head, base = mr["sha"], mr["diff_refs"]["base_sha"]
    require(head == mr["diff_refs"]["head_sha"] and
            all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (head, base)), "Invalid diff refs")
    target = "refs/heads/" + mr["target_branch"]
    subprocess.run(["git", "check-ref-format", target], check=True)
    return head, base, target


def prepare(out, clone, iid, head, base, target):
    wt = out / "head"
    remote = git(clone, "remote", "get-url", "origin")
    git(out, "clone", "--quiet", "--shared", "--no-checkout", "--", clone.resolve(), wt)
    git(wt, "fetch", "-q", "--no-tags", "--", remote,
        f"refs/merge-requests/{iid}/head:refs/review/head", f"{target}:refs/review/target")
    require(git(wt, "rev-parse", "refs/review/head") == head, "MR moved during fetch")
    require(git(wt, "merge-base", head, "refs/review/target") == base, "Stale merge base")
    git(wt, "checkout", "--quiet", "--detach", head)
    subprocess.run([sys.executable, ROOT / "scripts/review-diff.py", "--base", base, "--out", out],
                   cwd=wt, check=True, stdout=subprocess.DEVNULL)


def snapshot(out, project, iid, head, base, target):
    wt = out / "head"
    require(git(wt, "rev-parse", "HEAD") == head and not git(wt, "status", "--porcelain"),
            "Checkout changed")
    files = [hashlib.sha256((out / name).read_bytes()).hexdigest()
             for name in ("diff.patch", "anchors.tsv")]
    return digest([project, iid, head, base, target, git(wt, "rev-parse", "refs/review/target"), files])


def check_remote(wt, iid, head, target):
    clone = git(wt, "remote", "get-url", "origin")
    remote = git(clone, "remote", "get-url", "origin")
    ref = f"refs/merge-requests/{iid}/head"
    refs = git(wt, "ls-remote", "--exit-code", "--refs", "--", remote, ref, target)
    tips = {name: sha for sha, name in (line.split() for line in refs.splitlines())}
    require(tips.get(ref) == head, "MR head moved or unavailable")
    require(tips.get(target) == git(wt, "rev-parse", "refs/review/target"), "Target moved")


def review_key(out, stamp, mr, config):
    coverage = config["coverage"]
    require(config["path"] in ("fast", "lensed", "lite") and isinstance(coverage, list) and coverage
            and all(isinstance(item, str) and item for item in coverage)
            and len(set(coverage)) == len(coverage) and type(config["threshold"]) is int
            and config["reviewer"] and config["inputs"] and config["depth"], "Incomplete review plan")
    notes = read(out / "notes.json")
    require(isinstance(notes, list), "Missing discussions")
    policy = ["commands/glabsummary.md", "commands/glablensedreview.md", "commands/glablitereview.md",
              "agents/reviewer-haiku.md", "shared/review-lenses.md",
              "shared/glab-mr-context.md", "scripts/mr-review.py", "scripts/glab_read.py", "scripts/glablite.py", "local/glab-lens-bindings.md"]
    rules = [(ROOT / name).read_text() if (ROOT / name).exists() else None for name in policy]
    fields = ("title", "description", "source_branch", "labels", "draft", "diff_refs")
    return digest([stamp, config, rules, notes, {k: mr.get(k) for k in fields}])


def cache(args, out, stamp, mr):
    config = read(out / "config.json")
    key = review_key(out, stamp, mr, config)
    directory = Path.home() / ".cache/llmfiles/mr-reviews"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    entry = directory / digest([args.project, args.iid, config["path"]])
    pending = out / "pending"
    if args.operation == "check":
        pending.unlink(missing_ok=True)
        if not (args.force_full or args.requested) and entry.exists() and entry.read_bytes() == key.encode():
            check_remote(out / "head", args.iid, mr["sha"], "refs/heads/" + mr["target_branch"])
            return {"hit": True}
        # A forced rerun that fails must not leave the old clean verdict available.
        entry.unlink(missing_ok=True)
        pending.write_text(key)
        return {"hit": False}

    result = read(out / "result.json")
    expected = pending.read_text()
    pending.unlink()
    if (expected != key or result["status"] != "complete"
            or not isinstance(result["completed"], list)
            or sorted(result["completed"]) != sorted(config["coverage"])
            or type(result["findings"]) is not int or result["findings"] != 0):
        return {"stored": False}
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
        tmp.write(key.encode())
    os.replace(tmp.name, entry)
    return {"stored": True}


def run(args):
    out = args.out.resolve()
    if args.operation == "refresh":
        return refresh(out, args.project, args.iid)
    mr = read(out / "mr.json")
    head, base, target = identity(mr, args.project, args.iid)
    ready = out / "ready"
    claimed = out / "claimed"
    if args.operation == "prepare":
        require(args.clone, "Missing local mirror")
        prepare(out, args.clone, args.iid, head, base, target)
    elif args.operation == "claim":
        ready.rename(claimed)
    stamp = snapshot(out, args.project, args.iid, head, base, target)
    if args.operation == "prepare":
        ready.write_text(stamp)
    else:
        require((claimed if claimed.exists() else ready).read_text() == stamp, "Stale review context")
        if args.operation in ("claim", "record"):
            check_remote(out / "head", args.iid, head, target)
        if args.operation in ("check", "record"):
            return cache(args, out, stamp, mr)
    return {"head": head, "base": base, "checkout": str(out / "head")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("refresh", "prepare", "claim", "check", "record"))
    parser.add_argument("out", type=Path)
    parser.add_argument("project")
    parser.add_argument("iid", type=int)
    parser.add_argument("clone", nargs="?", type=Path)
    parser.add_argument("--force-full", action="store_true")
    parser.add_argument("--requested", action="store_true")
    try:
        print(json.dumps(run(parser.parse_args())))
    except subprocess.CalledProcessError as error:
        sys.exit(f"Review context unavailable: {error.cmd[0]} exited {error.returncode}")
    except (subprocess.TimeoutExpired, OSError, ValueError, TypeError, KeyError) as error:
        sys.exit(f"Review context unavailable: {error}")
