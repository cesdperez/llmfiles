# Progress in Orca

At each stage boundary, publish the stage to this worktree's Orca card:

```bash
orca worktree set --worktree current --comment "<n>/8 <stage>" --workspace-status <status> --json
```

Use `--worktree current`, never `active`: `active` is whichever card the user has open.
At stage 0, omit the comment if already set. Record errors in the ledger and continue.

At stage 0 run `python3 -I ~/llmfiles/scripts/orca-status.py`. It reads the live board
read-only and returns status IDs by stage index. It uses custom columns only with
a complete set, otherwise configured defaults. Use index 8 at any endpoint.
For a null ID or failed discovery omit `--workspace-status` and keep the comment.
When stages 3 and 4 overlap, publish `3/8 review and verify` in Review, then `4/8 verify` in Verify once
review reports. The fix round and its rerun stay in Verify. A blocked stage keeps its status, with the comment
`blocked: <reason>`. Add `--unread` whenever the run stops for the user. Add
`--gitlab-mr <url>` once the MR exists.
