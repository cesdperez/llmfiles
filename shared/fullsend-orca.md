# Progress in Orca

At each stage boundary, publish the stage to this worktree's Orca card:

```bash
orca worktree set --worktree current --comment "<n>/8 <stage>" --workspace-status <status> --json
```

Use `--worktree current`, never `active`: `active` is whichever card the user has open.
At stage 0, omit the comment if already set. Record errors in the ledger and continue.

The board columns are the workspace statuses. At stage 0, read the configured ones from Orca's live state.
`orca-data.json` is a stale export, so do not read it:

```bash
sqlite3 -readonly "$HOME/Library/Application Support/orca/profiles/local-default/profile-state.db" \
  "select payload from profile_state_documents where domain = 'ui'" |
  python3 -I -c 'import json,sys; [print(s["id"], s["label"], sep="\t") for s in json.load(sys.stdin)["workspaceStatuses"]]'
```

If columns labelled Implement, Review, Verify, MR and Green all exist (any case), use one
column per stage: Implement for stages 0 to 2, then the column named after stages 3 to 6,
Green again for stage 7, and `completed` when the endpoint is reached. When stages 3 and 4
overlap, publish `3/8 review and verify` in Review, then `4/8 verify` in Verify once
review reports. The fix round and its rerun stay in Verify. Pass the id, not the label: ids of
columns made in the app need not match their label. Otherwise use the defaults:
`in-progress` for stages 0 to 4, `in-review` from stage 5, `completed` at the endpoint.
Set only ids that are configured. A blocked stage keeps its status, with the comment
`blocked: <reason>`. Add `--unread` whenever the run stops for the user. Add
`--gitlab-mr <url>` once the MR exists.
