# Builder measurements

Why `~/llmfiles/opencode/builders.md` routes each task kind as it does. Read it before changing that routing.

## Why

- Flash runs on the OpenCode Go plan, which gives it a $100 monthly allowance at $0.15/$0.60 per 1M tokens (double at peak hours), capped at 20% in any 5 hours and 50% in any week. Go's agreement with DeepSeek keeps no data. It was the fastest builder on the fixture. Luna takes its briefs once a cap is hit.
- In the first 14 A/Bs on a real project, Flash won 8, Terra 5, with 1 no winner. Flash won `bugfix` 4 to 3 and `frontend` 2 to 0, lost `feature` 1 to 2, and took 1.7 to 2.7 times Terra's wall time.
- `frontend-logic` moved to Flash on trial after Flash passed all 30 `frontend` runs, while Terra passed 0.97 of 36 `frontend-logic` runs with a 0.03 escalation rate. Judge it by the bar after 20 Flash runs. Moving builders and the rule lenses to Flash cuts the conductor's OpenAI use by about half, and the Opus conductor stays at about half of all tokens.
- Flash needs Global regions enabled in the OpenCode console privacy settings, since DeepSeek hosts it outside Europe and the US.
- Luna costs a tenth of Terra on the API ($0.10/$0.50 against $1/$5 per 1M tokens). Its `-fast` tier saved little time and draws 2.5x of the plan allowance.
- Terra passed every measured brief and the 3-file refactor in the same time as a small task, so it takes the kinds Flash did not win in those A/Bs.
- On `refactor` and `feature` briefs that failed on Terra, DeepSeek V4 Pro and Flash took 19 to 38 minutes each, against Terra's 2 to 11, so those kinds stay on Terra.
- `reviewer-flash` caught 12 of 12 seeded rule-lens defects across 4 real reviews with almost no false positives, at about 300s per review.
- `feature` and `refactor` moved from Terra low to Terra medium after Terra low passed 0.95 of 57 runs each with 3 escalations each, most of the failures from two large tasks. Medium stays on the ChatGPT plan at the same measured speed, while Flash took 1,000 to 3,300s on those kinds against Terra's 150 to 220s.
- Terra's low, medium and default variants ran at the same speed. The Coding Agent Index puts Terra at 48, Luna at 31 and Sol at 54 ([source](https://www.orcarouter.ai/blog/gpt-6-1-terra-benchmark)).
- Sonnet 5.5 was the fastest model measured here, but using Terra keeps all builder work on the ChatGPT plan.
- Haiku 5.5 is not a builder. It was slower than Sonnet on a multi-file task and used about 4x the output tokens ([source](https://chaseai.io/blog/haiku-5-5-vs-gpt-6-luna), [source](https://www.developersdigest.tech/blog/haiku-5-5-vs-gpt-6-luna-subagent)).
- `claude-agent` models draw from the Claude subscription ([source](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)), and `openai` models from the ChatGPT plan.

## Measured speed

`opencode run --auto`, two runs each, seconds. Every run passed its tests, so this compares speed only. Flash was measured on a later day, when Terra took 15.7 and 26.7, and used 1.3 to 2.5 times Terra's output tokens plus reasoning tokens.

| Model | Small task | 3-file refactor |
| --- | --- | --- |
| `deepseek-v4.1-flash` (free tier) | 12.6, 7.6 | 16.7, 17.8 |
| `gpt-6-luna#low` | 21, 17 | 34, 26 |
| `gpt-6.1-terra#low` | 16, 16 | 26, 27 |
| `sonnet#low` | 9, 9 | 9, 9 |
| `haiku` | 8, 11 | 23, 20 |

## Specialist versus general worker

For a routing decision, replay the same representative briefs by kind with
`python3 ~/llmfiles/scripts/harness-eval.py <cases.json> specialist -- <runner>`.
Use the runner contract in README, Comparing harness rules. When `enabled` is false
use the general `worker` role, when true use the routed builder contract. Pin the
same model, effort, tools, write scope and clean starting files on both sides to
isolate the role. A comparison using different deployed models measures the whole
route. Label it separately.

Grade final diffs with identical acceptance checks and seeded defects. Compare
completion, lost checks and new misses before duration and known cost. Include
retries in wall time. Repeat noisy pairs. Use `builder-evals.py summary` for live
pass and escalation rates. Keep offline runs out of the live ledger.
