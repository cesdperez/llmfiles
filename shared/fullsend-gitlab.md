# GitLab MR administration

## Stage 5, work repos only

Run `python3 ~/llmfiles/scripts/glab-reviewers.py "<namespace/project>"` for the
MR target. Choose one or two of the returned usernames. The helper reads only
the configured team's handles, excludes the authenticated user and ranks by
authored MRs merged in that project in the last 90 days. If empty or unavailable,
leave reviewers unset and report the gap. Never substitute someone outside the
roster or assign the user.

## Starting stage 6, all GitLab MRs

- **Review bot.** `review_bot` in `work.json` names the bot's GitLab `username`, the
  `trigger_comment` that asks it for a review, and the `busy_marker` its notes hold while
  it still reviews. Without a `trigger_comment`, or on a GitHub remote, skip this step.
  Request the review with the comment, not by adding the bot as a reviewer: as a reviewer
  it skips draft MRs, and marking the MR ready later starts a second pass. Request it in
  the message that starts the stage 6 wait, so the bot and the pipeline run together:

  ```bash
  date -u +%FT%TZ && glab mr note create <iid> -m "<trigger_comment>"
  ```

  Then wait in the background, as for the pipeline, with
  `python3 ~/llmfiles/scripts/review-bot-wait.py -C <checkout> --mr <iid> --bot <username> --since <printed time> --busy-marker "<busy_marker>"`.
  A failed request, or exit 3 (no finished pass in 45 minutes), means going on without the
  bot and saying so in the handoff's Open line.
