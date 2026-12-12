---
description: Review my Claude Code setup over the last period, every 1 or 2 weeks. Measures usage with scripts, reads the transcripts for friction, work outside the commands, base context and the costliest command's economics, checks new outside evidence, compares with the run before, and proposes changes to commands, agents, settings and schedules. Proposes only.
argument-hint: '[days] [focus: a command name, "cost", "speed" or "quality"]'
disable-model-invocation: true
---

# /tunesetup

Find what in this repo costs money, time or rework, and propose the changes that fix it. `$ARGUMENTS` may hold the period in days and a focus. Without a period, use the days since the newest `~/llmfiles/local/tunesetup/<date>/`, or 14 when there is none. A command name as focus limits the friction read and the report to that command. `cost`, `speed` or `quality` limits the report to that group.

Propose only. This command edits two files: the price table in `~/llmfiles/scripts/claude-usage.py` (step 2) and the tuning ledger. Everything else waits for my answer at the end.

`D` is today's date, and `~/llmfiles/local/tunesetup/D/` holds this run's files. `L` stands for `python3 ~/llmfiles/scripts/tuning-ledger.py`.

## 1. Read the ledger and the previous run

`~/llmfiles/local/tunesetup/ledger.jsonl` is the one record of proposals and changes across runs, from this command, `/whichmodels` and by hand. Its fields are in `~/llmfiles/local.example/tunesetup/ledger.md`. Read and write it only through `L`, which rejects an invalid entry.

- `L pending` lists, for each `proposed` entry, the commits on `main` since its date that touch its files, and the settings keys it names, which no commit shows: read those settings yourself. When a commit or a setting makes the change, run `L set <id> status=applied where+=<sha> date=<date applied>`; `+=` appends, so a settings key already in `where` stays. A proposal not applied yet stays `proposed` and is listed as pending.
- `L list --status rejected` gives the proposals I declined, with my reason in `note`. Do not propose one again unless this period brings evidence it did not have.
- `L list --open` gives the applied entries with no verdict and a week of data since their date. Step 2 measures them.

Read the newest earlier run directory, if there is one: `usage.json`, `stages.json` and `report.md` where available. The periods can differ in length, so compare rates: per session, per run or per day, never totals.

Read the period's changes and measurements that bear on the focus. Skip unrelated builder and review benchmarks.
- `git -C ~/llmfiles log --since=<period start> --stat main`: which files churned. A file changed many times is a candidate for a structural fix rather than another edit.
- `python3 ~/llmfiles/scripts/builder-evals.py summary` and `python3 ~/llmfiles/scripts/builder-evals.py usage`: the opencode conductor's ledger.
- `~/llmfiles/local/review-bench/results.md`, when it exists: the review benchmark.

## 2. Measure

Create the run directory. Run usage and friction in parallel. Include stages for a general review, a /fullsend focus, or when /fullsend timing bears on the question. Skip missing stage files in comparisons.

```bash
python3 ~/llmfiles/scripts/claude-usage.py --days <days> > ~/llmfiles/local/tunesetup/D/usage.json
python3 ~/llmfiles/scripts/fullsend-stages.py --days <days> > ~/llmfiles/local/tunesetup/D/stages.json
python3 ~/llmfiles/scripts/session-friction.py --days <days> [--command <focus>] > ~/llmfiles/local/tunesetup/D/friction.json
```

If `usage.json` has `unpriced_requests`, load the `claude-api` skill, add each missing model's list prices to `PRICES` in `claude-usage.py`, set `PRICES_CHECKED` to `D`, and run it again. Name that edit in the report so it gets committed.

`usage.json` holds `headline`, the flat metrics the next run compares, plus cost by model, command, agent type and context size, cache misses by idle gap, compactions, tool mix and result sizes, and main-session idle time while subagents run. `stages.json` holds minutes per `/fullsend` stage. `cost_state_check` compares the script's cost with Claude Code's own on the `sessions` whose totals are complete: a gap over 5% means the prices or the deduplication are off, so say so before using the dollar figures.

Each session in these outputs carries `setup_rev`, the commit `main` of `~/llmfiles` pointed at when it started. Then settle the open entries from step 1 with `L measure --days 28`. It reads the transcripts once, and per entry compares the sessions whose `setup_rev` holds every sha in its `where` that resolves with the sessions whose `setup_rev` holds none of them. When no sha resolves or `main` never held them all, it splits by the entry's date instead, and the result says `split: date`. With no session before the change in the period, it compares with the entry's `baseline`. Each side's days are the time in the period that `main` spent on a setup of that side, and it scales a period total to `baseline_days` over those days, and writes `measured`, `measured_before`, `moved` and `verdict`. An entry with `hand_counted` goes to the friction analysis, which counts it again the way its `note` says; record the count with `L set` as the ledger format describes. A `moved` of `against` leaves the verdict to me.

## 3. Friction and outside evidence

Select analyses after measuring. Handle a small sample yourself. Split large independent analyses among up to five parallel `worker` agents, one per selected analysis at most. Keep open ledger hand counts even when the report has a narrower focus.

- For one command, read its friction and relevant costs or timing. Skip unrelated commands and setup-wide analyses.
- For cost or speed, trace the largest relevant costs or delays. Include base context when overhead matters. For quality, start with corrections, missed findings and rework.
- For a general review, cover each analysis with data. Skip empty groups. Look for outside evidence on the changes under consideration.

Return counts, an example with session id and date when available, and what works.

