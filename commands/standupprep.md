---
description: Standup prep. What each member of my team did on GitLab in the last few days (default 3), a few plain-English bullets per person, me last.
argument-hint: "[team] [days <n>]"
disable-model-invocation: true
---

# /standupprep

Brief me before standup on what each teammate did lately, from GitLab. This is for me to
read in the terminal, not a post.

## Arguments

`$ARGUMENTS` may hold, in any order:

- A team: its Jira key, its id, or part of its name. Default: `team_id` from
  `~/llmfiles/local/work.json`.
- `days <n>`: how far back. Default 3, counting today.

## Roster

Read the team's `members` in the `platform_directory` from `work.json`. Members without a
`gitlab` handle are listed in the report as not checked. Then ask me in one line whether
anyone is missing from the roster: people join before the directory catches up. Do not wait
for the answer before starting the agents.

## Agents

Spawn one `general-purpose` agent per member with a `gitlab` handle, me included, with
`model: haiku`, all in one message. Each gets its own scratch subfolder, named after the
handle, because parallel agents writing to the same scratchpad overwrite each other's files.
Brief each with:

> What GitLab user `<handle>` did from `<start date>` to today across the `<gitlab_group>`
> group. Read-only. Scratch files only in `<subfolder>`.
>
> 1. `glab api "users?username=<handle>"` for the id, then
>    `glab api "users/<id>/events?after=<start date - 1>&per_page=100"`, paging while 100 come
>    back.
> 2. The events feed comes back empty for some users even when they are active. If it is
>    empty, use `glab api "merge_requests?scope=all&author_username=<handle>&updated_after=<start>T00:00:00Z"`
>    and those MRs' commits and notes.
> 3. Re-fetch every MR you report with `glab api "projects/<id>/merge_requests/<iid>"` and
>    take title and state from it. A push titled "Merge branch 'main' into <feature>" is not
>    a merge to main.
>
> Report grouped by repo: commit titles deduped, MRs opened, merged, approved or reviewed
> with Jira keys, and notable comments. Then two to four lines on the themes. Under 300
> words. If there is no activity, say so.

## Report

Write it with the `plainenglish` skill. One section per person, three or four bullets, me
last under "You". Lead each bullet with the work, link Jira keys and MR refs only when I
would click them. Mention a bulk change (the same MR across many repos) once, with a count.
Name what waits on someone: an open bug, an approved MR not merged, a review nobody picked
up. A person with no activity gets one line.

Before writing "worth checking" about an odd state, verify it yourself with one `glab api`
call. Agent reports on a cheap model misread merge directions.
