# Agentic CLI registry

These are CLIs used by agents with companion skills. Read this file when asked
to "upgrade all my CLIs", upgrade one of these tools, or maintain its skills.

## Upgrade procedure

1. Check each registered CLI's executable, version, and installation owner.
   Treat the tables as maintenance recipes, not proof that a tool is still installed.
   Skip missing CLIs and report them; retain their skill entries for future use.
2. Upgrade installed tools with their existing package manager and release channel.
   Run `brew update` once before targeted Homebrew upgrades. Limit upgrades to the
   registered tools; project dependencies require a project-specific request.
3. Refresh each CLI's companion skills in the same pass, even if the CLI is already
   current. Run a shared skill update once, such as `cf-cli` for both Cloudflare CLIs.
   Use named Skills CLI updates rather than updating unrelated installed skills.
4. For repository-maintained skills, compare the upgraded CLI's help, changelog,
   and official documentation with the skill. Apply necessary corrections while
   preserving local workflow rules. Report "reviewed, no changes needed" when appropriate.
5. Verify versions and skill sources/links, review repository diffs, and run
   `git diff --check`. Report versions before and after, skill updates, skipped or
   failed entries, and any restart requirement. Keep this registry current if an
   installation owner or skill source changes.

"Upgrade all" authorizes the listed CLI and companion-skill updates, including
necessary edits to local skills. It does not mean deploying projects or running
their migrations. Continue independent entries when one upgrade fails.

## Installed tools

