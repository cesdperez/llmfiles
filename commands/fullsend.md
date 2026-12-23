---
description: Take a task from a Jira ticket, Slack thread, or plain words all the way to a reviewed, browser-verified MR with a green pipeline, its review threads answered and marked ready (work repos), or a local branch (personal repos). Say "open a PR", "ship to main" or "ship to prod" to go further.
argument-hint: <jira key|jira url|slack url|task text>... [open a PR|ship to main|ship to prod] [fix leftovers] [unattended] [in a new worktree]
allowed-tools: Agent, SendMessage, Skill, Workflow, Read, Grep, Glob, Bash, Edit, Write, AskUserQuestion, TaskStop, ToolSearch
---

Own delivery through the requested endpoint. For a small, low-risk change with clear
acceptance checks, explore, implement, review, verify and fix in this session. Reassess
when scope or risk grows. Honor explicit planning, delegation, review and verification
requests. The ledger, stage gates and evidence apply whichever route you take.

Keep review, verification, pipeline and thread fixes with the implementer when its
context helps. Delegate for independent judgment, parallel work or context pressure.
Give a new owner the relevant decisions, locations, failures and remaining checks.

"Full send" means: ask everything up front in one batch, then work unattended until the
endpoint is reached or a stage is blocked. Put status notes in the same message as the
next tool call. Wait for agents and pipelines in this session. Block the stage when its
wait budget runs out. Treat a called skill's final report as a status note and start
the next stage in the same message.

## Arguments

`$ARGUMENTS` holds the task source and, optionally, the endpoint:

- **Endpoint** (default per repo kind, below): `branch` stops at reviewed, verified
  commits on a local branch. `mr` stops at an MR with a green pipeline, its threads
  answered and marked ready. The phrase
  "open a PR" or "open an MR" sets `mr`. The phrase "ship to main" sets `main`, which also
  merges once the pipeline is green. The phrase "ship to prod" sets `prod`, which also
  deploys to production and checks it is healthy. Only these exact phrases count: a task
  text can say "merge" without asking for one.
- **Source**: a Jira key or URL (call the Skill tool with "twg-jira" to read it), a Slack
  thread URL (read it in full),
  a backlog or plan file reference, or free text. More than one source is still one run:
  read `~/llmfiles/shared/fullsend-multiple.md` before intake.
- **"fix leftovers"**: an adjacent problem this run finds may be fixed in the run. Stage 2
  says which ones.
- **"unattended"**: nobody will answer questions. See
  [Worker mode and unattended runs](#worker-mode-and-unattended-runs).
- **Another worktree**: any wording that asks for a new, different, separate or another
  worktree, such as "in a new worktree", hands the run off. Unlike the endpoint phrases,
  this needs no exact phrase.

Read `~/llmfiles/local/work.json` for the org values. `platform_directory` and `team_id`
there name the reviewer roster.

Before intake, if another worktree was requested or this is an Orca hub (a checkout
containing the target repos), read `~/llmfiles/shared/fullsend-handoff.md` and hand off
there. Omit the handoff request from the new prompt to avoid another handoff.

## Repo kind

Classify each involved repo by its `origin` URL. A repo is **work** when the URL path
starts with `gitlab_group/` from `work.json`. Every other repo is **personal**, including
one with no remote.

`default_endpoints` in `work.json` maps a repo's URL path, without `.git` (such as
`acme/web/storefront`), to the endpoint it defaults to instead. An endpoint phrase in the
arguments still wins. A repo with no entry keeps the default below.

- Work repos default to endpoint `mr` and use every Jira and reviewer step.
- Personal repos default to endpoint `branch`: the user checks the branch and merges it.
  Skip Jira and MR reviewer assignment. Open a PR only when the endpoint is `mr` from an explicit
  phrase or a `default_endpoints` entry. "ship to main" without "open a PR" merges the
  branch into its base locally, then pushes the base if it tracks a remote.

