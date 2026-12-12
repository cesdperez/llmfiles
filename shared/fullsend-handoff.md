# Handoff to a new worktree

Hand the run off when the arguments ask for another worktree, or when this session runs in
Orca at a hub, as `~/llmfiles/shared/meta-hub.md` defines it. A run that works from this
chat in another worktree leaves that worktree's card with no chat, so the new card gets
its own session instead. Ask no intake questions here: the new session asks them.

At a hub, the worktree is for the repo the task changes most, registered first as
`~/llmfiles/shared/orca-fleet.md` describes. Run `git fetch origin` in it, then:

```bash
orca worktree create --repo path:<repo root> --name <slug> --parent-worktree current \
  --base-branch origin/<base> [--reference <JIRA-KEY>] --agent claude --surface chat --json \
  --prompt "/fullsend <task source> <endpoint phrase> [fix leftovers] [unattended]

<everything this conversation agreed about the task, and the other repos it touches>"
```

The new session sees only the prompt, so it carries every decision made here. Reply with
the worktree name and end the run.
