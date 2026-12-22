# llmfiles

This repo is to LLM coding assistants what [dotfiles](https://wiki.archlinux.org/title/Dotfiles) are to your shell, a single place to manage your configuration, symlinked wherever tools expect it. The name comes from there.

Manages Claude Code skills, commands, agents, and global instructions in one place.
Claude Code is the primary setup. Codex adaptations live under `codex/` and opencode
adaptations under `opencode/`. Both reuse the existing command bodies, agent instructions,
skills, and shared protocols.

[Agentic CLI registry](shared/agentic-clis.md) tracks CLI and companion-skill
upgrade recipes. Ask "upgrade all my CLIs" to run its maintenance procedure.

## Structure

```
llmfiles/
├── agents/
│   └── <agent-name>.md
├── skills/
│   └── <skill-name>/
│       ├── SKILL.md
│       └── references/
│           └── <topic>.md
├── commands/
│   └── <command-name>.md
├── claude-hooks/
│   ├── batch-reads-reminder.py
│   ├── subagent-context-budget.py
│   └── transcript_tail.py
├── hooks/
│   ├── pre-commit
│   └── check-repo.py
├── scripts/
│   └── <script-name>.py
├── local.example/
│   └── <settings file>
├── shared/
│   ├── CLAUDE.md
│   └── <protocol>.md
├── codex/
│   ├── AGENTS.md
│   ├── compatibility.md
│   ├── agents/
│   │   └── <agent-name>.toml
│   └── skills/
│       └── <command-name>/
│           ├── SKILL.md
│           └── agents/openai.yaml
├── opencode/
│   ├── opencode.json
│   ├── compatibility.md
│   ├── builders.md
│   ├── builder-measurements.md
│   ├── builder-contract.md
│   ├── fullconduct.md
│   └── agents/
│       └── <agent-name>.md
├── CLAUDE.md
└── README.md
```

## File Formats

### Skills (`skills/<name>/SKILL.md`)

Reusable knowledge modules that AI assistants auto-activate based on context.

An activated skill loads in full, so SKILL.md holds only what most invocations need: the
core workflow, the policies, and the pitfalls. Reference material goes in
`references/<topic>.md`, and SKILL.md names the condition under which to read each file.

```markdown
---
name: skill-name
description: When to use this skill (max 1024 chars)
---

Instructions and knowledge go here.
```

Companion CLI skills may be maintained here, bundled with their CLI, or managed
from upstream outside this repo. Their sources and refresh steps live in the
[Agentic CLI registry](shared/agentic-clis.md). The official `cf-cli` and
`playwright-cli` skills are managed outside this repo and shared by Claude Code and Codex.

### Commands (`commands/<name>.md`)

Slash commands triggered with `/command-name`.

```markdown
---
description: Brief description
allowed-tools: Read, Grep, Glob
---

Prompt content here. Use $ARGUMENTS for user input.
```

### Agents (`agents/<name>.md`)

Named subagents the orchestrator delegates to. Each pins a model alias and an effort so the
session's own model and effort never leak into delegated work. The session and every agent
whose output needs judgment run `opus`. Agents whose tasks have known steps (`Explore`,
`gitlab`, `worker-fast`) run `sonnet`, where speed matters more than the quality gap on hard
reasoning. Effort is the dial within each model, and it is re-tuned on every release: a level
name does not mean the same amount of thinking across models (Sonnet `medium` is not Opus
`medium`), so pick a level from an effort sweep on your own tasks, not from its name.

`disallowedTools` also drops the tools an agent never calls, because every tool definition costs
input tokens on every spawn: the Artifact tools, and on agents that do not fan out, `Agent` and
MCP tools (`mcp__*`). `worker-fast` keeps MCP tools, because `/dailyworkrecap` sends it to the
calendar connector. Keep `Skill`: workers and reviewers load `playwright-cli` through it.

```markdown
---
name: agent-name
description: When the orchestrator should pick this agent
model: opus
effort: high
disallowedTools: Edit, Write, NotebookEdit, Agent, Artifact, ArtifactComments, ArtifactData, ArtifactCheck, mcp__*
---

Standing instructions for the agent.
```

Model aliases (`opus`, `fable`, `sonnet`) resolve to the newest model of that family, so the
files need no edit when a new version ships. Files named after a built-in agent (`Explore`,
`general-purpose`) replace it.

### Scripts (`scripts/<name>.py`)

Deterministic data gathering a command would otherwise re-derive from scratch every run.
Emit JSON on stdout so the command can reason over the result instead of over shell quoting.

Commands call them by absolute path (`python3 ~/llmfiles/scripts/<name>.py`), so no symlink
is needed.

- `daily-work-recap.py`, one day of git commits, merge requests, GitLab review activity and
  matching Claude Code transcripts, used by `/dailyworkrecap`.
- `jira-sync.py`, used by `/jirasync`: an epic's child tickets from `twg` with status and
  assignee, the GitLab MRs merged to main that name each key, and the tickets whose Jira state
  disagrees with that. It reads JSON from stdout only, because `twg` and `glab` write warnings
  to stderr. Its tests are in `scripts/tests/`.
- `glablite.py` is the only command a `/glablitereview` session may run. `prepare` builds the
  review directory and the prompt before Claude starts; the agent then calls fixed verbs
  (`diff`, `sweep`, `post-note`, ...) under a `Bash(glablite.py <dir>:*)` rule, and the write
  verbs refuse a dry run. Its tests are in `scripts/tests/`.
- `native-code-review.sh`, used by `glablite.py`, runs Claude Code's `/code-review` on Haiku
  over a commit range in an MR worktree, read-only, and writes its report and cost next to it.
- `mr-review.py` refreshes MR metadata and discussions and manages isolated review
  checkouts, handoffs and clean results. See [MR setup](shared/glab-mr-context.md).
- `glab-reviewers.py` ranks eligible reviewers for a project. `orca-status.py`
  maps stages to configured board IDs. Both are read-only helpers for `/fullsend`.
- `standup-prep.py`, a team's GitLab activity since a date, with each MR fetched once, used by
  `/standupprep`.
- `glab_read.py`, the shared `glab` read helpers the GitLab scripts import.
- `glab-review-queue.py`, assigned GitLab merge requests with approval state, diffs,
  pipelines, and unresolved threads, used by `/glabsummary`.
- `merge-digest.py`, the draft Slack message for `/teamdigest` and `/repodigest`: what a team
  or a repo merged, grouped by Jira key, flagged when not yet in prod. It prints text rather
  than JSON, so the command only rewords titles. For a team it reads ownership from
  `platform_directory` in `local/work.json`, and parses that YAML with Ruby.
- `digest-page.py`, renders the written `/teamdigest` or `/repodigest` digest and a notes JSON (areas, a TL;DR
  per repo, a line per epic) into the filterable Artifact page from `shared/digest-page.html`, with changes grouped
  under their tickets' Jira epics through `twg` and the rest as unplanned work. For
  `/repodigest` the notes group one repo's changes instead of areas of repos.
- `orca-add-repo.py`, registers a repo in Orca under the project group of the closest
  registered repo that contains it, used by `/fleet` and `/fullsend`. The CLI cannot move a
  repo into a group, so it calls the app's `projectGroup.moveProject` through the CLI's
  client library, and an Orca update can break that call.
- `orca-cleanup.py`, used by `/orcacleanup`: removes what agent runs left across every repo
  Orca knows. Merged worktrees and branches go, including squash merges found through
  GitLab or GitHub. So do Compose projects, `llmfiles.worktree` containers and processes whose
  checkout is gone, and settled Orca workers. It keeps anything it cannot
  prove is finished, and logs every action to `~/.cache/orcacleanup/log.jsonl`. Its tests
  are in `scripts/tests/`: `python3 -m unittest discover scripts/tests`.
- `claude-usage.py`, `fullsend-stages.py` and `session-friction.py`, used by `/tunesetup`, read
  Claude Code transcripts under `~/.claude/projects` for a period in days. They stream each
  file, because a week of transcripts runs to gigabytes, and share `transcripts.py`.
  `claude-usage.py` reports list-price spend per model, command and agent type, deduplicated by
  message id, plus cache misses, context size, tool results and parallelism. A session counts
  toward its first command, or the one its first prompt implies (a `fullconduct.md` conductor
  run, a standalone `/code-review`); a dispatched Orca worker without one is
  `orca-worker`. It also reports `base_context` (first-request tokens per agent type, skills
  listed against invoked, MCP and plugin calls, sessions per project) and `command_economics` for
  the command with the largest spend (cost by role and by change size, waiting against working
  minutes, outcomes). Its `PRICES` table
  carries the date it was checked. `fullsend-stages.py` reports minutes per `/fullsend` stage
  from its Orca stage marks. `session-friction.py` extracts human corrections, tool errors,
  subagent briefs and reports, review findings, and pushback and rework in what the human typed
  per session, and names secrets it finds by
  session and kind only. Across every session it lists the ones a person ran without a command by
  first prompt, with their redirects, and the phrases typed in four sessions or more. Every session in their output carries `setup_rev`, the commit `main` of
  `~/llmfiles` pointed at when it started, read from the branch's reflog. Their tests are in
  `scripts/tests/`.
- `review-diff.py`, used by `/locallensedreview`, writes the change since the merge base with
  a ref, uncommitted and untracked work included, and its anchor map of added lines. A command
  body cannot hold the awk it replaces, because slash-command substitution rewrites `$0`.
  Its tests are in `scripts/tests/`.
- [`harness-eval.py`](#comparing-harness-rules) replays paired cases with one rule off and on.
- `tuning-ledger.py`, used by `/tunesetup` and `/whichmodels`, validates and appends entries
  in the tuning ledger, lists the proposals with their candidate commits and the entries due a
  verdict, and fills an entry's measured value and verdict by running the three scripts over the
  sessions before and after the change's commits.
  Its tests are in `scripts/tests/`.
- `pipeline-wait.py`, used by `/fullsend`, waits in the background until the GitLab pipeline
  or GitHub runs of a commit settle, and exits with the outcome and the failed jobs, so the
  session spends nothing while CI runs. Its tests are in `scripts/tests/`.
- `review-bot-wait.py`, used by `/fullsend`, waits in the background until the review bot
  from `local/work.json` has finished its pass on an MR. Its tests are in `scripts/tests/`.
- `routines.py`, the launchd jobs in [Scheduled routines](#scheduled-routines): it installs
  and removes their plists and runs each job. Its tests are in `scripts/tests/`.
- `builder-evals.py`, the ledger of the opencode conductor's builder runs and finished tasks
  (see [Conductor](#conductor)), plus a usage report from opencode's sessions. It reads model and wall time from the opencode session API.

### Comparing harness rules

Run the synthetic local and MR review cases from the repo root.

```bash
python3 scripts/harness-eval.py scripts/tests/review-cases.json retain-uncertain -- python3 scripts/tests/review-fixture.py
```

The fixture simulates a reviewer. Enabling retention catches the seeded local miss while
the MR still reports only confirmed findings. Durations measure fixture processes.
Cost is unknown. These cases measure neither model performance nor savings.

For a real comparison, replace the JSON file and the command after `--` with a trusted
runner. Each case needs a unique `id`, a `task` payload, nonempty acceptance `checks`
and known `bugs` by label. The runner receives one JSON object on stdin with `id`, `task`,
`rule` and boolean `enabled`. Start each run from the same clean fixture, pin the model
and tools, and vary only the named rule. Grade the output with tests or a fixed rubric.
Print one JSON object to stdout, for example
`{"passed":["build"],"found":["off-by-one"],"cost_usd":0.12}`.
Use `null` for unavailable cost. Optional `cache_read`, `cache_write` and `peak_ctx`
are token counts. The report sums cache tokens and takes the maximum peak per arm.
Missing observations leave that aggregate and delta unknown. Return partial results for unfinished tasks.
A runner error aborts the comparison.

Completion requires every check. Misses count unseen known bugs. Regressions count
previously passing checks lost with the rule on, even if other checks improved.
Each pair also lists newly missed bugs. Other deltas are on minus off, including
total wall seconds and cost (unknown if any run lacks billing data). Repeat noisy runs.
Keep private inputs and reports out of Git. Record the rule, revisions, case set and
results in the review bench report (`local/review-bench/results.md`) and reference
that evidence in the tuning ledger's `note`.

For `batch-reads`, have the runner set `LLMFILES_BATCH_READS` to `"1"` when
`enabled` is true and `"0"` otherwise in the Claude child environment. Use fresh sessions
with the hook installed and the same subagent tasks in both arms. Check the on transcript
for a reminder after three separate reads. For each run, isolate its main and subagent
transcripts under one projects root and use `python3 scripts/claude-usage.py --root <root> --days 1`
within a day. Return the run's top-level `total_cost` or `null` if incomplete
or unpriced. Time the entire task through completion in the runner. Compare the harness
totals for `cost_usd` and `duration_s` alongside completion and lost checks.

### Model upgrades

For an alias change or proposed model switch, use the [upgrade checks](commands/whichmodels.md#upgrade-checks).
The synthetic review command above tests the runner protocol only.

### Local org settings (`local/`)

Employer-specific values stay out of this public repo. `local/` is gitignored, and
`local.example/` holds a template for each file:

- `CLAUDE.md`: org-specific global instructions, imported by `shared/CLAUDE.md`.
- `work.json`: repo root, GitLab group, git author, Jira URL and project, Slack IDs, timezone,
  and the platform directory and team that `/fullsend` picks reviewers from and `/teamdigest`
  reads team repos and members from. `review_bot` names the bot `/fullsend` requests on its
  MRs, and its `trigger_comment`: without one, `/fullsend` skips the bot.
  `default_endpoints` sets a repo's default `/fullsend` endpoint by its URL path.
  `excluded_review_projects` lists GitLab projects the review commands skip.
  The scripts load it through `scripts/work_config.py`, and `LLMFILES_WORK_CONFIG` overrides
  its path. Commands read it directly.
- `glab-lens-bindings.md`: org-specific lens bindings for the GitLab review commands.
- `dailyworkrecap-style.md`: the sample post and team-specific gotchas for `/dailyworkrecap`.
- `meta-hub-verify.md`: how `/fullsend` runs the hub's shared local stack on a worktree.
- `routines.json`: [routine schedules](#scheduled-routines), plus models and spend caps for Claude jobs.
- `supabase.md`: the Supabase projects and refs the `supabase` skill works on.
- `orcacleanup.json`: the Compose projects, paths and branch globs `/orcacleanup` never touches.
- `tunesetup/ledger.md`: the fields of `local/tunesetup/ledger.jsonl`, the tuning ledger.
  `/tunesetup` and `/whichmodels` read it for why each setup change was made, the metric it
  should move and whether it did, and append to it. It stays local because entries carry spend
  figures and name sessions.

`/tunesetup` saves each run's figures and report under `local/tunesetup/<date>/`, and the next
run compares against them.

```bash
mkdir -p ~/llmfiles/local && cp -Rn ~/llmfiles/local.example/. ~/llmfiles/local/
```

### Git hooks (`hooks/`)

`pre-commit` rejects em dashes in staged lines, so the writing rule in `shared/CLAUDE.md` holds
without a model remembering it. It then lints the whole tracked tree and blocks the commit on
any finding:

- `yamllint --strict`, configured in `.yamllint`.
- `shellcheck` on the shell scripts.
- `ruff check`, configured in `ruff.toml`.
- `check-repo.py`, for what the agent CLIs load but no linter sees: frontmatter that parses as
  YAML, required keys, Claude agent `disallowedTools` names, skill and agent names that match their file, model aliases and effort
  levels, Codex agent TOML, opencode agents and config, example JSON, and every `~/llmfiles/`
  path and relative Markdown link pointing at a file that exists.

### Scheduled routines

`scripts/routines.py` supports four launchd jobs on macOS. Each appends to `~/Library/Logs/llmfiles-routines/<job>.log`.

| Job | When | What it runs |
|---|---|---|
| `nightly` | 03:00 daily | Fetches every repo Orca knows and every git repo under `repo_root`, and fast-forwards the default branch, then runs `scripts/orca-cleanup.py` directly with Python. |
| `morning` | 08:30 Mon-Fri | `/dailyworkrecap`, saved as `~/Library/Logs/llmfiles-routines/dailyworkrecap-<date>.md` when the run exits cleanly with output. It posts nothing. |
| `tuning` | 07:00 Monday, off by default | Runs `tuning-ledger.py measure --dry-run` into `tuning.log`. Review the preview and use `/tunesetup` to record measurements. |
| `glabsummary` | 09:00 Mon-Fri, off by default | `/glabsummary`, which posts review comments, so it stays off until switched on. |

Nightly uses the same exclusions and action log as `/orcacleanup`, logs the script's output
and returns its exit code. Install captures `LLMFILES_ORCACLEANUP_CONFIG` when set.

The two Claude jobs run with `claude -p --permission-prompts none`. Each prompt includes
the enforced 45-minute deadline and configured spend cap. The `--disallowedTools` lists
also bind subagents.

- `morning` denies typed `glab`, `twg`, `gh` and `curl` commands, the Slack send, schedule,
  create, update and add tools, the SharePoint copy, create, move, rename, update and upload
  tools, Claude Docs, Claude Data and the Artifact tools. Its script still calls `glab api`
  from Python, which Bash rules do not see. Any other signed-in connector with write tools is
  held back only by the prompt.
- `glabsummary` denies `glab mr approve`, `glab mr merge`, `glab mr revoke` and
  `glab api -X DELETE` or `--method DELETE`. The patterns match the start of the command, so a
  note deletion written with the flags in another order is not blocked.

The routines append start, problem and outcome events to `events.jsonl` beside the job
logs. Claude problems are classified during streaming. The journal stores labels, run
start, job and command only. `session-friction.py` reads it into `scheduled_runs` even
when no transcript survives. With a custom transcript root, pass `--events <path>` to
include a journal. A missing outcome means the run is active or was interrupted.

The nightly update only fast-forwards. It skips a repo, and logs why, when the default branch
has diverged from origin, is checked out with uncommitted changes or in another worktree, is
mid-rebase, or when a git query fails, such as `origin/HEAD` pointing at a renamed branch. When
the checkout is on another branch, it moves the default branch's ref without touching the
working tree. A repo whose `.git` is a file counts when it points at a separate git dir. Linked
worktrees are skipped, because their main repo covers the default branch.

The jobs run `~/llmfiles`, so they pick up a change only once it is on that checkout. `install`
bakes the current `PATH` into the plists, because launchd starts jobs without a shell profile, so
rerun it after moving a CLI. `~/llmfiles/local/routines.json` overrides the times, models and
the `--max-budget-usd` cap for Claude jobs. Nightly ignores model and budget settings.
`LLMFILES_ROUTINES_CONFIG` points at another file, and
`install` writes it into the plists. A Mac asleep at the scheduled time runs the job when it wakes.

```bash
python3 ~/llmfiles/scripts/routines.py install                               # nightly and morning
python3 ~/llmfiles/scripts/routines.py install nightly morning tuning       # include weekly previews
python3 ~/llmfiles/scripts/routines.py install nightly morning glabsummary   # include GitLab posting
python3 ~/llmfiles/scripts/routines.py uninstall
launchctl kickstart gui/$(id -u)/com.llmfiles.routines.morning               # run a loaded job now
```

`install` writes every job's plist to `~/Library/LaunchAgents/com.llmfiles.routines.<job>.plist`,
loads the jobs it names and marks the rest disabled with `launchctl disable`, so launchd also
skips them at login. Run `install` again with a different list to switch jobs on or off.
`install` and `uninstall` exit non-zero when a job did not reach the state asked for.

### Claude Code hooks (`claude-hooks/`)

`subagent-context-budget.py` is a `PostToolUse` hook. It reports measured input tokens
including cache once at 100k for a subagent or 120k for the main session.
`SUBAGENT_CONTEXT_WARN_TOKENS` and `MAIN_CONTEXT_WARN_TOKENS` set these informational thresholds.

`batch-reads-reminder.py` is a `PostToolUse` hook. After three requests in a row from a
subagent that each make one read or search (Read, Grep, Glob, or a reading shell command
such as `cat`, `sed -n` or `grep`), it reminds that subagent to send independent reads in
one message. It reminds again every third such request, and never blocks a call.
Set `LLMFILES_BATCH_READS=0` to disable it for [paired runs](#comparing-harness-rules).

Both hooks find a subagent's transcript, including one under `subagents/workflows/`, and read
its tail through `transcript_tail.py`, which they import from their own directory. Their tests
are in `scripts/tests/`.

### Global instructions (`shared/CLAUDE.md`)

User-level instructions for every Claude Code session, linked to `~/.claude/CLAUDE.md`.

### Shared protocols (`shared/<name>.md`)

Content reused by several commands, extracted so it lives in one place. Commands load it with an explicit read, for example `Read ~/llmfiles/shared/review-lenses.md`.

Deliberately not skills: a skill is auto-listed with its description and can activate in unrelated sessions, whereas a shared protocol should load only when a command asks for it. Use a skill when the knowledge should surface on its own (`glab-cli`), a shared protocol when it should not (`review-lenses`).

Current protocols:
- `agent-docs-bar.md`, the quality bar for files an agent reads, used by `/curatemds` and by `/fullsend` and `/bugbounty` for the docs they touch. It names the model it targets, so update it when a new one ships.
- `orca-fleet.md`, the Orca orchestration commands, worker mode and shipping rules for runs that share a repo, used by `/fleet` and by `/fullsend`, `/bugbounty` and `/curatemds` when they run as its workers or with "unattended".
- `delegation.md`, which executor takes which work, read before a Claude session delegates.
- `fullsend-gitlab.md`, `fullsend-handoff.md`, `fullsend-multiple.md`, `fullsend-orca.md`, `fullsend-production.md` and `fullsend-waits.md`, the parts of `/fullsend` that only some runs need. `commands/fullsend.md` says when to read each.
- `agentic-clis.md`, the upgrade recipes for the CLIs and their companion skills.
- `meta-hub.md`, checkouts, task ordering and verify for runs whose session sits in a
  checkout that holds other repos, such as a `meta` repo, used by `/fleet` and `/fullsend`.
- `review-lenses.md`, the lens catalog and risk-based review protocol, used by `/glablensedreview`, `/glablitereview`, `/locallensedreview`.
- `digest-message.md`, the draft format, wording, page, print and publish steps shared by `/teamdigest` and `/repodigest`.
- `digest-page.html`, the Artifact page template `scripts/digest-page.py` fills for `/teamdigest` and `/repodigest`.
- `glab-mr-context.md`, GitLab MR setup (batched fetch, read-only MR-head worktree, diff anchor map, prior-pass marker check) plus the org-specific lens bindings from `local/`, used by `/glablensedreview` and the per-MR agents of `/glabsummary`. `/glablitereview` gets the same setup from `scripts/glablite.py`.

## Installation

Clone to `~/llmfiles`. Commands, adapters, and settings reference files by that path.

```bash
git clone git@github.com:cesdperez/llmfiles.git ~/llmfiles
```

Prerequisites: `python3` (3.11 or later) for the scripts and hooks, Ruby (included with macOS),
`yamllint`, `shellcheck` and `ruff` for the git hook (`brew install yamllint shellcheck ruff`), `jq` for the GitLab and
Orca commands, and an authenticated `glab` for the GitLab commands. The GitLab and recap commands also need
`local/work.json` (see [Local org settings](#local-org-settings-local)), and the review
commands expect the GitLab group cloned under its `repo_root`. Other CLIs with companion skills are
listed in the [Agentic CLI registry](shared/agentic-clis.md).

### Claude Code

```bash
# Global instructions
ln -sf ~/llmfiles/shared/CLAUDE.md ~/.claude/CLAUDE.md
```

Commands and agents are whole-directory symlinks. Skills are linked one by one, because
Claude Code writes its own synced Anthropic skills into `~/.claude/skills/synced/`, and a
directory symlink would land those inside this repo.

```bash
ln -sf ~/llmfiles/commands ~/.claude/commands
ln -sf ~/llmfiles/agents ~/.claude/agents

mkdir -p ~/.claude/skills
for skill in ~/llmfiles/skills/*/; do
  ln -sf "${skill%/}" ~/.claude/skills/
done
```

Re-run the skills loop after adding a skill here.

Git hooks, once per clone:

```bash
git -C ~/llmfiles config core.hooksPath hooks
```

Claude Code hooks are referenced by absolute path from the `hooks` block of
`~/.claude/settings.json`. Append the entries to an existing `PostToolUse` array rather than
replacing it. Register a hook only once `~/llmfiles` holds its file: live sessions reload
the settings, and a missing script reports an error on every matching tool call.

```json
"PostToolUse": [
  { "matcher": "*", "hooks": [{ "type": "command", "command": "python3 ~/llmfiles/claude-hooks/subagent-context-budget.py", "timeout": 5 }] },
  { "matcher": "Read|Grep|Glob|Bash", "hooks": [{ "type": "command", "command": "python3 ~/llmfiles/claude-hooks/batch-reads-reminder.py", "timeout": 5 }] }
]
```

Agents without a `model` of their own follow `CLAUDE_CODE_SUBAGENT_MODEL`, except the built-in
Plan, which inherits the session model unless `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` is set. Set it in the
`env` block of `~/.claude/settings.json` so ad hoc delegation, whose task shape is unknown, also runs on Opus:

```json
"env": { "CLAUDE_CODE_SUBAGENT_MODEL": "opus" }
```

### Codex

Codex uses global instructions in `$CODEX_HOME/AGENTS.md` (default `~/.codex/AGENTS.md`),
personal agents in `$CODEX_HOME/agents/`, and shared skills in `~/.agents/skills/`.
See the official documentation for [instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md),
[skills](https://learn.chatgpt.com/docs/build-skills), and
[custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents).

Link skills and agents individually to preserve anything already installed in the global
directories. The following commands leave existing matching links alone and report other collisions.
Move a conflicting file aside or merge its contents before rerunning; an existing empty
`AGENTS.md` also counts as a collision. An `AGENTS.override.md` in Codex home takes precedence
over `AGENTS.md`, so check it if your global instructions do not load.

```bash
llmfiles_repo="$HOME/llmfiles"
llmfiles_codex_home="${CODEX_HOME:-$HOME/.codex}"
llmfiles_skills_home="$HOME/.agents/skills"

mkdir -p "$llmfiles_codex_home/agents" "$llmfiles_skills_home"

link_llmfile() {
  local source_path="$1" target_path="$2"
  if [ -L "$target_path" ] && [ "$(readlink "$target_path")" = "$source_path" ]; then
    return 0
  fi
  if [ -e "$target_path" ] || [ -L "$target_path" ]; then
    echo "Skipped existing path: $target_path" >&2
    return 1
  fi
  ln -s "$source_path" "$target_path"
}

link_llmfile "$llmfiles_repo/codex/AGENTS.md" "$llmfiles_codex_home/AGENTS.md"

for agent in "$llmfiles_repo"/codex/agents/*.toml; do
  link_llmfile "$agent" "$llmfiles_codex_home/agents/${agent##*/}"
done

for skill in "$llmfiles_repo"/skills/*/ "$llmfiles_repo"/codex/skills/*/; do
  skill="${skill%/}"
  link_llmfile "$skill" "$llmfiles_skills_home/${skill##*/}"
done
```

Resolve every reported collision before considering the installation complete. Re-run
the loops after adding an agent or skill. No `config.toml` replacement is needed.
Start a fresh Codex session to load global instructions and custom agents. In the CLI,
use `/skills` to check discovery, then invoke a command adapter with `$name`, for example:

```text
$waitwhat
$locallensedreview branch high
$glablensedreview <mr-url> --dry-run
```

Every command adapter is an explicit-only skill. `agents/openai.yaml` sets
`allow_implicit_invocation: false`; shared knowledge skills retain their own policies.

`codex/compatibility.md` owns argument handling, delegation, tool substitutions, and Codex
attribution for GitLab text. Each adapter loads its existing `commands/<name>.md` body and
supplies any further differences. Codex agent definitions load the corresponding
`agents/<name>.md` body; `explorer` maps to Claude's `Explore`.

Codex agents use `gpt-6.1-sol` at high effort for `worker`, `reviewer`, and
`general-purpose`, and medium effort for `reviewer-fast`. `worker-fast` and `gitlab` use
`gpt-6.1-terra` at medium effort, which needs Codex CLI 0.165.0 or later. `explorer` uses
`gpt-6-luna` at high effort, whose usage limits suit high-volume search. These are explicit model IDs,
not Claude aliases or equivalent effort levels. Choose available models in the TOML files
if your account does not support them; `$whichmodels` proposes changes to Codex settings.

Adaptation boundaries:

- Review workflows preserve their posting policies. Use `--dry-run` with
  `$glablensedreview` to inspect findings before posting.
- Review agents' read-only behavior is instructed, not a separate sandbox. Agents inherit
  the parent session's permissions and schedule within its available concurrency limit.
- `$dailyworkrecap` reads the existing collector's Claude transcripts. Codex session
  history is not collected. Slack coverage depends on available connected tools.
- Claude's `PushNotification`, Workflow, agent-team settings, and
  `claude-hooks/` are not installed as Codex features. The adapters use available Codex capabilities and report
  missing coverage where it affects the result.

### opencode

opencode reads `~/.config/opencode/`. Its `claude-agent` provider runs the local Claude Code on
the Claude subscription, and its `openai` provider runs on the ChatGPT plan; `opencode auth list`
shows both once logged in. `opencode/opencode.json` defaults to `openai/gpt-6.1-sol#high` and loads
`shared/CLAUDE.md` and `opencode/compatibility.md` as instructions on every model.

Commands link as one directory, since opencode accepts their Claude frontmatter. Agents link
one by one, so other agent files there stay. Move an existing `opencode.json` or `commands`
aside first.

```bash
mkdir -p ~/.config/opencode/agents
ln -sf ~/llmfiles/opencode/opencode.json ~/.config/opencode/opencode.json
ln -sfn ~/llmfiles/commands ~/.config/opencode/commands
for agent in ~/llmfiles/opencode/agents/*.md; do
  ln -sf "$agent" ~/.config/opencode/agents/
done
opencode service restart
```

`opencode reload` picks up config changes. A new or relinked agent or command file needs
`opencode service restart`, because per-directory agent lists stay cached until then. Skills need no links: opencode discovers `~/.claude/skills` and
`~/.agents/skills`. The Codex adapters in `~/.agents/skills` are hidden by the `skill` deny rules in
`opencode.json`, because the linked commands cover them. `check-repo.py` keeps the rules in
step with `codex/skills/`.

Run a command as `/name` in the TUI. `opencode run "/name"` sends the text as a plain message, so
script a command with `opencode api POST /api/session/<id>/command -d '{"name": "<name>", "text": "<arguments>"}'`.

Each `opencode/agents/<name>.md`, except the [conductor](#conductor) and its builders, loads the body of `agents/<name>.md`. `explore` is Claude's
`Explore`, and `codex-worker` and `codex-reviewer` load the `worker` and `reviewer` bodies and run
them on GPT directly, with no `codex exec` step. The `#variant` in a model ID is its effort level:

| Agent | Model |
| --- | --- |
| `worker`, `reviewer`, `general-purpose` | `openai/gpt-6.1-sol#high` |
| `reviewer-fast` | `openai/gpt-6.1-sol#medium` |
| `worker-fast`, `gitlab` | `openai/gpt-6.1-terra#medium` |
| `explore` | `openai/gpt-6-luna#medium` |
| `codex-worker`, `codex-reviewer` | `openai/gpt-6.1-sol#high` |

`opencode models` lists model IDs, and `opencode api GET /api/model` lists each model's variants.
Read-only agents deny the `edit` permission, which removes the write, edit and patch tools. The
shell tool stays, so read-only shell use is instructed, as with Claude's `disallowedTools`.

Adaptation boundaries:

- `opencode/compatibility.md` maps Claude tools to opencode's. `Workflow`, `Artifact`,
  `PushNotification`, `Monitor`, worktree isolation and forks have no equivalent, and it names
  the substitute for each.
- A subagent cannot start its own subagents (`subagent_depth` defaults to 1), so every fan-out
  runs from the main session.
- GitLab comments are signed `_Comment made by opencode <model> (<effort>)_`.
- The `claude-hooks/` hooks are not covered. A plugin could port them, since the server
  reports token counts and tool calls per session.
- `/dailyworkrecap` reads Claude transcripts only. opencode sessions are not collected.

#### Conductor

`conductor` is an opencode-only primary agent on `claude-agent/opus#medium`. Switch to
it with Tab in the TUI, or run `opencode run --agent conductor "<task>"`. It splits a task into
narrow briefs, sends each to a builder subagent, and reviews every diff. Its edit tools are
denied, so builders make every change. Its shell still runs tests, git and worktrees, and can
write files, so that part is instructed, not enforced.

[`opencode/builders.md`](opencode/builders.md) routes each task kind to a builder, and names the
escalation target. [`opencode/builder-measurements.md`](opencode/builder-measurements.md) holds the measurements behind each choice. `builder-flash`, `builder-luna`,
`builder-terra` and `builder-terra-medium` share [`opencode/builder-contract.md`](opencode/builder-contract.md). `builder-flash` runs on
DeepSeek Flash through the OpenCode Go plan, and `builder-luna` takes its briefs when Flash hits its usage limit. Retry and escalation
live in [`opencode/agents/conductor.md`](opencode/agents/conductor.md).

`reviewer-flash` runs the review's rule-lens bundle, `worker-flash` the browser checks and `explore-flash` the code searches, all on Flash.

A global `subagent` deny on `builder-*`, `reviewer-flash`, `worker-flash` and `explore-flash` in `opencode.json` keeps `build`, `plan`
and `general` from calling them. The conductor allows them again, plus `worker`, `codex-worker`,
`explore`, `reviewer`, `reviewer-fast` and `codex-reviewer`, and nothing else. The Flash agents run on
OpenCode Go and the rest on OpenAI; Opus is reserved for the conductor.

`/fullconduct` is `/fullsend` on the conductor. It is defined under `commands` in
`opencode.json`, not in `commands/`, so Claude Code never sees it. It loads `commands/fullsend.md`
unchanged with [`opencode/fullconduct.md`](opencode/fullconduct.md), which holds what differs:
builders implement and fix, and the conductor runs the review lenses itself. `/fullsend` stays as
it is in both tools.

Every settled brief and every finished task adds a row to `local/builder-evals.jsonl`
(`LLMFILES_BUILDER_EVALS` overrides the path). To check how the setup is doing, run both reports.
Each takes `--since` (`7d`, `24h` or an ISO date); `summary` covers all time without it, and `usage` covers the last 7 days.

`python3 ~/llmfiles/scripts/builder-evals.py summary` reads the ledger:

- `flags` lists each model and kind whose 95% confidence bound misses the routing bar in `builders.md`,
  and each model whose quota errors pass 10%. An empty list means nothing needs to move.
- `tasks` is the end-to-end view: `green_rate`, and the average briefs, fix briefs, escalations
  and review findings per task. More fix briefs or findings per task means builders return weaker work.
- `provider_split` is the real split of runs across plans.
- Per model and `by_kind`: a low `pass_rate` or a high `escalation_rate` means that builder is
  wrong for that kind. `builders.md` sets the bar that moves a kind. Compare `avg_wall_s` only between builders that pass.
- `quota_errors` and `quota_error_rate` count briefs a builder dropped on a usage limit. They stay
  out of `pass_rate`, `escalation_rate` and `provider_split`.

Judge a model switch before and after by comparing `summary --since <switch date>` with the window
before it. Comparing candidate models on the same tasks is a job for offline evals.

`python3 ~/llmfiles/scripts/builder-evals.py usage` reads opencode's own sessions, so it covers
every agent, including the conductor, reviewers, workers and `explore-flash`, at no runtime cost:

- Per agent and model: sessions, `failed` and `interrupted` counts, fresh `tokens` (input, output and
  reasoning), `cache_read` and `avg_wall_s`. A rise in `failed` on a Flash agent is usually its quota.
- `provider_token_split` is each plan's share of fresh tokens. The ledger's `cost` stays 0 on
  subscription plans, so tokens are the load measure.

`check-repo.py` checks that each builder reads the contract, that `builders.md` and the builder
files name the same builders, that every agent the conductor allows or `builders.md` escalates to
exists, that the global deny rules are in place, and that each `opencode.json` command runs on an
existing agent and shadows no file in `commands/`. `/whichmodels` does not cover the conductor or
the builders. The other commands (`/fleet`, `/bugbounty`, the review commands and the rest) are not
adapted to the conductor: run them from `build`.
