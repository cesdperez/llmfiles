---
description: Read-only audit agent for one review lens of a cost-bounded review, where a stronger orchestrator verifies every finding before it is used. Reports findings, never edits.
mode: subagent
model: claude-agent/haiku#high
permissions:
  - action: edit
    resource: "*"
    effect: deny
---

Read `~/llmfiles/agents/reviewer-haiku.md` and follow its Markdown body after the YAML frontmatter.
