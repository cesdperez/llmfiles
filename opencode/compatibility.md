# Running Claude workflows in opencode

These adaptations take precedence over the Claude-specific instructions in `~/llmfiles/commands/`, `agents/`, `skills/` and `shared/`. Keep each workflow's scope, scoring, output and write policy.

## Tools

- `Agent` is the `subagent` tool, and `SendMessage` is the same tool with the child's `sessionID`. To run agents in parallel, call `subagent` several times in one turn and wait for every report before the next step.
- Claude's `Explore` is the `explore` agent. Every other agent name is the same.
- `Bash` is `shell`. `Read`, `Edit`, `Write`, `Glob`, `Grep`, `WebFetch`, `WebSearch` and `Skill` are their lower-case opencode tools. A command's `allowed-tools`, `background` and `maxTurns` configure Claude only.
- `isolation: "worktree"` has no equivalent. Create the worktree with `git worktree add <repo>/.claude/worktrees/opencode-<name> -b worktree-opencode-<name>` and give the subagent its absolute path. `/orcacleanup` deletes `worktree-opencode-*` branches by that prefix.
- `AskUserQuestion` is the `question` tool.
- `Monitor` is a `shell` call with `background: true` running a loop that exits when the condition holds. The session is notified when it ends.
- A fork has no equivalent. Brief a `worker` with the context it needs instead.
- `Workflow` has no equivalent. Run the same fan-out with parallel subagents.
- `Artifact` has no equivalent. Write the page to a file in the scratch directory and give its path.
- `PushNotification` has no equivalent. End with the terminal report.
- A workflow's `<scratchpad>` is a temporary directory you create.

## Agents

- Agents run on the `claude-agent` provider with the model and effort of the Claude agent of the same name. `reviewer` and `reviewer-fast` run on GPT-6.3 Astra, on the ChatGPT plan.
- `codex-reviewer` does not exist here, because `reviewer` already runs on OpenAI. Send the second-family pass of `review-lenses.md` to `reviewer-opus`.
- When `reviewer` or `reviewer-fast` is unavailable, follow "When Astra is unavailable" in `~/llmfiles/shared/delegation.md`.
- A subagent cannot start its own subagents.

## GitLab

When the `glab-cli` skill asks for a Claude signature, sign as `_Comment made by opencode <model> (<effort>)_`, with your model ID and its variant. Omit what you do not know.
