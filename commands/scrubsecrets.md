---
description: Find plaintext credentials on this Mac in shell history, agent transcripts, agent databases and config files. "apply" redacts the copies in histories, transcripts and agent scratch files (`~/.claude/runtime`) and deletes closed Codex sessions. Credential files are only listed, with where to move each one. Without "apply" it changes nothing.
argument-hint: '[apply]'
allowed-tools: Bash(python3 ~/llmfiles/scripts/scrub-secrets.py:*)
disable-model-invocation: true
---

Run the script, adding `--apply` only when `$ARGUMENTS` says apply:

```bash
python3 ~/llmfiles/scripts/scrub-secrets.py [--apply]
```

A dry run takes under a minute, `--apply` about two. Give Bash a 10 minute timeout.

Show the script's output as it is, tables included. Below it, add at most three lines: the
revocations to do first, meaning tokens "still in a file below" and values in git, and any
"failed" or "wait" action with what clears it.

The script decides and acts. Stay out of the files it names: opening one puts its value in this
transcript, and a value in a command reaches the endpoint monitoring. The user revokes tokens and
moves values to 1Password or the Keychain. When they ask how to store one in the Keychain, give
them `security add-generic-password -U -a "$USER" -s <name> -w`, which prompts for the value.

Redaction cannot be undone and does not revoke anything. An open app keeps its database as it
is: the user closes it and runs the script from a plain terminal.
