# Waiting in /fullsend

Record the first start, target, last progress and deadline in the ledger. A retry,
tool timeout or context handoff never resets the deadline.

## Background agents

Allow two hours from launch. Where the agent exposes an output file, run this beside
it in the background with the remaining seconds and the file path as arguments.
The file can be a symlink.

```bash
python3 -c '
import os, sys, time
deadline = time.monotonic() + float(sys.argv[1])
while (left := deadline - time.monotonic()) > 0:
    try:
        if time.time() - os.stat(sys.argv[2]).st_mtime >= 900:
            sys.exit("quiet")
    except FileNotFoundError:
        pass
    time.sleep(min(left, 60))
sys.exit("deadline")
' <remaining-seconds> '<output file>'
```

Otherwise use a timed agent wait of at most 15 minutes or the remaining budget.
Stop the monitor when the agent reports. On silence inspect the agent's process
(`ps`), job output and dependencies. A repeated message or live PID alone proves
nothing. Continue only on concrete progress such as a completed test or advancing
build log. If the file stays quiet, use timed waits instead of relaunching a monitor
that would exit immediately. At deadline, on no progress or an impossible dependency,
stop the agent with TaskStop or its equivalent. Stop its heavy processes before
releasing a lock. Preserve partial edits.

## CI

Allow two hours total per repo, SHA and MR or base ref. On exit 5 inspect the
reported URL and actual job transitions or advancing logs. Only on fresh progress
within budget, restart the same command pinned to the recorded SHA with
`--timeout <remaining-seconds>`, capped at 6600. A changed timestamp alone or
a background timeout without evidence does not justify another wait.

## Block and resume

On exhaustion or no progress, block the dependent stage. Record elapsed time,
last status, agent ID or CI URL and SHA, checkout, remaining checks, and the exact
next command or human action in the ledger and handoff. Leave CI running. On
explicit resume, inspect current state first. Reuse completed work and start a
fresh bounded wait only when the blocker has cleared or the user extends the wait.
