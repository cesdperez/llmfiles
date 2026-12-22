"""Review findings and rework signals in what a run writes: its report, its ledger and its Orca card."""

import re

LEDGER = "fullsend-ledger"
LENSES = ("correctness", "security", "test-health", "code-standards", "reuse", "performance", "cross-repo-impact",
          "ticket-alignment", "verify")
LENS = "(?:" + "|".join(LENSES) + ")"
SCORE = r"\d+(?:\.\d+)?"
TARGET = r"""(?:"[^"\n]*"|\$\([^)\n]*\)|[^\s;&|"`])+"""
QUOTED = r"""(?:"(?:[^"\\]|\\.)*"|'[^']*'|[^"'>;&|\n])*"""

HEREDOC_RE = re.compile(r"^(?P<head>[^\n]*<<-?\s*[\"']?(?P<tag>\w+)[\"']?[^\n]*)\n(?P<body>.*?)\n?^\s*(?P=tag)\b",
                        re.M | re.S)
REDIRECT_RE = re.compile(rf"(?:>{{1,2}}|\btee\s+(?:-a\s+)?)\s*({TARGET})")
PRINT_RE = re.compile(rf"\b(?:echo|printf)\s+(?P<text>{QUOTED})>{{1,2}}\s*(?P<target>{TARGET})", re.S)
CODE_WRITE_RE = re.compile(rf"\bwrite\([^,\n]*{LEDGER}[^,\n]*,\s*`((?:[^`\\]|\\.)*)`")
SED_RE = re.compile(rf"\bsed\s+-i(?P<args>{QUOTED})")
SED_SUBSTITUTE_RE = re.compile(r"\bs([/|#,])(?:.*?)\1(.*?)\1", re.S)
CARD_RE = re.compile(r"\borca worktree set\b[^\n]*?--comment\s+(?:\"([^\"]*)\"|'([^']*)')")

# A report is prose too, so there a finding is only a line in the shared finding format.
REPORT_FINDING_RE = re.compile(rf"^[ \t]*(?:[-*]\s+|\d+[.)]\s+)?\[(?P<score>{SCORE})/10\]\s*(?P<lens>{LENS})\b", re.M)
LEDGER_FINDING_RE = re.compile(
    rf"\[(?P<s1>{SCORE})(?:/10)?\]\s*(?P<l1>{LENS})\b"
    rf"|(?<![\w/.])(?P<s2>{SCORE})/10\s+(?P<l2>{LENS})\b"
    rf"|\b(?P<l3>{LENS})\s+\[?(?P<s3>{SCORE})/10"
    rf"|\[(?P<s4>{SCORE})(?:/10)?\]\s+(?=[\w./@-]*\w\.[a-z]\w{{0,4}}\b)")
LENS_RESULT_RE = re.compile(
    rf"(?<![\w-])(?P<lenses>{LENS}(?:\s*[/,+&]\s*{LENS})*)`?\s*:\s*"
    r"(?:(?P<none>none|clean)\b|(?P<partial>partial)\b|(?P<n>\d+)(?=\s*(?:findings?\b|[(;|,.]|$)))", re.M)
REVIEW_RESULT_RE = re.compile(
    r"^(?=.*(?<!\bin )\breviews?\b(?!\s+bot))[^\n]*?(?:\b(?:no|zero|\d+)\s+(?:[\w-]+\s+){0,2}findings?\b|:\s*(?:none|clean)\b"
    r"|\breviews?\s+(?:is\s+)?clean\b|\blenses\s+(?:none|clean)\b|\bnone\s*>=\s*\d).*$", re.I | re.M)

# Each needs a result, not a plan: a ledger also holds criteria and steps that name failures.
REWORK_RE = re.compile(
    r"^\W*(?:stage\W*)?(?:\d\W*)?(?:verify\W*)?fix round\b(?!\W*(?:\d\W*)?(?:none|no|not|n/a)\b).*$"
    r"|^.*\bverify (?:rerun )?fail(?:ed)?\b(?!\W*(?:none|0)\b).*$"
    r"|^.*\b(?:AC|C|criterion )\d+\W{0,3}fail(?:ed|s)?\b.*$"
    r"|^.*\bpipeline\s+[!#]?\d+\b[^\n]{0,60}\bfail(?:ed|s)?\b.*$", re.I | re.M)
CARD_REWORK_RE = re.compile(r"fix round|\brerun\b|\bfailed\b", re.I)


def ledger_text(inp):
    """What a tool call writes to a /fullsend ledger, or an empty string."""
    if LEDGER in str(inp.get("file_path") or ""):
        return str(inp.get("content") or inp.get("new_string") or "")
    shell = str(inp.get("command") or inp.get("code") or "")
    if LEDGER not in shell:
        return ""
    names = re.findall(rf"\b(\w+)=[^\n;&]*?{LEDGER}", shell)

    def is_ledger(target):
        return LEDGER in target or any(re.search(rf"\$\{{?{n}\b", target) for n in names)

    written = [m["body"] for m in HEREDOC_RE.finditer(shell) if any(map(is_ledger, REDIRECT_RE.findall(m["head"])))]
    written += CODE_WRITE_RE.findall(shell)
    rest = HEREDOC_RE.sub("", shell)
    written += [m["text"].strip().removeprefix("--").strip().strip("\"'").replace("\\n", "\n") for m in PRINT_RE.finditer(rest) if is_ledger(m["target"])]
    for m in SED_RE.finditer(rest):
        if is_ledger(m["args"]):
            written += [new for _, new in SED_SUBSTITUTE_RE.findall(m["args"])]
    return "\n".join(written)


def cards(inp):
    """The comments a tool call puts on the Orca card."""
    shell = str(inp.get("command") or inp.get("code") or "")
    return [a or b for a, b in CARD_RE.findall(shell)]


def finding(score, lens, rest):
    row = {"score": float(score), "lens": lens}
    return {**row, "unconfirmed": True} if re.search(r"\bunconfirmed\b", rest, re.I) else row


def findings(text, pattern):
    out = []
    for m in pattern.finditer(text):
        g = m.groupdict()
        score = g.get("score") or g.get("s1") or g.get("s2") or g.get("s3") or g.get("s4")
        lens = g.get("lens") or g.get("l1") or g.get("l2") or g.get("l3")
        if float(score) <= 10:
            out.append(finding(score, lens, text[m.end():].partition("\n")[0]))
    return out


def lens_results(text):
    """Findings per lens as reported: 0 for a clean lens, None for one that did not complete."""
    out = {}
    for m in LENS_RESULT_RE.finditer(text):
        n = 0 if m["none"] else None if m["partial"] else int(m["n"])
        for lens in re.findall(LENS, m["lenses"]):
            out.setdefault(lens, n)
    return out


def review(text, source):
    """The review result a text holds as kept findings, lens counts and its result line, or None."""
    in_ledger = source == "ledger"
    kept = findings(text, LEDGER_FINDING_RE if in_ledger else REPORT_FINDING_RE)
    lenses = lens_results(text)
    result = REVIEW_RESULT_RE.search(text) if in_ledger else None
    if not (kept or result or len(lenses) >= (1 if in_ledger else 2)):
        return None
    return {"source": source, "kept": kept, "lenses": lenses, "summary": result.group().strip() if result else ""}


def rework(inp):
    """The lines a tool call writes that record rework, each named by where it was written."""
    lines = [("ledger", m.group()) for m in REWORK_RE.finditer(ledger_text(inp))]
    lines += [("card", c) for c in cards(inp) if CARD_REWORK_RE.search(c)]
    return [f"{where}: {line.strip()}" for where, line in lines]