| CLI | Installation and CLI upgrade | Companion skill and ownership | Skill upgrade |
| --- | --- | --- | --- |
| `cf` / `cloudflare` | Global npm package under Homebrew's node, run through a wrapper in `~/.local/bin` so projects that pin an older Node still work: `/opt/homebrew/opt/node/bin/npm install -g cf@latest`. npm skips the `esbuild` and `workerd` postinstalls; the binaries work without them | Official [Cloudflare `cf-cli`](https://github.com/cloudflare/skills/tree/main/skills/cf-cli), managed outside this repo | `npx --yes skills@latest update cf-cli -g -y` |
| `wrangler` | Same Homebrew-node install and wrapper as `cf`: `/opt/homebrew/opt/node/bin/npm install -g wrangler@latest` | Same managed `cf-cli` skill covers tool selection and Wrangler fallbacks; use [Wrangler docs](https://developers.cloudflare.com/workers/wrangler/) for project-specific commands | Refresh `cf-cli` once alongside `cf`; review Wrangler-related guidance against current docs |
| `glab` | Homebrew formula: `brew upgrade glab` | [Local `glab-cli`](../skills/glab-cli/SKILL.md), maintained in this repo | Review and update the local skill against [GitLab CLI docs](https://docs.gitlab.com/cli/), especially command/flag changes; preserve writing and review policies |
| `twg` | Standalone binary in `~/.local/bin`: `twg upgrade --yes` | Vendor-bundled `twg` and `twg-*` skills in `~/.agents/skills/` and `~/.claude/skills/` | A binary upgrade refreshes detected installed skills. If the binary is already current, refresh separately: `twg skills install --agent claude --yes`. Verify options with `twg upgrade --help` and `twg skills install --help` |
| `orca` | CLI shipped with the app from the `stablyai/orca` Homebrew tap: `brew upgrade --cask stablyai/orca/orca`. The qualified name distinguishes it from Plotly's unrelated `orca` cask | Managed `orchestration` skill from [stablyai/orca](https://github.com/stablyai/orca); `orca-cli` and other guides are also served by the binary | `orca skills update --all` refreshes already-installed Orca skills. Read version-matched guides with `orca skills get <name>`; verify upgrade options with `orca skills update --help` |
| `sp` | Built from source in `~/personal-projects/sp-cli` into `~/.local/bin/sp`: `git -C ~/personal-projects/sp-cli pull --ff-only && (cd ~/personal-projects/sp-cli && bun install && just install)`. The repo pins Bun in `package.json` `packageManager`, and the compiled binary embeds the local Bun, so check `bun --version` against it first | [`super-productivity`](https://github.com/davidvornholt/sp-cli/tree/main/apps/cli/skills/super-productivity) from the same repo, installed to `~/.agents/skills/super-productivity/`; Claude's path links there | `just install` copies the skill too. sp reads the token from `~/.config/superProductivity/`, which is linked to the app's macOS data dir in `~/Library/Application Support/superProductivity/` |
| `posthog-cli` | Homebrew tap formula: `brew upgrade posthog/tap/posthog-cli`. Auth from `posthog-cli login` (interactive) or `POSTHOG_CLI_API_KEY` and `POSTHOG_CLI_PROJECT_ID` | Vendor skills `posthog-best-practices`, `tools-and-features-hogql`, `web-analytics-doctor` in `~/.agents/skills/`, linked from Claude's path. `posthog-cli api skill list` shows about 285 more | `skill install` writes to `.agents/skills/` under the current directory, so run from `~`: `cd ~ && posthog-cli api skill install <id> --force` for each installed skill (without `--force` it refuses an installed skill), then keep the `~/.claude/skills/<id>` links |
| `dbflux` | Homebrew cask from the author's tap: `brew upgrade --cask 0xErwin1/dbflux/dbflux`. The cask installs only the app, so `~/.local/bin/dbflux` links to `/Applications/DBFlux.app/Contents/MacOS/dbflux` | No companion skill. Docs live in the [repo's `docs/`](https://github.com/0xErwin1/dbflux/tree/main/docs) (`CLI.md`, `MCP_AI_INTEGRATION.md`) | After an upgrade, check that `dbflux query --help` prints usage. Releases up to 0.12.1 have no `query`/`run`/`export`: any subcommand except `mcp` opens a GUI window instead. Profiles are rows in `~/Library/Application Support/dbflux/dbflux.db`, so quit the app before editing them by hand. The nightly build has `query` but is not installed. If a query is needed before a stable release has it, ask before installing the nightly by hand from the `nightly` GitHub release, then run `"/Applications/DBFlux Nightly.app/Contents/MacOS/dbflux" query`: a `dbflux-nightly` link in `~/.local/bin` gets deleted within seconds. It keeps its own copy of the profiles in `dbflux-nightly.db` |
| `opencode` | Homebrew formula: `brew upgrade opencode`, then `opencode service restart` so the background server runs the new version | No companion skill. Its config in [`opencode/`](../opencode/opencode.json) is maintained in this repo | After an upgrade, check `opencode models` still lists the IDs in `opencode/opencode.json` and `opencode/agents/`, and that `opencode debug agents` shows each agent's model and variant |
| `gcx` | Homebrew formula: `brew upgrade gcx`. The context uses a service-account token, which covers queries, alerts, dashboards, IRM, SLO, synthetics and Fleet. k6 needs Cloud auth too: `gcx cloud login` or `GRAFANA_CLOUD_TOKEN`. Replaces the Grafana MCP | Vendor skills bundled in the binary, installed to `~/.agents/skills/` and linked from Claude's path: `gcx`, `setup-gcx`, `debug-with-grafana`, `investigate-alert`, `oncall-triage`, `manage-dashboards`, `create-dashboard`, `slo-check-status`, `slo-investigate`, `synth-check-status`, `synth-investigate-check`. `gcx agent skills list` shows the rest | `gcx agent skills update` after the binary upgrade, then link any new skill into `~/.claude/skills/`. Removing `mcp-grafana` with Homebrew also autoremoves Go if Go was only a dependency |
| `crowdin` | Homebrew formula: `brew upgrade crowdin`. Auth from `crowdin login` (interactive, saved in `~/.crowdin.yml`). That file holds the token as a multi-line YAML value, so line-based redaction leaks it: do not print the file | Official [`crowdin-cli`](https://github.com/crowdin/skills) in `~/.agents/skills/`, linked from Claude's path. The repo holds other Crowdin skills, not installed | `npx --yes skills@latest update crowdin-cli -g -y` |
| `op` | Homebrew cask: `brew upgrade --cask 1password-cli`. `op update` only downloads an installer, so do not use it | Official [`1password` plugin](https://github.com/1Password/1password-claude-plugin) for Claude Code, managed outside this repo. It bundles the `1password-environments` skill and the MCP server, and covers Environments only, not `op` commands. The server needs **Settings > Developer > Integrate with MCP clients** turned on in the desktop app | `claude plugin marketplace update 1password && claude plugin update 1password@1password`, then restart Claude Code |
| `skills` (via `npx`) | Run `npx --yes skills@latest ...`; no global installation to upgrade | Managed [`find-skills`](https://github.com/vercel-labs/skills/tree/main/skills/find-skills) in `~/.agents/skills/` | `npx --yes skills@latest update find-skills -g -y` |

The Skills CLI records global sources in `~/.agents/.skill-lock.json`.
`cf-cli` lives in `~/.agents/skills/cf-cli/`; Claude's skill path links there.
To restore it on another machine:

```bash
npx --yes skills@latest add cloudflare/skills --skill cf-cli -g -a codex claude-code -y
```

## Companion skills without a detected global CLI

These skills remain useful for project-local or temporary CLI invocations. Check
availability again during an upgrade; do not install a global CLI just because
its companion skill exists.

| CLI | CLI upgrade when installed | Companion skill and refresh |
| --- | --- | --- |
| `playwright-cli` | Same Homebrew-node install and wrapper as `cf`: `/opt/homebrew/opt/node/bin/npm install -g @playwright/cli@latest` | Microsoft's [official skill and references](https://github.com/microsoft/playwright-cli/tree/main/skills/playwright-cli) are managed outside this repo. Refresh with `npx --yes skills@latest update playwright-cli -g -y` alongside a CLI upgrade |
| `supabase` | For the Homebrew installation recorded by the skill: `brew upgrade supabase`; verify the actual owner first | [Local operational skill](../skills/supabase/SKILL.md). Review against [CLI documentation](https://supabase.com/docs/reference/cli/introduction) after a CLI upgrade. The official `supabase/agent-skills` app-building skills serve a different scope and do not replace this operational skill |
| `likec4` | For a global npm installation: `npm install -g likec4@latest`; project-local versions stay with their project | [Local DSL skill](../skills/likec4/SKILL.md). Review against [LikeC4 CLI docs](https://likec4.dev/tooling/cli/) and its [official DSL skill](https://github.com/likec4/likec4/tree/main/skills/likec4-dsl) after a CLI upgrade; preserve local conventions |

### Restore the managed Playwright skill

The skill lives in `~/.agents/skills/playwright-cli/`, with Claude's path linked
there. Its source is tracked in the Skills CLI lockfile. To restore it on another
machine:

```bash
npx --yes skills@latest add microsoft/playwright-cli --skill playwright-cli -g -a codex claude-code -y
```

API-only and framework skills such as `intervals-icu`, `zitadel-api`, and `svelte`
are outside this CLI upgrade registry. Agent launchers and unrelated system tools
are also outside its scope.
