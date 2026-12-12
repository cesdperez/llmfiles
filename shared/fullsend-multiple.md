# Multiple sources or repos

## Several sources

Several sources are one run, because a run pays for its review, verify, MR and pipeline
whatever its size. Read every source at intake and ask their questions in one batch.

- One branch and one MR per repo. Each commit delivers one source and carries that
  source's key.
- Wherever a stage names the Jira key in a branch, worktree or file name, use the first
  ticket's.
- Verify proves the acceptance criteria of every source, and the MR description links
  every ticket.
- Every Jira step runs for each ticket.
- The ledger lists every source, and matches a later run that names the same ones.
- In worker mode, an item the coordinator sends before stage 3 joins the run as one more
  source.

## Several repos

- Work in the current checkout for the home repo. For each other repo, add a sibling
  worktree `<repo>-<jira-key>` from the base and record its path. Inside Orca, register the
  repo with `python3 ~/llmfiles/scripts/orca-add-repo.py <repo root>`, then create the
  worktree with `orca worktree create --repo path:<repo root> --name <repo>-<jira-key>
  --parent-worktree current --base-branch origin/<base> --reference <jira-key> --json`,
  so its card links the ticket. `worktree set` cannot add the link later. Without a ticket,
  leave out `--reference`: Orca reads its value as a Jira key.
- At a hub outside Orca, leave the home checkout on its branch and use git worktrees for every involved repo.
- When nesting multiple worktrees in Orca, the first takes `--parent-worktree current`, and the others take
  `--parent-worktree path:<first worktree>`, so the run folds under one card.

With MRs in several repos, merge in dependency order (provider before consumer) and wait for each base pipeline before the next merge.
