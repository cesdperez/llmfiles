---
description: Research the latest Anthropic models and the OpenAI models Codex runs (docs, benchmarks, user reports), then propose which model and effort each agent and the session in this repo should run. Adversarially reviewed. Outputs a today-vs-proposed table.
argument-hint: [optional focus, e.g. a model name or "only the agents"]
disable-model-invocation: true
---

# /whichmodels

Decide whether the model and effort pinned to each executor still fits now that newer models exist. Run it after a release, and again a few weeks later once user reports have settled. `$ARGUMENTS` narrows the scope when given.

Propose only. Change no file until I say so.

`L` stands for `python3 ~/llmfiles/scripts/tuning-ledger.py`, which reads and writes the tuning ledger. Its fields are in `~/llmfiles/local.example/tunesetup/ledger.md`.

## 1. Inventory what runs today

Inventory only the rows in scope and their dependencies here. Group rows sharing the same decision for research.
- In-scope `~/llmfiles/agents/*.md`: `model`, `effort`, and the `description` (it says what the agent is for).
- `~/.claude/settings.json`: `model`, `effortLevel`, `modelSettings` (per-model effort overrides), and `env.CLAUDE_CODE_SUBAGENT_MODEL`.
- Which commands dispatch to which agent (`grep -rn` for the agent names in `~/llmfiles/commands` and `~/llmfiles/shared`), so each row has a concrete workload behind it.
- The model rationale in `~/llmfiles/README.md` under "Agents".
- In `codex-reviewer`, the frontmatter pins only the Claude forwarder. The review runs on the `--model` and `model_reasoning_effort` in its `codex exec` command, so read those too. In `~/llmfiles/opencode/agents/`, `reviewer` and `reviewer-fast` pin the same OpenAI model, and the other agents repeat the Claude pins.
- The ChatGPT plan behind Codex (`codex login status`), since its usage limits cap how many reviews can run there.
- Earlier decisions: `L list --source whichmodels`, plus any `rejected` entry about a model or effort. Each one's `reversed_by` names the evidence that would undo it. Check the research for that evidence before changing the row again, and do not reopen a rejected one without new evidence.

Each of these becomes one row of the final table. `codex-reviewer` gets two rows: its forwarder and its Codex model.

## 2. Research the decisions

Compare incumbents with viable alternatives for the workloads in scope. For a full
inventory, screen current Anthropic families, Codex plan models and releases from
both vendors over the last six months. For a focused question, research only the
affected models. Reuse shared evidence across rows.

Cover these four questions inline for a narrow decision. Delegate substantial,
independent comparisons to `worker` in parallel only when useful. Give each a distinct
scope. Record claim, URL, publication date and model version. Stop once more research
would not change a decision. Mark missing or stale evidence.

- **official**: Anthropic and OpenAI model docs, model cards, release posts, pricing, the Claude Code and Codex changelogs, and the Codex usage limits per model on the ChatGPT plan. Cover what each effort level means per model, since a level name does not mean the same amount of thinking across models.
- **benchmarks**: independent results on agentic coding and tool use (SWE-bench Verified/Pro, Terminal-Bench, Aider, LMArena, and similar), with cost per task and latency at the effort level being compared. Vendor numbers count only when an independent result confirms them.
- **field reports**: practitioner reports from Hacker News, Reddit, X, and engineering blogs on coding, reviews, research and long agentic runs. Cover regressions, laziness, over-eagerness, and rate limits. Weight reports from after the first week over launch-day reactions.
- **own runs**: cost per run from `python3 ~/llmfiles/scripts/claude-usage.py --days 14` (`agents.<name>.cost` over `runs`). It blends models and efforts, so split the runs before comparing two settings, and compare only runs that did similar work.

Use WebSearch in `extended` mode for claims from the last month when available.

### Upgrade checks

For each changed model, including an alias that moved, record the old and new
resolved IDs, CLI versions, effort and workload. Check official input, output,
cache read and write prices, cache lifetime and reuse conditions, usable context
and output limits, tool permissions, parallel calls, delegation and resume support.
Flag affected assumptions in pricing, context warnings, compaction, read batching,
review routing and agent definitions. Keep unknowns explicit.

