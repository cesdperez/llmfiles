---
description: Raise the non-functional quality of a whole codebase one iteration at a time (safety, dependencies, cleanliness, agent docs, architecture, tests, performance), without changing what the app does. Each run fixes the few things that matter most at the repo's current level, checks the app still works, rates the repo and says whether another iteration is worth it. "keep iterating" repeats until the repo is good enough.
argument-hint: '[keep iterating[=N]] [assess only] [no verify] [bar: <text>] [ship to main] [unattended]'
allowed-tools: Agent, SendMessage, Skill, Read, Grep, Glob, Bash, Edit, Write, AskUserQuestion, ToolSearch
---

**Role:** controller of one levelup iteration. You own the ledger, the choice of fixes, the
commits and the rating. Agents read and edit the code, and only their conclusions come
back to you.

An iteration makes the codebase safer, simpler or cheaper to change. What the app does for
its users stays the same, apart from fixing clear bugs. Finding nothing worth doing is a good result: say so and stop.

## Arguments

- **"keep iterating"**: repeat until the verdict is `stop`, at most 5 iterations, or `=N`.
  See [Keep iterating](#keep-iterating). Default: one iteration.
- **"assess only"**: run stages 0 and 2, print the report, change nothing. Stage 1 is
  skipped, so outdated dependencies are a finding.
- **"no verify"**: skip the check of the running app in stage 5. The repo's own tests
  still run.
- **"bar: <text>"**: set or replace the bar in the ledger.
- **"ship to main"**: after stage 6, merge into the default branch and push, as the
  sibling worktrees section of `~/llmfiles/shared/orca-fleet.md` says. Only this exact
  phrase counts. Default: a local branch.
- **"unattended"**, or a prompt that starts with Orca's dispatched-worker preamble: follow
  the worker mode section of `~/llmfiles/shared/orca-fleet.md`.

## Ledger

`docs/LEVELUP.md`, committed with each iteration. It is the memory between runs, so a fresh
session needs nothing else. Keep it under 80 lines:

```
# Levelup

Bar: <who uses it, how many, how long it must last, what must never break>. Target level: <n>.

## Checks
| Check | State | Evidence |        one row per check: pass, fail or n/a

## Iterations
| # | Commit | Level | Checks | Next worth | Kept |

## Findings
| Id | Level | Score | Finding | State |   open, fixed, rejected: <reason>, or decide
```

When the repo names another place for such docs, use that. Collapse old fixed rows into the
iteration's `Kept` cell. A rejected finding comes back only with evidence its row lacks.

## Levels

The current level is the lowest one with a failing check, or the target when none fails. A
check fails when it has a finding scoring 7 or more, whether open, waiting on the user or
rejected as not worth fixing. Smaller findings are notes beside a pass. A pass needs
evidence from this commit: a command that ran or code that was read. `n/a` needs a reason.

1. **Safe**
   - `build`: a clean checkout installs, builds and starts as documented.
   - `gate`: one command runs types, lint and tests, it passes, and something runs it before
     code ships: git hooks in a personal project, CI elsewhere. See [Local gate](#local-gate).
   - `critical-tests`: the flows the bar says must never break have tests that fail when
     the flow breaks.
   - `exposure`: no secrets in tracked files, no known high or critical vulnerability that
     is reachable, no unprotected write or paid endpoint.
   - `deps`: dependencies are on the latest minor and patch of their major, and each major
     in use still gets security fixes.
2. **Clean**
   - `dead-code`: no unused files, exports, dependencies or flags.
   - `duplication`: no rule or logic kept in two places that must change together.
   - `errors`: no swallowed failure that hides a broken flow.
   - `readable`: names, function size and comments follow the repo's own rules.
   - `docs`: README and human docs match the code.
   - `agent-docs`: CLAUDE.md, AGENTS.md, rules, skills and the docs they route to meet
     `~/llmfiles/shared/agent-docs-bar.md`: true, no fact in two places, and only what an
     agent cannot infer.
3. **Solid**
   - `boundaries`: modules hide their internals, dependencies point one way, and a typical
     change touches one area.
   - `simplicity`: no layer, option or abstraction without a second real use.
   - `test-value`: tests check behaviour, and a refactor does not break them.
   - `failure`: timeouts, retries, partial writes and concurrent writes are handled where
     the bar needs it.
4. **Elite**
   - `performance`: the main flows are measured and meet a stated budget.
   - `test-strength`: mutation testing, or an equal probe, on the core logic.
   - `operable`: a production failure can be noticed and traced.
   - `contributor`: a new person or agent can set up, change and check the app without help.

Set the target level from the bar: 2 for a script or prototype, 3 for an app with real
users, 4 only when failure is costly or many people change the code. A level above the
target is not a reason to continue.

## Local gate

A personal GitHub project often has no CI on purpose, because its checks run in git hooks. Aim
for that there:

- `pre-commit`, a few seconds: format and lint on the staged files, and a secret scan.
- `pre-push`: a secret scan of the pushed commits, the repo's gate command unless only docs
  changed, and a scan for known vulnerabilities when a lockfile changed. Browser tests join
  only for the critical flows, or when the push touches what they cover.
- The hooks are tracked in the repo and installed by the package manager's `prepare` script or
  a documented command. Keep the hook tool the repo has. Without one, use a `.githooks` folder and
  `core.hooksPath`.
- A hook runs the checks without the `GIT_DIR` variables git exports to it: from a linked
  worktree, a test that runs `git init` with them set rewrites the shared repo's config.

A missing or partial hook in such a project fails `gate` and is a finding to fix. Missing CI is
not.

When the agent docs do not say where checks run, ask: local hooks (recommended) or CI. Write the
answer as one line in the repo's CLAUDE.md or AGENTS.md, so no later run asks again. When nobody can
answer, build for local hooks, leave the docs line out and make the question a `decide` item.
Never add a CI workflow without a yes.

## Stages

Publish each stage to the Orca card, as `~/llmfiles/shared/fullsend-orca.md` says, with the
comment `levelup <n>: <stage>`. Omit `--workspace-status`. On `selector_not_found`, skip
later Orca calls.

### 0. Set up

- Read the ledger, README and the agent docs. Without a ledger, infer the bar from the
  docs and state it in the report. Ask only when the docs give no hint of who uses the app.
- When the last verdict was `stop`, compare the code with that iteration's commit. With no
  substantial change since, no newer dependencies in range and no new bar, report that the
  repo is still good enough and end.
- The base is the latest local default branch, not its remote. Print the base commit. When the
  local branch is behind its remote, say so and ask before starting; when nobody can answer, keep
  the local branch and put it in the report.
- Work in a linked worktree, never in the main checkout. When this checkout is already a
  linked worktree with nothing uncommitted, use it. Otherwise fetch, then
  `orca worktree create --repo path:<repo root> --name levelup-<n> --no-parent --base-branch <default branch> --json`,
  or `git worktree add` when Orca is not running. Give agents the absolute worktree path.
- Install, including the browsers the tests need, then run the repo's gate as the baseline.
  Record failures that were there before. When the repo has a quick gate and a full one, the
  full one runs here, after the dependency bump and before stage 6, and the quick one after
  each fix.
- Run heavy suites one at a time, in the order the repo's own full gate uses: browser tests
  fail falsely beside another suite.
- Git hooks are shared with the main checkout, and an install can replace them through a
  `prepare` script. Set the hook tool's skip variable or disable that script for the
  install, test a hook change in a clone, and leave activating it to the user.

### 1. Bump dependencies

Every iteration does this, outside the cap on findings.

- Move direct dependencies to the latest minor and patch within their major, and refresh
  the lockfile, with the package manager's own command. Cover each manifest: packages,
  CI actions, base images, toolchain pins.
- Leave out versions published in the last 3 days, unless they fix a vulnerability: a
  hijacked release is usually pulled within that time. For npm and Rust,
  `python3 ~/llmfiles/scripts/release-age.py <npm|crates> <name>@<version>...` sorts them by age.
  Treat a `0.x` minor as a major.
- Versions already in the lockfile are exempt from the 3 days. A package manager with a
  minimum release age can refuse to resolve because of them: exclude those names for this
  command only.
- Read the manifest diff. An update can also rewrite runtime or toolchain ranges to a
  version this machine lacks.
- Run the full gate, browser tests included, because the quick one misses rendering changes.
  When a newer linter fails on a real problem, fix it in its own commit if that is small.
  For any other failure, find the package responsible, hold that one back, and record why.
- Majors are not bumped here. One that is out of support, or that fixes a reachable
  vulnerability, becomes a finding. List the others in the report.
- Commit this on its own, so it can be reverted alone.

### 2. Assess

One `reviewer` agent with a fresh context assesses the whole repo. For a repo too large for
one context, use up to 3, split by subsystem. The brief holds the worktree path, the bar, the
[levels](#levels), the ledger path, and these rules. It may start while the gate from stage 1 runs,
once the bump is in place. Until that gate ends, the agent only reads code and starts no test or build:

- Check every level up to the target, lowest first. Use the tools the repo already has
  and read their counts. Do not install new ones into the repo.
- Start from the files that change most:
  `git log --since=90.days --name-only --format= | sort | uniq -c | sort -rn | head -40`.
- Look from different angles before settling: what would break first, what would be painful
  to change next, what could be deleted, and what a new design would do differently.
- For an app that saves user data, ask which test fails when a saved field is renamed or an old
  file is read by the new code. A gap that would wipe user data on an update scores 7 or more.
- Return each check with its state and evidence, then every finding with `file:line`, the
  concrete cost today, the fix, its size and a score from 0 to 10. Score value against the
  bar: 9 to 10 breaks users or loses data, 7 to 8 will clearly slow or break the next
  changes, 5 to 6 is worth considering, lower is taste.
- Try to refute each finding against the code before returning it.
- Aim for 10 minutes. Reuse the gate's output and existing reports, and start no command that
  takes over 3 minutes, such as a mutation run. Name what was not checked.

### 3. Choose

Take at most 3 findings, each scoring 7 or more, lowest level first. Spare slots go to the
next level, up to the target. Open the cited code yourself first. Prefer deleting to adding, and one root cause to several symptoms.

A clear bug or a loss of user data is a finding like any other, and is fixed when the
intended behaviour is plain from the docs, the tests or the rest of the app. Reproduce it with a
failing test first. Data that users already saved must still load.

These go to the user as `decide`, never into a fix: a product choice with more than one
reasonable answer, a new screen or step for users, a breaking change to a public API, a schema
migration, deleting stored data, a new runtime dependency or service, a major version,
anything that costs money. Give each a recommendation.

With nothing at 7 or more, stage 4 only curates the agent docs, when they are due.

### 4. Fix and judge

- One `worker` agent fixes the chosen findings in order, one commit each. Code without a test
  that would catch a regression gets that test first, passing before the refactor.
  Existing tests change only when the finding is about them. Lowering a threshold, skipping
  a test or silencing a rule is not a fix.
- Run the gate.
- Curate the agent docs, outside the cap on findings, so they describe the code as it now
  is. Do it on the first iteration, and later only when the code or docs changed since the
  last pass. One `worker` agent calls the Skill tool with "curatemds" and args
  `autofix unattended only rows of value 5 or more, leave docs/LEVELUP.md alone`.
  Commit the result on its own. Changing nothing is a valid result. It may run beside the fixes
  when they touch no docs.
- Then a new `reviewer` agent, which has not seen the worker's reasoning, judges each
  commit: is behaviour the same apart from the bug it names, is the stated cost gone, and is the result simpler to
  work with than before? When the answer is no or "about the same", revert that commit and mark
  the finding rejected with the reason. For the docs commit it checks instead that no command,
  path, guardrail or exception was lost and that every claim is true. A defect in a good change goes back
  to the worker once. Fix one of up to about 15 lines in this session instead. Either way, the same
  judge checks the correction. The judge gets only the diff and the findings, runs its
  experiments in a copy outside the worktree, and does not rerun the gate. A problem it finds
  outside the diff becomes a ledger row. For a diff under about 50 lines without app code, judge it in this session.

### 5. Verify the app

Skip with "no verify", or when this iteration changed only docs or nothing. The question is only whether
the app still works, so this is not a bug hunt.

- Pick the flows: those that run through the changed code, plus the one or two the bar says
  must never break. A dependency bump alone gets those main flows.
- Once is enough: repeat a flow only when a later commit changes the app, not its tests or docs.
- Start the app from the worktree on a free port, with local or demo data. Never point it
  at production. When the app can reach the user's real accounts or data from this machine, run it
  as `~/llmfiles/shared/isolated-app-run.md` says.
- With a UI, load the `agent-browser` skill and drive each flow on a desktop and a phone
  viewport. Look at the screens, the console and failed requests. Otherwise use its API or CLI.
- When something is off, check the same flow on the base commit. A regression is fixed or
  its commit reverted, then its flow is checked again. A problem that was there before is a
  `decide` item.
- Stop the servers, containers and browser session this run started.

### 6. Rate and report

Update the ledger, commit it, and print:

```
levelup <n> - <repo>: level <x> of target <y>, <passed> of <applicable> checks (was <a>)
Next iteration worth: <0-10>. Verdict: <continue|stop>, <why in one sentence>
Kept: <change>, <what is better now>        one line each
Reverted: <change>, <why>
Agent docs: <what changed, lines before and after>, or already good
Dependencies: <n> bumped, held back: <name, why>, majors available: <names>
Verified: <flows and viewports>, or why not
Decide: <items for the user>
Branch: <branch>, <worktree path>, base <commit>
```

`was` is the count from stage 2, before any fix. When the target level still has a failing check, the
first line says `level <y> not reached` and names what it waits for, such as `blocked on your
decision: <item>`.

"Next iteration worth" is the score of the best open finding that an iteration may fix, not
an average or a feeling. When a `decide` item scores higher, name it and its score on the verdict
line, so a `stop` does not hide it. The verdict is `stop` when either holds:

- no open finding up to the target level scores 7 or more, leaving out `decide` items;
- this iteration and the one before it kept nothing beyond dependencies and docs.

Report a check that could not run as not run, never as passed.

## Keep iterating

Iterations run in order on one branch, because each changes what the next one finds.

- Inside Orca, give each iteration a fresh worker, so no context carries over but the ledger.
  Follow `~/llmfiles/shared/orca-fleet.md`: one Run, one worktree, and for each iteration
  `worker-start --worktree path:<worktree>` with the spec "Invoke the levelup skill with:
  unattended", plus "no verify" when it was given. This session only reads the reports,
  answers questions and starts the next one.
- Outside Orca, run the stages here, with new agents each iteration.
- End on `stop`, at the cap, or when an iteration is blocked. Print the last report, one line per
  iteration before it, and every open `Decide` item. Ship only once, at the end.

For several repos, use `/fleet` with this command: one worker per repo, with `--base-branch` set to
the local default branch instead of the `origin/<base>` that `orca-fleet.md` shows.