**Friction.** Give it `friction.json`, the commands in scope, the rejected ledger entries, and the open hand-counted entries to count again.
- It reads the extracts one command at a time: `jq '.sessions[] | select(.command | startswith("<name>"))'`.
- It opens one session with `session-friction.py --session <id>` when an extract is too short to judge.
- It reads `~/llmfiles/commands/<name>.md` and the files it loads.
- Problems to look for: human corrections, stalls and interrupts, rework loops, skipped or useless steps, thin briefs, review findings that were noise, bugs the review missed, and repeated tool errors.
- Each problem has a count as n of m sessions, one quoted example with session id and date, and the `file:line` that causes it.
- Check session `problems` and `scheduled_runs` for missing credentials, unavailable tools and incomplete work. Count affected attempts by command over all recorded attempts, including failed, timed-out and unfinished runs without transcripts. Cite command and start time for these. An unfinished run may still be active. Distinguish recovered errors from missing output and keep attempt counts separate from session counts.

**Outside evidence.** Give it the previous run's date, or the start of the period. It gathers only what was published since then: the Claude Code changelog and docs, benchmarks on code review, orchestration and cost, and practitioner reports. Each claim gets its URL, publish date and a tag: `official docs`, `benchmark`, `vendor claim` or `anecdote`. It reports only claims that bear on a command, agent or setting in this repo.

**Work outside the commands.** Give it `friction.json` and `usage.json`.
- `outside_commands.sessions` lists the sessions a person ran without a command, by first prompt, and `commands["(none)"]` in `usage.json` gives their spend. It clusters the first prompts into shapes of work and names each shape with 4 or more sessions as a candidate for a command, a schedule or a standing rule.
- `retyped_phrases` holds phrases typed in 4 or more sessions. A phrase retyped as an instruction (a target, a format, a stopping point) is a candidate default.
- `outside_commands.redirects` counts follow-ups that turned a session around, by kind. It quotes the shape they cluster in.

**Base context and settings.** Give it `usage.json` and `~/.claude/settings.json`.
- `base_context.first_request_ctx` gives the tokens each agent type carries on its first request, and `base_context.skills` the skills listed against those invoked.
- It compares the installed plugins and MCP servers (`enabledPlugins` in settings, `claude mcp list`) with `base_context.plugin_calls` and `base_context.mcp_calls_by_server`, and `tools.calls_by_key` (`Bash: <head>`) with the permission rules and hooks.
- It compares `autoMode.environment` with the repos the work ran in, `base_context.sessions_by_project`.

**Economics of the focused command or the costliest relevant one.** Give it `usage.json`, `stages.json` when available and that command's sessions in `friction.json`.
- Use `commands` for per-command totals and medians. Only use `command_economics` for the command it names. It holds cost by role, cost and minutes by change size (lines in git's shortstat), minutes waiting on me against working, and outcomes (MR or PR created, pushed, neither).
- Review and verify yield comes from the reviewer and verifier reports in `friction.json`: findings raised, findings kept in `review_tables`, and pushback.
- It reads what I typed in those sessions for work the command leaves to me, such as admin after the MR.

For the batch-read reminder, use [paired runs](../README.md#comparing-harness-rules). Compare total cost and wall time alongside completion and regressions. Without paired runs, propose a test and leave savings unknown.

Model and effort choices belong to `/whichmodels`. When the numbers suggest one is wrong (an agent type's cost against its work, a model or effort nobody pinned), say to run `/whichmodels` and why. Do not propose the change here.

## 4. Draft the proposals

A proposal may be structural: a new command, a schedule, a settings change or a stage replaced, not only an edit to a file. A change to what the permission classifier trusts (`autoMode`, `permissions`) is drafted for me to apply, never applied by an agent, because it widens what runs without asking.

Score each proposal 0 to 10 for value: money, minutes or rework saved, against the cost of the change. Only proposals scoring 7 or more go into the ledger and the report's tables. List the rest as one line each under the bar. At most about 8 proposals per run carry a metric, so their verdicts can be told apart. Keep the 8 with the highest score.

Each proposal has:
- the files to change and the change in one line;
- evidence from the transcripts or the numbers: n of m runs, or a dollar or minute figure;
- the expected effect, with estimates marked as estimates;
- the metric it should move, as a path into this run's script output, with its value now as the baseline, and `baseline_days` set to `<days>` when the metric is a total over the period. Use a hand count only when no script measures it, and say in `note` how to count it again.

Append each one with `L add` as `proposed`, `source` `tunesetup`, dated `D`. The id it prints is the proposal's id in the report.

Outside evidence alone supports only "test this", never a change. Prefer one change at a cause over several at its symptoms. A secret found in a transcript is reported by session and date, never by value.

## Output

Write `report.md` in the plain style of this repo's commands: tables first, under about 900 words.

```
tunesetup D, <days> days, <sessions> sessions, $<total> list price

Since last run
| Metric | Then | Now | Change |

Settled since last run
| Id | Change | Metric | Baseline | Now | Moved |

Proposals: review quality / cost / speed and stalls / tool friction / work outside the commands / base context
| Id | Score | File | Change | Evidence | Expected effect |

Under the bar: one line each, with its score.

Test this: one line each, with its source.
Leave alone: 3 to 6 lines on what the data shows working.
Secrets: session, date and kind, when any were found.
```

Under the tables, at most two lines per proposal that needs more than its row. An entry that moved `against` gets a line suggesting to revert or rework it. Pending proposals get one line each. Skip a section that has nothing.

End by asking which proposals to apply, and what to do with each entry that moved `against`. Group the accepted proposals by the files they touch and offer to run them with `/fleet`, one item per group. Accepted ones stay `proposed` until a commit applies them. For each one I decline, run `L set <id> status=rejected note="<my reason>"`. For an entry I revert, set `status=reverted verdict=reverted`; for one I keep, `verdict=kept`.