Use the paired runner in `~/llmfiles/README.md` under Comparing harness rules when
a trusted runner and comparable cases are available within the task's permissions.
For `model-upgrade`, map disabled to the incumbent and enabled to the candidate.
Hold fixtures, harness and tools fixed. Include a short task and a long task with
repeated reads and a context warning. Grade tool use, completion after compaction,
required review coverage and write boundaries. Compare lost checks, new misses,
elapsed time and cost across repeated pairs with matched cold and warm caches.
For isolated Claude runs use `claude-usage.py` fields `cache.read`, `cache.write`
and `context.peak_max` (main sessions) for runner telemetry. Leave cost unknown
with unpriced requests or an unexplained cost-state discrepancy.

Then pin the candidate and replay each affected rule off and on separately.
Report regressions, missing trials and the assumptions to revisit alongside the
proposal. A fixture simulation alone cannot justify switching. After adoption use
`L measure` for eligible metrics and `/tunesetup` to check observed cache misses,
compactions and friction against the paired results.

## 3. Draft the proposal

For each row, pick model and effort against that row's workload. Reason from:
- the quality gap on that kind of task, not on headline benchmarks;
- cost per finished task, never price per token. A model with cheaper tokens can cost more per task, because it uses more tokens and turns, crosses a long-prompt price tier, or needs a retry. Add the rework a miss causes in the session that uses the result. Quote the per-task figure and its source for each option, and when none exists, say so instead of ranking by token price;
- how often the row runs, from the own-runs data: cost and latency matter more for high-volume rows than for rare ones;
- effort being re-tuned per release, so compare by the thinking the level buys, not by its name;
- aliases (`opus`, `sonnet`, `fable`, `haiku`) already following the newest model of a family. Propose a pinned ID only when a specific version is the point.
- the Codex and opencode reviewer rows taking an explicit OpenAI model ID, which does not follow new releases on its own. Check it against the newest model Codex offers.

"Keep" is a valid proposal and needs a reason too.

## 4. Adversarial round

Challenge each row from the opposing side. Do this inline for routine, well-supported
decisions. Use an independent `reviewer` for consequential switches, disputed evidence
or a close call. Send just the relevant inventory, sources and draft. Split the two
mandates across parallel reviewers only when both have substantial independent work.
Skip empty mandates.

- **against change**: for every proposed change, make the strongest case for keeping today's setting. Use cost, a regression the research missed, and evidence that is too thin or too early.
- **against keep**: for every "keep", make the strongest case that a change is overdue.

Record a verdict per row (`holds` or `overturned`) with its evidence. Then settle each row in the main session. A row flips only when the opposing evidence is sourced and beats the draft's. When neither side clearly wins, the row stays as it is today.

## Output

A table, one row per thing from step 1:

| Thing | Used for | Today | Proposed |
|---|---|---|---|
| `<agent>` | <workload> | <model> / <effort> | <model> / <effort>, or no change |

Write `Today` and `Proposed` as `model / effort`.

Then one short paragraph per changed row under the table. Each paragraph gives why, the strongest counter-argument, and why it lost. Then one line naming the evidence that would reverse the call, so the next run knows what to check.

End by offering to apply the changes, including the `codex exec` command in `codex-reviewer`, the matching `~/llmfiles/opencode/agents/` pins and the README "Agents" rationale when it no longer matches. Once they are committed, append one entry per changed row with `L add`: `source` `whichmodels`, `status` `applied`, the changed agent files in `files` (an empty list for a settings key), the commit sha or settings key in `where` (`L measure` compares sessions on a setup holding the commit with those before it, and splits a settings key by date), the paragraph's reason in `why` and its reversing evidence in `reversed_by`. Give it a `usage:` metric when one tracks the row, such as the agent's cost or runs, with `baseline_days` set to the period the cost or runs cover. Record a proposed change I leave unapplied as `proposed`, and one I decline as `rejected` with my reason in `note`.
