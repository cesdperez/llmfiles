#!/usr/bin/env python3
"""Validates what the agent CLIs load from this repo, which a syntax linter cannot see:
frontmatter keys, Codex agent TOML, opencode agents and config, example JSON, and ~/llmfiles
paths named in prose."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = {"opus", "sonnet", "fable", "haiku", "inherit"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
OPENCODE_MODEL = re.compile(rf"^[\w-]+/[\w.-]+(#({'|'.join(sorted(EFFORTS | {'none'}))}))?$")
OPENCODE_MODES = {"subagent", "primary", "all"}
OPENCODE_ONLY_AGENTS = {"reviewer-opus"}
# Gone from the repo, but transcripts.py still maps old sessions that name it to their command.
RETIRED_PATHS = {"opencode/fullconduct.md"}
# Claude Code ignores an unknown name in `disallowedTools`, so a misspelling silently keeps the tool.
# Built-ins from https://code.claude.com/docs/en/tools-reference plus team tools and older names.
KNOWN_TOOLS = {
    "Agent", "Task", "Artifact", "ArtifactComments", "ArtifactData", "ArtifactCheck",
    "AskUserQuestion", "Bash", "BashOutput", "KillShell", "CronCreate", "CronDelete", "CronList",
    "DesignSync", "Edit", "MultiEdit", "EndConversation", "EnterPlanMode", "ExitPlanMode", "EnterWorktree",
    "ExitWorktree", "Glob", "Grep", "LS", "ListAgents", "ListMcpResourcesTool", "ListPlugins", "ListSkills",
    "LSP", "Monitor", "NotebookEdit", "NotebookRead", "PowerShell", "propose_skills", "PushNotification",
    "Read", "ReadMcpResourceTool", "RemoteTrigger", "REPL", "ReportFindings", "ScheduleWakeup",
    "SearchPlugins", "SearchSkills", "SendFeedback", "SendMessage", "SendUserFile", "ShareOnboardingGuide",
    "Skill", "SlashCommand", "SubagentHandback", "SuggestPluginInstall", "SuggestSkills",
    "TaskCreate", "TaskGet", "TaskList", "TaskOutput", "TaskStop", "TaskUpdate", "TeamCreate",
    "TeamDelete", "TodoRead", "TodoWrite", "ToolSearch", "WaitForMcpServers", "WebFetch", "WebSearch",
    "Workflow", "Write",
}
SKILL_DESCRIPTION_LIMIT = 1024
FRONTMATTER_YAMLLINT = "{extends: default, rules: {line-length: disable, document-start: disable}}"

errors = []


def tracked(*patterns):
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--", *patterns],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return [ROOT / p for p in out.splitlines() if (ROOT / p).exists()]


def fail(path, message):
    errors.append(f"{path.relative_to(ROOT)}: {message}")


def frontmatter(path, *, agent=False):
    lines = path.read_text().splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        fail(path, "missing YAML frontmatter")
        return None
    text = "\n".join(lines[1 : lines.index("---", 1)]) + "\n"
    lint = subprocess.run(
        ["yamllint", "-f", "parsable", "-d", FRONTMATTER_YAMLLINT, "-"],
        input=text, capture_output=True, text=True, check=False,
    )
    for issue in lint.stdout.splitlines():
        fail(path, f"frontmatter {issue.removeprefix('stdin:')}")
    if agent:
        return agent_keys(path, text)
    return top_level_keys(text)


def agent_keys(path, text):
    script = "begin; puts JSON.generate(YAML.safe_load(STDIN.read)); rescue => e; abort e.message; end"
    try:
        parsed = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e", script], input=text, capture_output=True, text=True,
        )
    except FileNotFoundError:
        fail(path, "agent frontmatter needs `ruby` on PATH to parse")
        return None
    if parsed.returncode:
        reason = (parsed.stderr.strip().splitlines() or ["ruby exited non-zero"])[-1]
        fail(path, f"agent frontmatter does not parse: {reason}")
        return None
    if not isinstance(keys := json.loads(parsed.stdout), dict):
        fail(path, "agent frontmatter must be a YAML mapping")
        return None
    return keys


def top_level_keys(text):
    keys, current = {}, None
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if match:
            current = match.group(1)
            keys[current] = match.group(2).strip()
        elif current and line.startswith((" ", "\t")):
            keys[current] = (keys[current] + " " + line.strip()).strip()
    return {k: v.strip("'\"") for k, v in keys.items()}


def require(path, keys, *names):
    for name in names:
        if not keys.get(name):
            fail(path, f"frontmatter needs a non-empty `{name}`")


def check_skills():
    for path in tracked("skills/*/SKILL.md", "codex/skills/*/SKILL.md"):
        keys = frontmatter(path)
        if keys is None:
            continue
        require(path, keys, "name", "description")
        if keys.get("name") and keys["name"] != path.parent.name:
            fail(path, f"name `{keys['name']}` must match its directory `{path.parent.name}`")
        if len(keys.get("description", "")) > SKILL_DESCRIPTION_LIMIT:
            fail(path, f"description is over {SKILL_DESCRIPTION_LIMIT} characters")


def check_agents():
    for path in tracked("agents/*.md"):
        keys = frontmatter(path, agent=True)
        if keys is None:
            continue
        require(path, keys, "name", "description", "model", "effort")
        if keys.get("name") and keys["name"] != path.stem:
            fail(path, f"name `{keys['name']}` must match the file name `{path.stem}`")
        if keys.get("model") and str(keys["model"]) not in MODELS:
            fail(path, f"model `{keys['model']}` is not an alias: {sorted(MODELS)}")
        if keys.get("effort") and str(keys["effort"]) not in EFFORTS:
            fail(path, f"effort `{keys['effort']}` is not one of {sorted(EFFORTS)}")
        check_tool_names(path, keys.get("disallowedTools", ""))


def check_tool_names(path, tools):
    if tools is None:
        tools = []
    if isinstance(tools, str):
        tools = tools.split(",") if tools else []
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        fail(path, "disallowedTools must be a comma-separated string or a list of tool names")
        return
    for tool in tools:
        name = tool.partition("(")[0].strip()
        if name and name not in KNOWN_TOOLS and not name.startswith("mcp__"):
            fail(path, f"disallowedTools names `{name}`, which is not a Claude Code tool")


def check_commands():
    for path in tracked("commands/*.md"):
        keys = frontmatter(path)
        if keys is not None:
            require(path, keys, "description")


def check_codex_agents():
    for path in tracked("codex/agents/*.toml"):
        try:
            agent = tomllib.loads(path.read_text())
        except tomllib.TOMLDecodeError as error:
            fail(path, f"invalid TOML: {error}")
            continue
        for key in ("name", "description", "model", "model_reasoning_effort", "developer_instructions"):
            if not agent.get(key):
                fail(path, f"needs a non-empty `{key}`")
        if agent.get("name") and agent["name"] != path.stem:
            fail(path, f"name `{agent['name']}` must match the file name `{path.stem}`")


def check_opencode_agents():
    claude_agents = {path.stem.lower(): path for path in tracked("agents/*.md")}
    for path in tracked("opencode/agents/*.md"):
        keys = frontmatter(path)
        if keys is None:
            continue
        require(path, keys, "description", "mode", "model")
        if keys.get("mode") and keys["mode"] not in OPENCODE_MODES:
            fail(path, f"mode `{keys['mode']}` is not one of {sorted(OPENCODE_MODES)}")
        if keys.get("model") and not OPENCODE_MODEL.match(keys["model"]):
            fail(path, f"model `{keys['model']}` is not provider/model#variant")
        if path.stem in OPENCODE_ONLY_AGENTS:
            continue
        # Commands name agents by their Claude name, so each wrapper needs a Claude counterpart.
        source = claude_agents.get(path.stem.lower())
        if source is None:
            fail(path, f"has no Claude agent `agents/{path.stem}.md` of the same name")
        else:
            check_opencode_pin(path, keys.get("model") or "", frontmatter(source) or {})


def check_opencode_pin(path, model, claude):
    expected = f"claude-agent/{claude.get('model')}#{claude.get('effort')}"
    if model.startswith("claude-agent/") and model != expected:
        fail(path, f"model `{model}` must repeat the Claude agent's pin, `{expected}`")


def check_opencode_config():
    path = ROOT / "opencode" / "opencode.json"
    try:
        config = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        fail(path, f"unreadable: {error}")
        return
    if not isinstance(config, dict):
        fail(path, "must be a JSON object")
        return
    model = config.get("model")
    if not isinstance(model, str) or not OPENCODE_MODEL.match(model):
        fail(path, "needs a `model` in provider/model#variant form")
    instructions = config.get("instructions")
    if not isinstance(instructions, list) or not all(isinstance(i, str) for i in instructions):
        fail(path, "`instructions` must be a list of paths")
    check_adapter_skill_denies(path, config.get("permissions"))


def check_adapter_skill_denies(path, permissions):
    # The Codex adapters in ~/.agents/skills would shadow the linked commands in opencode.
    rules = permissions if isinstance(permissions, list) else []
    denied = {
        rule.get("resource") for rule in rules
        if isinstance(rule, dict) and rule.get("action") == "skill" and rule.get("effect") == "deny"
    }
    adapters = {skill.parent.name for skill in tracked("codex/skills/*/SKILL.md")}
    for name in sorted(adapters - denied):
        fail(path, f"needs a `skill` deny rule for the Codex adapter `{name}`")
    for name in sorted(denied - adapters):
        fail(path, f"denies skill `{name}`, which is not a Codex adapter in codex/skills/")


def check_json():
    for path in tracked("*.json"):
        try:
            json.loads(path.read_text())
        except json.JSONDecodeError as error:
            fail(path, f"invalid JSON: {error}")


def check_references():
    for path in tracked("*.md", "*.toml", "*.yaml", "*.json", "*.py", "*.sh", "hooks/*"):
        text = path.read_text()
        # The match stops at `<` and `*`, so placeholders and globs check their parent directory.
        for ref in set(re.findall(r"~/llmfiles/([\w./-]+)", text)):
            ref = ref.rstrip(".")
            if ref in RETIRED_PATHS or ref.split("/")[0] == "local":  # local/ is absent from a fresh clone
                continue
            if not (ROOT / ref).exists():
                fail(path, f"names ~/llmfiles/{ref}, which does not exist")
        if path.suffix != ".md":
            continue
        for link in set(re.findall(r"\]\(([^)\s]+)\)", text)):
            target = link.split("#")[0]
            if not target or re.match(r"^[a-z]+:|^<|^url$", target):
                continue
            if not (path.parent / target).exists():
                fail(path, f"links to {target}, which does not exist")


if __name__ == "__main__":
    check_skills()
    check_agents()
    check_commands()
    check_codex_agents()
    check_opencode_agents()
    check_opencode_config()
    check_json()
    check_references()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