When another source joins or the work spans repos, including on resume, read
`~/llmfiles/shared/fullsend-multiple.md` before proceeding.

For any endpoint resolved to `prod`, including by configuration or on resume,
read `~/llmfiles/shared/fullsend-production.md` before acting on deploy jobs.

## Worker mode and unattended runs

When the prompt starts with Orca's dispatched-worker preamble, or holds "unattended", follow
the worker mode section of `~/llmfiles/shared/orca-fleet.md`. Its rules for questions, the
items only the user can do, and the final report take precedence over the rules below.
When `git worktree list` shows other worktrees of this repo, also follow its section on
sharing a repo with sibling worktrees.

## Ledger

The home repo is the one the session started in. Keep the run state in
`$(git rev-parse --git-dir)/fullsend-ledger.md` of the home repo. Inside a linked worktree
`--git-dir` resolves to that worktree's own directory, so concurrent runs never share a
ledger, and it is never committed. Optional plans and notes of stage 2 live in the home checkout
as `.fullsend/plan.md` and `.fullsend/notes.md`, because workers, isolated ones included,
may be refused writes inside the git directory. Setup excludes `.fullsend/` from git.

Record: source, its acceptance criteria, the file map, endpoint, intake questions with their answers,
repos with branch and base, current stage, blocked stages and why, review findings left
unfixed, QA results, MR links.
Update it at each stage boundary.

On start, if a ledger exists for the same source, resume from its stage. A ledger for
another source belongs to an unfinished run: ask whether to resume it or replace it.

When the home checkout is a hub, as `~/llmfiles/shared/meta-hub.md` defines it, read that
file too. Several runs share a hub, so add `-<jira-key>` to the name of each run file
this command names, such as `fullsend-ledger-<jira-key>.md`, `fullsend-qa-<jira-key>/` and
`.fullsend/plan-<jira-key>.md`, and leave other sources' files alone.

## Blocked stages

A stage is blocked when it cannot proceed for a reason the run cannot fix: no remote, a
denied push, a repo without CI, a Fail in the verify rerun. Record the reason in the ledger,
skip the stages that depend on it, and go to the handoff. Never discard work to get past a
block.

## Progress in Orca

At stage 0, run `orca worktree set --worktree current --comment "0/8 intake" --json`. On
`selector_not_found` skip later Orca calls. Otherwise read
`~/llmfiles/shared/fullsend-orca.md` for configured columns, blocked runs and MR links.
On resume inside Orca load it before the next update.

## Stages

### 0. Intake

Read the source fully: the ticket with its links and comments, or the whole Slack thread.
Write each source's acceptance criteria to the ledger: the ticket's own, or ones derived
from the task text when it has none. Stages 2 to 4 read them from there.

Map each criterion to its repo and relevant paths in the ledger. Explore directly for focused changes.
Use `Explore` for broad searches when useful. Record the approach and any open questions.

Collect every open question (ambiguous scope, feature flags to create, test accounts,
which environment to verify on, whether to leave a server running to try it) and ask them
in one batch, each with a recommended default. AskUserQuestion holds four questions per
call, so use as few calls as fit. If nothing is unclear, ask nothing. In worker mode, ask
through the coordinator. If asking is not possible (headless, delegated or unattended run),
take the defaults and record them in the ledger.

Without a Jira key and with a work repo involved, ask whether to create a ticket (call the
Skill tool with "jira-writing" to write it). With no ticket, skip every Jira step, and use a short task slug
wherever a Jira key is named below.

After intake, stop for the user only for things only they can do: create a feature flag,
grant a permission, pass 2FA, approve a manual pipeline job outside the endpoint. Mark the
card `--unread` and give one concise instruction.

### 1. Setup

- In every involved repo, `git fetch origin` and resolve the base: the remote default
  branch (`git symbolic-ref --short refs/remotes/origin/HEAD`). With no remote, use the
  local default branch. For endpoint `mr` or later, record in the ledger that the MR stage
  will be blocked.
