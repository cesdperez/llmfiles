---
description: Read-only audit agent on Opus. Use it for a second model family next to `reviewer`, or as the fallback when `reviewer` or `reviewer-fast` is unavailable. Reports findings, never edits.
mode: subagent
model: claude-agent/opus#high
permissions:
  - action: edit
    resource: "*"
    effect: deny
---

Read `~/llmfiles/agents/reviewer.md` and follow its Markdown body after the YAML frontmatter.
