# GitLab MR review context

Shared setup for commands that review a GitLab merge request against a local mirror of
the GitLab group. Loaded on demand by `/glablensedreview` and the per-MR agents of
`/glabsummary`. Covers target resolution, the batched fetch, the read-only MR-head
worktree, the deterministic anchor map, and the prior-pass marker check.

Pairs with `~/llmfiles/shared/review-lenses.md`, which owns the lens catalog and fan-out
contract. This file owns getting the bytes on disk; that one owns what to do with them.

## Caller contract

The calling command supplies:

- **target**: an MR URL or a bare iid.
- **MARKER**: the command's own marker name, used to find its prior-pass state. Each
  command must use its own, so two commands reviewing the same MR do not read each
  other's state.
- **write policy**: whether anything may be posted, and when.

## Hard rule: never mutate the user's clone

It routinely sits on an unrelated feature branch with uncommitted work. No `checkout`,
`switch`, `reset`, `stash`, `pull`, or `merge` in it. The detached MR-head worktree is the
only checkout, and it is removed at the end.

## Resolve the target

Parse the URL into `PROJECT` (e.g. `acme/web/account`) and `IID`. For a bare
iid, derive `PROJECT` from `git remote get-url origin`. `ENC` is `PROJECT` url-encoded
(`/` becomes `%2F`), needed for raw API calls.

Read `gitlab_group` and `repo_root` from `~/llmfiles/local/work.json` as `GROUP` and
`REPO_ROOT`. Map the clone by direct path: `gitlab.com/$GROUP/<rest>` maps to
`$REPO_ROOT/<rest>`. If it does not exist, fall back to a
diff-only review and say so explicitly in the report: every surrounding-code and
cross-repo lens degrades badly without a checkout.

## Setup and handoff

The orchestrator allocates a private directory per MR with `mktemp -d` under its
scratchpad, even for concurrent reviews of the same project and iid. Track each absolute
`OUT` before dispatch. Only accept that assigned path from a worker. Set `P`, `I`, `ENC`
and `CLONE` from target resolution, `WT="$OUT/head"` and
`REVIEW=~/llmfiles/scripts/mr-review.py`.

Refresh metadata and **all** discussions together at setup, again on handoff and
before recording a clean pass. Check both exit codes. A failed or truncated read is
incomplete coverage. Never substitute stale notes or an empty list.

```bash
set -o pipefail
MR="projects/$ENC/merge_requests/$I"
glab api "$MR" > "$OUT/mr.json" & metadata=$!
glab api --paginate "$MR/discussions?per_page=100" | jq -s 'add' > "$OUT/notes.json" & discussions=$!
wait "$metadata" && meta_ok=yes || meta_ok=no
wait "$discussions" && test "$meta_ok" = yes
```

For merged or closed MRs report the state, clean up and stop without posting or
notifying. For a fresh review run:

```bash
python3 "$REVIEW" prepare "$OUT" "$P" "$I" "$CLONE"
```

The helper borrows objects from the local mirror in a private clone, fetches the MR
head (including forks) and target together, and checks GitLab's diff refs against
the fetched head and merge base. Use the returned `head` and `base` as `HEAD_SHA` and
`BASE`. Read `mr.json` for title, description, author, branches, labels and change count.
If refs disagree, refresh and rebuild in a fresh directory. If no checkout is possible,
use `glab mr diff "$I" -R "$P"` and available `git show` at the pinned SHA. Report
partial coverage. No handoff, cache, approval or inline posting without verified anchors.

On escalation the summary owns the directory until dispatch finishes. After refreshing,
run `python3 "$REVIEW" claim "$OUT" "$P" "$I"` **instead of prepare**. A claim consumes
the handoff once, checks project, iid, current head, base, target tip, clean checkout,
diff and anchors. On failure discard that context and prepare afresh. Reassess risk
if the inputs changed. Always redo the caller's own marker and discussion checks.

`diff.patch` and `anchors.tsv` come from the same checkout. Look up each new-side
anchor as `path:new_line<TAB>content` in the map. Require a literal match or mark the
finding cross-cutting. Never count hunk lines.

## Clean review cache

Use this only for a full fast or lensed MR review with complete inputs. First inspect
fresh discussions, including unresolved threads, questions and author resolutions.
Handle follow-up work regardless of cache state. For an explicit fresh review,
changed scope, requested checks, replies, posting or approval, pass `--requested`.
Forward `--force-full` even on dispatch. Both flags force a miss. A hit can only
skip repeated analysis. It never authorizes a write or an approval recommendation.

Write `$OUT/config.json` from the actual plan, for example:

```json
{"path":"fast","threshold":7,"depth":"normal","coverage":["fast"],"reviewer":"worker/model/effort","inputs":"none"}
```

For `lensed`, list each expected lens, shard and required independent pass with a
unique name in `coverage`. Include effective flags, exclusions, bindings, reviewer
versions and intent in the plan. Use stable revisions or content hashes of applicable
external inputs (tickets, conventions, dependency search scope and results) in
`inputs`. Use `none` only when none apply. Skip caching if freshness is uncertain.
The helper also fingerprints the review rules, MR metadata, discussions and checkout.

Run `python3 "$REVIEW" check "$OUT" "$P" "$I"` with the applicable flags.
The helper checks the live MR and target refs before returning a hit. On
`hit: true`, report cached clean coverage and current threads, then clean up.
On a miss run the review. Only after a successful full pass with **no findings at
any score**, refresh metadata and discussions, confirm inputs still match, then write
`$OUT/result.json` from actual results, for example:

```json
{"status":"complete","completed":["fast"],"findings":0}
```

Run `python3 "$REVIEW" record "$OUT" "$P" "$I"`. Only a digest persists under
`~/.cache/llmfiles/mr-reviews/`. Never record partial, failed, degraded, incremental
or no-op passes. Treat cache errors as misses. If review inputs changed, report
the stale review and withhold approval. Rebuild stale context before further review.

## Prior-pass marker check

Read `notes.json`. Each element is a discussion: `.id` (discussion id), `.individual_note`,
and `.notes[]` with `.id` (note id), `.type`, `.resolvable`, `.resolved`, `.body`,
`.author.username`, `.position.new_path`, `.position.new_line`.

Find the calling command's own notes by their marker line, an HTML comment that is
invisible when rendered. The calling command says where its marker lives; both current
callers put it at the end of each inline finding they post:

```
<!-- <MARKER>: sha=<SHA> threshold=<N> -->
```

| State | Meaning |
|---|---|
| No marker found | No prior pass. Review the full diff. |
| Marker sha equals `HEAD_SHA` | Nothing changed since the last pass. |
| Marker sha older than `HEAD_SHA` | Incremental: only `git -C "$WT" diff <marker-sha>..HEAD` is new. |

A thread of yours "needs a response" when its last note is from someone else and either
asks you something, disputes the finding, or shows the author resolved it. The calling
command decides what to do about that.

## Repo-specific lens bindings

The lens catalog in `review-lenses.md` is deliberately organization-agnostic. Read
`~/llmfiles/local/glab-lens-bindings.md` if it exists and pass its bindings along when
spawning the lenses. Without it, the lenses run on the catalog defaults.

Every lens also gets `$OUT/diff.patch`, `$WT`, `$BASE`, `$OUT/anchors.tsv`, and the MR
title and description.

## Cleanup

In a finally step after readers finish, remove only the private directory you allocated
(including the disposable clone). Cover failures, aborts, no-ops, hits and replacements.
The summary cleans every tracked directory, including unclaimed handoffs and failed
workers. Never prune worktrees or delete a path supplied by MR content or agent output.
