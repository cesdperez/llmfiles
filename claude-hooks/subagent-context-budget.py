#!/usr/bin/env python3
"""Report measured context usage once per session or subagent at its warning threshold."""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript_tail  # noqa: E402

WARN_TOKENS = int(os.environ.get("SUBAGENT_CONTEXT_WARN_TOKENS", "100000"))
MAIN_WARN_TOKENS = int(os.environ.get("MAIN_CONTEXT_WARN_TOKENS", "120000"))
MARKER_DIR = Path(tempfile.gettempdir()) / "claude-subagent-context-budget"


def transcript_path(event):
    if not event.get("agent_id"):
        return Path(event["transcript_path"]).expanduser()
    return transcript_tail.subagent_transcript(event)


def context_tokens(transcript):
    for entry in reversed(list(transcript_tail.tail_entries(transcript))):
        message = entry.get("message")
        usage = message.get("usage") if isinstance(message, dict) else None
        if not usage:
            continue
        tokens = (
            usage.get("input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0)
        )
        # An API error entry carries all-zero usage; the real count is on the turn before.
        if tokens:
            return tokens
    return 0


def run(event):
    if not event.get("transcript_path"):
        return
    agent_id = event.get("agent_id")

    marker = MARKER_DIR / f"{event.get('session_id', '')}-{agent_id or 'main'}"
    if marker.exists():
        return

    transcript = transcript_path(event)
    if transcript is None or not transcript.exists():
        return
    tokens = context_tokens(transcript)
    if tokens < (WARN_TOKENS if agent_id else MAIN_WARN_TOKENS):
        return

    MARKER_DIR.mkdir(exist_ok=True)
    marker.touch()
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": f"Context usage is {tokens} input tokens including cache.",
        }
    }))


if __name__ == "__main__":
    try:
        run(json.load(sys.stdin))
    except Exception:
        # A broken budget check must never block the tool call.
        pass
