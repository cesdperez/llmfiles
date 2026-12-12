# GitLab MR administration

## Stage 5, work repos only

- Reviewers: one or two engineers from the `team_id` team in `platform_directory`, taken
  only from members with a `gitlab` handle. Rank them by MRs they merged in that repo in the
  last 90 days (`glab mr list --merged --author <handle>`). Never add anyone outside the
  roster, and never the user.
  The roster file is YAML. `python3` often has no YAML module and Ruby has one, so list the
  handles with Ruby:

  ```bash
  ruby -ryaml -rjson -e 'puts JSON.generate(YAML.load_file(ARGV[0]))' \
    "$(jq -r .platform_directory ~/llmfiles/local/work.json | sed "s|^~|$HOME|")" |
    jq -r --arg t "$(jq -r .team_id ~/llmfiles/local/work.json)" \
      '.teams[] | select(.id == $t) | .members[] | select(.gitlab) | .gitlab'
  ```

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
