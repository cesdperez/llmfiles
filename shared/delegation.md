# Claude executors

Use the named agents in `~/llmfiles/agents/`. Each pins its own model and effort.
A fork inherits the session model and effort. Fork only when the task needs the
conversation itself.

- `worker` changes code and investigates. `worker-fast` handles known steps.
- `reviewer` and `reviewer-fast` audit read-only.
- `Explore` locates code.

Weigh context warnings, remaining space, cache reuse, reload cost and the need for
independent judgment when continuing, compacting or handing off. Elapsed time alone
does not decide whether to reuse an agent.