- Read each repo's contribution guidelines, if any: `CONTRIBUTING*` at the root, in
  `docs/` or `.github/`, and MR or PR templates in `.gitlab/merge_request_templates/` or
  `.github/`. Record in the ledger what they require. Where they set branch names,
  commit format, changelog entries, sign-off or description layout, they win over
  `glab-cli`.
- Branch from the base, using the branch naming rule in `glab-cli` (call the Skill tool
  with "glab-cli"; the later stages use it too). Use the same branch
  name in every repo. Record the base per repo in the ledger: stage 3 diffs against it.
- Work in the home checkout unless it is a hub. For a hub or any other repo,
  follow `~/llmfiles/shared/fullsend-multiple.md` for worktree setup.
- If using plan or notes files, add `.fullsend/` to `$(git rev-parse --git-common-dir)/info/exclude` of the home repo
  unless it is there, so the plan and notes are never committed.
- Jira: assign to the user and move to In Progress.

### 2. Implement

- Deliver the acceptance criteria at the scope asked. Adjacent problems you notice go in
  the ledger and the handoff's Open line, not in the diff.
- With "fix leftovers", fix an adjacent problem in this run when it sits in a file the run
  already changes and needs no new decision. It gets its own commit, made before stage 3
  so the review covers it. Every other one still goes in the Open line.
- Commit as you go, granularly, with the commit title format from `glab-cli`. If the
  project has a formatter, run it on the changed files, and only those, before each commit
  of the run.
- Run only the tests that cover the change. Run a full suite only when the repo's
  instructions say it is cheap, or when the change is cross-cutting. Without a test
  suite, the verify stage carries the proof.
- Other runs on this machine load its CPU and memory, so a flaky test can fail for that
  alone. Rerun a failing flaky test on its own before counting the failure.
- Publish `2/8 implement` before editing. For complex dependencies or handoffs, use
  `.fullsend/plan.md` for steps and checks and `.fullsend/notes.md` for decisions,
  progress and remaining work. Otherwise keep enough in the ledger to resume.
- For parallel edits, isolate each independent part in a worktree with
  `isolation: "worktree"`. Give workers relative paths and keep scratch files there.
  Use Workflow when requested or useful for many independent units.
- **Stall check.** For background agents, follow `~/llmfiles/shared/fullsend-waits.md`
  from launch. Record the start and deadline in the ledger.
- Keep docs in sync in the same commits: docs that describe the changed behaviour, and
  any trap this run hit that the repo's agent docs did not warn about, written in the file
  that owns that topic. Both follow `~/llmfiles/shared/agent-docs-bar.md`.
- **Open the MR now.** When the run will open an MR or PR (stage 5), implement ends by
  pushing each branch and opening its draft: `glab mr create --draft` with the flags and
  title format in `glab-cli`, assigned to the user, or `gh pr create --draft` on a GitHub
  remote. The pipeline then runs while review and verify do. Stage 5 writes the
  description.

### 3. Review

Review and verify the same commit, in parallel when useful. Call the Skill tool with
"locallensedreview" and args `--base <recorded base> --intent <ledger path> --compact`
plus any requested depth and lenses, once from each repo's checkout. Leave out
`--autofix`. Repeat review after fixes if requested or risk changes. The ledger supplies
the sources, acceptance criteria and intake answers.

Write the findings at its fix bar to the ledger for the fix round in stage 4, where you
run an unconfirmed finding's check first and fix it only if it holds. Write every
other finding there too. Carry only confirmed findings relevant to reviewers into
the MR description. The printed report ends the skill, not the run: the message that holds it also
moves the card to stage 4.

### 4. Verify

Prove each criterion directly. Exercise app changes in the running app even when tests
pass. For tools, run the affected command. For docs, check the instructions against
the files and behavior they describe. If delegating, provide the criteria, checkout,
startup instructions.

