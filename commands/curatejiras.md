---
description: Bring my Jira tickets in line with my recent GitLab work. Sets the status from the MRs and prod deploys, creates PE tickets for work that has none, adds current work to the active sprint and sets priorities. Say "dry run" to only list the changes.
argument-hint: "[dry run] [since YYYY-MM-DD]"
disable-model-invocation: true
---

# /curatejiras

Make Jira show what I did and what I am doing. The scope is my own tickets, the tickets my MRs
name, and my MRs that have no ticket.

## Step 1: gather

```bash
python3 ~/llmfiles/scripts/jira-curate.py gather [--since YYYY-MM-DD]
```

It is read-only and takes about a minute. The window starts at the last run in
`~/llmfiles/local/curatejiras.json`, or 10 days ago without one. My open tickets are always in
the output, however old. `--help` explains the fields. The home project, called PE below, is
`team_jira_project` in `~/llmfiles/local/work.json`.

A lookup in `errors` failed, so its ticket stays as it is and goes in the report.

## Step 2: decide

`suggested` is what the MRs alone say. Compare it with `status`. Where they differ, read the
acceptance criteria and the comments (one `twg jira workitem get <KEYS> --comments`) before you
decide, because the last comment often says what is still open.

| MRs of the ticket | Status |
|---|---|
| An open draft, or work left that no MR covers | In Progress |
| Open and out of draft, and they finish the ticket | In Review |
| All merged, not all in prod, no work left | Ready to Deploy |
| All merged and in prod, or the repo has no prod, no work left | Done |

- Work left includes a check, a decision or a cleanup that the ticket asks for. When only a test
  by a person is left, use QA Testing.
- Keep Blocked while its reason still holds. Move a ticket to Blocked when everything left waits
  for someone else.
- `waiting` with a `last_prod_deploy` from long before the merge means the repo no longer records
  its deploys. Check the deploy job of the main pipeline instead.
- A fork or a library with no prod environment is live only when the repo that ships it is.
- Reopen a Done ticket only when an open MR out of draft does work the ticket asks for.
- Leave epics alone, and tickets with no MR unless a comment shows that the status is wrong.

**Tickets outside PE**: change only the status, and only when `mine` is true. Sprint, priority and
description belong to the owning team. For the others, report a mismatch.

**`no_ticket`**: first look for a ticket that already covers the MR, and link it in step 4. Group
the rest by outcome, one PE ticket per group rather than per MR. Skip throwaway tests.
**`branches`**: work I started without an MR. Treat it like a draft when it is mine and real.

**Sprint** (PE only): put a ticket in `active_sprint` when I worked on it since the sprint's
`startDate`, or when it is In Progress, In Review or Ready to Deploy. Work that finished before
that date stays where it is, because it belongs to an earlier sprint.

**Priority** (PE only): Urgent for a live incident or an open security hole in prod. High when a
customer date, a go-live or other people's work depends on it. Low when nobody would notice a
month of delay. Medium for the rest. Change one only when it is clearly wrong.

**Descriptions and comments**: write only what Jira cannot show by itself. MRs and deploys sync
into the ticket automatically. A comment is worth it when the scope changed or when it says why
something is blocked, and no earlier comment says so. A ticket that moves back, such as Done to In
Review or In Review to In Progress, always gets a one-line comment that says why. Edit a description when it is no longer true.

## Step 3: apply

Call the Skill tool with "twg-jira" for the mechanics, and with "plainenglish" and "jira-writing"
before writing any text. With "dry run" in `$ARGUMENTS`, or when the ledger does not exist yet,
print the changes in the report format and stop there. On a first run, ask for my OK and then apply.

- A new ticket is a PE Task assigned to me, with the description linking its MRs, and gets its
  status, sprint and priority like the others.
- Set a sprint by its id.
- Some projects give me no transitions. Leave a one-line comment with the status the ticket should
  have, unless one says so already.
- When a transition needs a field such as Resolution, ask me for the value once for all tickets.
- Read the changed tickets back in one call, and report any that did not take the change.

## Step 4: record

After the changes are applied, move the ledger so the next run starts here:

```bash
python3 ~/llmfiles/scripts/jira-curate.py record --at <gathered_at> --link <MR ref>=<KEY> ...
```

Pass a `--link` for each MR from `no_ticket` that a ticket now covers. Without it, the next run
sees an open MR as having no ticket again. Skip this step in a dry run.

## Report

One line per ticket, grouped under Moved back, Status, Created, Sprint, Priority, Comments and Flags. Leave out
empty groups and tickets that did not change.

```
<KEY> <summary>: <old> -> <new>, <why in a few words>
```

Moved back comes first, because I follow up on those. Flags are the things I have to decide or that you could not check.
