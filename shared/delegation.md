# Claude executors

Use the named agents in `~/llmfiles/agents/`. Each pins its own model and effort.
A fork inherits the session model and effort. Fork only when the task needs the
conversation itself.

- `worker` changes code and investigates. `worker-fast` handles known steps.
- `reviewer` and `reviewer-fast` audit read-only. For a second model family on
  correctness, follow `~/llmfiles/shared/review-lenses.md`.
- `Explore` locates code.
- `codex-reviewer` forwards an audit to Codex on the ChatGPT plan. Each follow-up starts
  Codex fresh.

Weigh context warnings, remaining space, cache reuse, reload cost and the need for
independent judgment when continuing, compacting or handing off. Elapsed time alone
does not decide whether to reuse an agent.

## When Astra is unavailable

`codex-reviewer` in Claude Code, and `reviewer` and `reviewer-fast` in opencode, run on
GPT-6.3 Astra. It is unavailable on a usage or rate limit, an expired login, a missing
model, a timeout, or a provider error that survives one retry. `codex-reviewer` retries by
itself and then starts its report with `CODEX UNAVAILABLE`. A review that finds nothing, or
that you disagree with, is not unavailable.

- Send the same brief unchanged to the Anthropic reviewer: `reviewer` in Claude Code,
  `reviewer-opus` in opencode. Skip this only when that reviewer already has the same brief.
- Do not call Astra again in this run.
- Say in the review report that the fallback ran and why. Present the result as one model
  family, and mark a requested second-family pass as missing.