- Start the stack from this run's checkouts, so it serves this branch and not another
  run's code, and stop it when verify ends. Run Compose from the checkout and label every
  `docker run` container `--label llmfiles.worktree=<checkout path>`: `/orcacleanup` finds
  leftovers of a crashed run by the checkout they name.
- Exercise APIs with curl. For UI checks, load the `agent-browser` skill and run from
  `$(git rev-parse --git-dir)/fullsend-qa/` of the home repo. Use the branch name with
  `/` replaced by `-` as `--session <name>` on every command. Check desktop
  (`set viewport 1440 900`) and mobile (`set viewport 390 844`).
- For new user-facing UI features and major redesigns, also load the `dogfood` skill
  after checking the criteria. Reuse the running app and named session. Explore only
  the changed flows and directly adjacent interactions. Stop when those are covered,
  regardless of issue count. Save evidence in `fullsend-qa/` and record video only
  when screenshots cannot explain the failure. Keep auth state out of the evidence.
  Record repro steps and evidence in the ledger instead of a separate report. Treat
  regressions caused by the change as verify failures. Put unrelated issues in Open.
- Close only this run's browser session after all UI checks.
- Report Pass or Fail per criterion with one line of evidence. Save
  screenshots in `fullsend-qa/`: failures, and each visible UI change before and after at
  both sizes, for the MR description.
- **Fix round.** After both reports, address each finding at the fix bar and every
  verify Fail. Commit fixes and record outcomes in the ledger.
- **Rerun.** After fixes, rerun the tests
  scoped to the changed files, every failed criterion and every criterion a fix might
  affect. Replay the repro steps for each fixed regression. A Fail in the rerun blocks
  the run.
