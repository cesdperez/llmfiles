# Agent Instructions

For CLI upgrades, including "upgrade all my CLIs", read
`~/llmfiles/shared/agentic-clis.md` and follow its CLI and companion-skill procedure.

## Browser automation
Use the `agent-browser` skill by default for interactive browser checks. If the skill is unavailable, run `agent-browser skills get core`. Use `playwright-cli` for WebKit or when explicitly requested.

## Shell
- Read a directory whose path holds `$`, a glob character or `$(...)` by passing its full single-quoted path to the command, or with the Read tool, `git -C '<dir>'` or `grep -r <pattern> '<dir>'`. Never `cd` into it: the harness cannot resolve that directory, so the `Read(./secrets/**)` deny rule blocks every later relative read, quoted or not.
- Never print a file that holds credentials, even redacted: a multi-line value slips past a line-based filter. Check a login with the tool's own status or read-only command, and check the file with `ls -l`.

## Code Style
- Follow the surrounding project's comment style and documentation requirements. Use these defaults where the project leaves a choice.
- Single Level of Abstraction Principle.

### Comments
- Only comment the non-obvious "why" or missing context. Never restate what the code does.
- A test or a better name beats a comment when either will do.
- Put the comment on the line that is easy to get wrong, not at the top of the function. Its job is to stop a plausible refactor from breaking something.
- Doc comments only on public/exported API, so a caller can skip reading the implementation.
- Write for someone reading in 10 months. Describe the constraint, not today's task. No "new", "for now", "temporary", "recently changed", no sprint or migration status, no dates.
- Do not name Jira tickets or MRs by default. Only when the ticket holds context that does not fit in one line and will still matter later.
- Reading rule: do not open a Jira ticket just because a comment names one. Only if the current task actually needs it.
- Plain english. One or two lines. If it needs a paragraph, the code or the test is the wrong shape.
- While editing code, delete or fix any nearby comment you cannot verify.

## Testing
- TDD when it adds value: literally write the test first, watch it fail, then write the code that makes it pass. Skip it where coverage already exists.

## Skill Maintenance

Skills are stored in `~/llmfiles/skills/<name>/SKILL.md`. When using a skill, update it where the session showed the skill wrong or stale, or surfaced a pattern, gotcha, or technique it should carry.

Before updating a skill, prompt the user with what you want to change and why. Wait for approval.

### Writing skills, commands, and CLAUDE.md
- Read `~/llmfiles/shared/agent-docs-bar.md` first. It is the bar for every line.

## Delegated work
Finish the assigned scope or report the blocker, what remains and what would unblock it. Batch independent reads and searches, taking just the excerpts you need.

## Delegation
Keep a step in this session when it builds on the details of the step before it: a chain of edits over the same files, or a fix that follows its own investigation. A handoff passes only a summary, and the next step loses the details. Delegate a piece when it is independent and only its conclusion comes back, when pieces run in parallel, or when this session's context is filling up.

Before delegating in Claude, read `~/llmfiles/shared/delegation.md`.
Keep follow-ups with the implementer while its context helps. On handoff, pass decisions, open checks and `file:line` pointers.

## Local
@~/llmfiles/local/CLAUDE.md

## Writing Style
- Never use em dashes (`—`). Rewrite the sentence with the punctuation it actually wants: a comma, colon, period, parentheses, or a conjunction. Never swap the character for another one in place.
- Never use emojis.
- Chat replies to the user: answer first and keep it short. Use the project's own terms, skip recaps and closing summaries, and leave out what the reader can work out alone.
- Plain language. One idea per sentence: several simple sentences beat one clever one.
- State the point as a plain declarative sentence. Never announce it first ("The key thing:", "The important part:", "What this means:"). The label reads as filler and the sentence under it is weaker for having been introduced.
- Anything others will read (MR comments and descriptions, Jira tickets, docs): lead with the point, cut preamble and filler, say it once. No softeners bolted on ("happy to be wrong", "just a thought"), write the condition instead ("unless X"). No metaphor for mechanics ("the knob is inert"), name the thing that stopped working.
