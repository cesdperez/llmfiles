# Claude executors

Use the named agents in `~/llmfiles/agents/`. Each pins its own model and effort.
A fork inherits the session model and effort. Fork only when the task needs the
conversation itself.

- `worker` changes code and investigates. `worker-fast` handles known steps.
- `reviewer` and `reviewer-fast` audit read-only. For a second model family on
  correctness, follow `~/llmfiles/shared/review-lenses.md`.
- `Explore` locates code.
- `codex-worker` and `codex-reviewer` forward to Codex on the ChatGPT plan.
  Prefer `codex-worker` for self-contained, offline work that needs no follow-up
  in the same context. Each follow-up starts Codex fresh.

On a usage limit, skip any fallback that duplicates a completed or concurrent review.
Otherwise rerun the same brief across providers. Pair `codex-worker` with `worker`
and `codex-reviewer` with `reviewer` in either direction. If the Codex forwarder also
hits the Anthropic limit, run its `codex exec` command directly with Bash.

Weigh context warnings, remaining space, cache reuse, reload cost and the need for
independent judgment when continuing, compacting or handing off. Elapsed time alone
does not decide whether to reuse an agent.
