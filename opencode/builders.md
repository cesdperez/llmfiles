# Builders

Which builder takes a brief, by task kind. Check how each one does with `python3 ~/llmfiles/scripts/builder-evals.py summary`. The measurements behind these choices are in `~/llmfiles/opencode/builder-measurements.md`. Read it only to change the routing.

## Routing

| Task kind | Builder | Model |
| --- | --- | --- |
| `mechanical`, `bugfix`, `frontend`, `frontend-logic`: renames, boilerplate, config, test scaffolding, docs, bug fixes, UI work, UI logic and browser debugging | `builder-flash` | `opencode-go/deepseek-v4.1-flash#low` |
| `feature`, `refactor`: normal features and refactors | `builder-terra-medium` | `openai/gpt-6.1-terra#medium` |
| `infra`, `long-context`: shell-heavy debugging, and reading big files or logs | `builder-terra` | `openai/gpt-6.1-terra#low` |

Use the task kind names above in briefs and ledger rows. When a brief fits no row, send it to `builder-terra`.

Move a kind by its real runs in the summary's `by_kind`. The summary's `flags` list every kind that misses this bar, and `BAR_*` in `scripts/builder-evals.py` must match it. A kind misses the bar only when the 95% Wilson bound of its rate is past the bar too, so one heavy task cannot flag a kind on its own. A kind stays on Flash while Flash holds a `pass_rate` of at least 0.95 and an `escalation_rate` of at most 0.03 over at least 20 runs, and goes back to Terra when it misses either. To try a Terra kind on Flash, move it and judge it by the same bar after 20 runs. Move nothing to Flash while its `quota_error_rate` is above 0.1, since each quota hit costs a second builder run. When a kind sits on the bar, or before trying a new model, run an offline eval rather than deciding from noisy ledger windows. Judge a switch before and after by comparing `summary --since <switch date>` with the window before it.

## Other conductor roles on Flash

- The rule-lens bundle of a review runs as `reviewer-flash`. The `reviewer` lenses (correctness, security) stay on Sol.
- Browser checks and other verify steps the conductor's shell cannot prove run as `worker-flash`.
- Broad code searches run as `explore-flash`. A search only reads and returns paths, so a miss costs one more search.
- The escalation target stays on Sol, so a Flash diff is never rescued by Flash.

## Quota fallback

When a Flash agent stops on a usage or rate limit instead of failing the task (a 429, `provider.free-limit`, `provider.rate-limit`, `provider.quota`, or any other error about usage or limits), send the same brief unchanged to its fallback at once: `builder-flash` to `builder-luna`, `reviewer-flash` to `reviewer-fast`, `worker-flash` to `worker`, `explore-flash` to `explore`. This is not a retry or an escalation. A task failure on Flash follows the normal retry and escalation path.

## Escalation

After a failure, a narrowed retry in a fresh session, and a second failure:

- `builder-flash`, `builder-luna`, `builder-terra` and `builder-terra-medium` go to `codex-worker` (`gpt-6.1-sol#high`), which stays on the ChatGPT plan.
