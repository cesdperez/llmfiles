# CI/CD Pipelines

## Commands

```bash
glab ci view                              # Interactive pipeline view
glab ci list                              # List recent pipelines
glab ci trace <job_id>                    # Stream job logs
glab ci run                               # Trigger new pipeline
glab ci retry <job_id>                    # Retry failed job
glab ci cancel                            # Cancel running pipeline
glab ci lint                              # Validate .gitlab-ci.yml
```

## Waiting for a Pipeline

Wait with the script below, run in the background. A foreground wait dies at the Bash
tool's 10-minute limit.

```bash
python3 ~/llmfiles/scripts/pipeline-wait.py -C <checkout> --mr <iid>       # an MR's pipeline
python3 ~/llmfiles/scripts/pipeline-wait.py -C <checkout> --ref <branch>   # a branch's pipeline
```

It exits when the pipeline of the checkout's HEAD settles. Its docstring owns the exit codes
and the other flags.

## Status Snapshots

`glab ci status --live=false` returns a snapshot that ends with `Pipeline state: <state>`.
For structured snapshots, use `glab ci status --output json`, optionally with
`--jq`. JSON output cannot combine with `--live`, `--wait`, or `--compact`.

`glab ci status` fails outside a git repo and on any auth or network error, and prints no
state. Treat empty output as an error, not as a pipeline still running.

## Reading Failures

**A "failed" pipeline is not always a blocking failure.** Jobs with
`allow_failure: true` show as failed without gating the merge, so read the job list
before reporting a break. `allow_failure` is not in `ci status` output, so get it
from the API:

```bash
glab api "projects/<url_encoded_path>/pipelines/<pipeline_id>/jobs?per_page=100" \
  --paginate --output ndjson | jq -r 'select(.status=="failed") | "\(.name)\tallow_failure=\(.allow_failure)\t\(.id)"'
```

Note the pipeline SHA in `ci status` will not match your pushed commit when merged
results pipelines are enabled: it is the simulated merge commit, not your HEAD.

## Check Pipeline Before Merge

```bash
glab mr view <mr_id> --output json | jq '.pipeline'
# mr list/view also accept a built-in --jq to filter JSON without piping:
glab mr view <mr_id> --output json --jq '.pipeline'
```