- Run the [stall check](#2-implement) on any background verify worker.

### 5. MR

Skip stages 5 to 7 at endpoint `branch`.

Finish the draft MR stage 2 opened in each repo: push the fixes from stage 4, then set
the reviewers and the description, which reflects the final diff.

- For work MRs only, select reviewers per `~/llmfiles/shared/fullsend-gitlab.md`.
- Description, for an MR or a GitHub PR: call the Skill tool with "plainenglish", then
  follow **Writing MR Text** in `glab-cli` and the repo template and guidelines from the
  ledger. Link the
  ticket and the sibling MRs. Add one line saying what was verified and where, for example
  "Verified locally: signup and resend flows, desktop and mobile." Write only what is true
  of the final diff. Never cite the ledger, plans, or notes.
- Jira: comment with the MR links and move to In Review. Write it per `jira-writing`
  (call the Skill tool with "jira-writing" if it is not loaded).

### 6. Green

For GitLab MRs, read `~/llmfiles/shared/fullsend-gitlab.md` before launching CI waits.
On resume check for an existing request first. Start the configured bot once per MR
alongside the wait and record its start
time and result in the ledger. Skip the bot on GitHub.

Record the first wait start per repo, SHA and target. Allow two hours total across
attempts, including base pipelines. For retries and resumes, apply
`~/llmfiles/shared/fullsend-waits.md` before restarting.
Wait for each MR's pipeline on the pushed HEAD with
`python3 ~/llmfiles/scripts/pipeline-wait.py -C <checkout> --mr <iid>`, run with Bash
`run_in_background` and a 2-hour timeout. It polls on its own and exits when the pipeline
settles, so this session makes no request while it waits. Its docstring owns the exit
codes. Act on them this way:

- Exit 5 or a background timeout: apply `~/llmfiles/shared/fullsend-waits.md`.
- Exit 2: correct a known invocation error within the same budget or block.
- Exit 3: blocks the stage.
- Exit 4: at endpoint `prod`, follow `~/llmfiles/shared/fullsend-production.md`.
  Any other manual job goes to the user.

Every pushed commit needs its own green pipeline, so after a fix push the wait runs again on
the new HEAD. Use the failing job's logs to fix failures caused by the change,
commit and push. A failure that is not caused by the change (flaky job, infra) gets one retry, then
goes in the report. Stop after three fix attempts per pipeline.

### 7. Land

The MR admin a reviewer would otherwise ask for. Which steps run depends on the endpoint:

| Step | `mr` | `main`, `prod` |
|---|---|---|
| Review bot, threads, ready | yes | yes |
| Merge, Jira Done | no | yes |

A personal repo that ships to main without a PR has no MR, so only its local merge runs.

- **Review bot.** Use the stage 6 result. If resuming a GitLab MR, load
  `~/llmfiles/shared/fullsend-gitlab.md` and check for the existing request before posting.
- **Threads.** Once the bot has finished or been skipped and the pipeline is green, list the unresolved
  threads (`glab mr note list <iid> --state unresolved`, review threads on GitHub). Check
  each against the current code. Fix what holds, commit and push. Reply in each thread
  with the fixing commit or why the finding does not hold, following
  **Writing MR Text** and `references/mr-comments.md` in `glab-cli`,
  then resolve it. A person's thread that was not fixed stays open, since they decide
  whether the reason holds. A fix push gets its own green pipeline: run the stage 6 wait on
  the new HEAD. Answer the threads in one round. Threads that arrive later belong to the
  human review.
- **Ready.** `glab mr update <iid> --ready --yes`, or `gh pr ready` on GitHub.
- **Merge** (`main`, `prod`). Merge once the pipeline is green, with the squash flag
  `glab-cli` gives for the project. Then `git fetch origin` and confirm the base's
  pipeline with `pipeline-wait.py --sha origin/<base> --ref <base>`. Follow the stage 6 wait limits.
  For several repos, use the merge order in `~/llmfiles/shared/fullsend-multiple.md`.
  A personal repo without a PR merges locally, as [Repo kind](#repo-kind) says.
  At `prod` follow `~/llmfiles/shared/fullsend-production.md` after the base is green.
- **Jira** (`main`, `prod`). Move the ticket to Done once the base pipeline passes at
  `main`, or once production is healthy at `prod`.

### 8. Handoff

Clean up only what this run made and what is safe to lose:

- Stop the servers you started, unless intake asked to leave one running.
- Remove a sibling worktree only when its branch has no uncommitted or unpushed changes.
- A branch is merged when its MR state is `merged`, or, for a local merge with no MR, when
  its tip is an ancestor of `origin/<base>`. Ancestry alone misses a squash merge.
- Delete a local branch only if this run created it and it is merged, with `git branch -D`:
  `-d` refuses a squash-merged branch. At endpoint `branch`, keep it: it is the deliverable.
- Delete the ledger, `.fullsend/` and `fullsend-qa/` once the endpoint is reached.
  A blocked run keeps them, so it can resume.
- At endpoint `main` or `prod`, this run's own worktree can go once its branch is merged,
  when it is a linked worktree, not the repo's main checkout, with nothing uncommitted.
  Inside Orca, leave it for `/orcacleanup` and say so in the report's Open line: Orca
  drops a card's chat with its worktree, and the chat holds the report. Outside Orca,
  remove it as the last action, in the message that holds the report:
  `git -C <main checkout> worktree remove <path>`, then
  `git -C <main checkout> branch -D <branch>`. In worker mode, leave it to the
  coordinator, as `orca-fleet.md` says.

Then report in plain English:

```
<ticket or slug> - <endpoint reached | blocked at <stage>: <reason>>
MRs: <url> (pipeline green|failing: <job>), or branches: <repo>:<branch> (<n> commits)
Verified: <criteria passed>/<total>, <environment>
Open: <blocked stages, unfixed findings, failed criteria, kept branches and worktrees, or "nothing">
Try it: <URL of the server left running, the preview URL, or the command to start it>
```
