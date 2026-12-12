# /fullconduct

`/fullsend` run by the conductor. Follow `~/llmfiles/commands/fullsend.md` with the tool substitutes in `~/llmfiles/opencode/compatibility.md`. Where they disagree, this file wins, and `fullsend.md` wins over `conductor.md`.

## Conductor rules that change

- You commit, granularly, as `fullsend.md` says. The conductor's rule to leave commits to the user does not apply.
- The run ledger and `fullsend-qa/` live in the git directory, not the repo tree. Write them with the shell. The plan and notes live in `.fullsend/` of the checkout.
- The run ends with the `fullsend.md` handoff report, not the conductor's report.

Group related fixes across findings, failed criteria, CI jobs or threads within each
round as in `conductor.md`. Track each outcome separately. Use the builder's passing
evidence for the same inputs. Run only missing, unclear or integrated checks yourself.
Keep every required review, live verification, rerun after changes and pipeline gate.

## Stages

- **Handoff to a new worktree.** Run it exactly as `fullsend.md` says, with `--agent opencode --surface terminal` and `/fullconduct` in place of `/fullsend` in the prompt, so the new session runs on the conductor in the opencode TUI. Orca's chat UI does not show opencode's progress reliably.
- **0. Intake.** Explore the code yourself, or with `explore-flash` for a broad search, and write the file map to the ledger.
- **2. Implement.** Every change, docs included, goes out as a builder brief, routed, retried, escalated and logged as `conductor.md` and `builders.md` say. Review each diff, then commit it. `worker` and `codex-worker` take only escalations. You write any plan and notes, and no step workers run.
- **3. Review.** The locallensedreview skill is not available here. Read `~/llmfiles/commands/locallensedreview.md` and `~/llmfiles/shared/review-lenses.md`, and apply the shared review depth rules yourself. Use the `reviewer` and `reviewer-fast` assignments in `review-lenses.md`, except that the rule-lens bundle runs as `reviewer-flash` instead of `reviewer-fast`. The `reviewer` lenses stay on OpenAI. In the fix round, send findings at the fix bar of `locallensedreview.md` in coherent builder briefs, and you commit the fixes. Fix only findings inside the task's scope. List the rest in the ledger and the handoff's Open line, as stage 2 does with adjacent problems.
- **4. Verify.** Use curl and tests for uncovered criteria. Brief a `worker-flash` with what `fullsend.md` lists only for what they cannot prove, such as the browser check. In the fix round, include every Fail in the builder briefs, before the rerun.
- **6. Green.** Group pipeline failures caused by the change by root cause and include the failing log lines. You commit and push the fixes.
- **7. Land.** Group related thread fixes as in stages 3 and 4. Answer each thread individually. You commit and push the fixes.
