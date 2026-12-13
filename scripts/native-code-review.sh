#!/usr/bin/env bash
# Usage: native-code-review.sh <worktree> <base-sha> <head-sha> <out-dir>
# Runs Claude Code's built-in /code-review on Haiku over base..head, read-only, and writes
# <out>/code-review.txt (the report), <out>/code-review.json (the CLI result with its cost)
# and <out>/code-review.done when it finishes, whether it succeeded or not.
# The diff is untrusted, so Bash gets no allow rule: only the read-only commands Claude Code
# approves on its own run, inside the worktree. A prefix rule such as Bash(git diff:*) would
# also allow `git diff --output=<any file>`.
set -uo pipefail

wt=$1 base=$2 head=$3 out=$4

# A parent Claude session exports its own subagent model, which would override haiku here.
unset CLAUDECODE CLAUDE_CODE_SUBAGENT_MODEL CLAUDE_CODE_SESSION_ID CLAUDE_CODE_CHILD_SESSION
export CLAUDE_CODE_SUBAGENT_MODEL=haiku

cd "$wt" || {
  echo "worktree missing: $wt" >"$out/code-review.txt"
  touch "$out/code-review.done"
  exit 1
}

timeout --foreground 900 claude -p --model haiku --effort high --no-session-persistence \
  --restricted --strict-mcp-config --tools 'Agent,Skill,Read,Bash' \
  --permission-mode dontAsk \
  --output-format json -- "/code-review high ${base}..${head}" \
  >"$out/code-review.json" 2>"$out/code-review.err"
status=$?

python3 - "$out" <<'EOF'
import json, sys, pathlib
out = pathlib.Path(sys.argv[1])
try:
    result = json.loads((out / "code-review.json").read_text())
    if isinstance(result, list):
        result = next(item for item in reversed(result) if item.get("type") == "result")
        (out / "code-review.json").write_text(json.dumps(result))
    text = result.get("result") or ""
    if result.get("is_error") or not text:
        text = f"native review failed: {text or 'empty result'}"
except Exception as error:
    text = f"native review failed: {error}\n" + (out / "code-review.err").read_text()[-2000:]
(out / "code-review.txt").write_text(text)
EOF
touch "$out/code-review.done"
exit $status
