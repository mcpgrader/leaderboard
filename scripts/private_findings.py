"""Private security findings: the rules whose details stay off everything the leaderboard publishes.

A finding of a rule in PRIVATE_RULES names something an attacker could use on a listed server: an unconstrained
shell, code or SQL-like parameter (SEC006), plain HTTP to a remote host (SEC010), or a secret-looking parameter sent
as an HTTP header (SEC011). The tool list a finding comes from is public and anyone can grade it again; the leaderboard
just does not hand out a ranked list of where to look. So everything it publishes (the site, social cards, the `data`
branch) keeps only the rule id, the severity and the number of such findings. The tool, parameter, message, JSON
pointer and fix go only to the maintainers, privately (POLICY.md, "Security findings"; docs/ops.md, "Private security
findings").

The grade and score are not changed: they are computed from the full findings before anything is redacted.

This list is the one place to change. A rule is added by a reviewed pull request that also updates POLICY.md,
docs/site/methodology.md and docs/site/notice-process.md, which name every rule in it (tests/test_private_findings.py
checks that).
"""

from __future__ import annotations

import html
import json
import re

PRIVATE_RULES = frozenset({"SEC006", "SEC010", "SEC011"})

# How long a new private finding keeps a server at its last published state (or hidden, when it had none).
EMBARGO_DAYS = 90

PRIVATE_MESSAGE = "Security finding shared privately with the maintainers"

# Top-level report lists that can quote a finding (grade caps, "why not A" reasons). An item that mentions a private
# finding is dropped from them.
QUOTING_LISTS = ("caps", "whyNotA", "whyNotAParts")

# Strings shorter than this, once normalised, are too generic to search for in published text.
MIN_LEAK_CHARS = 12


def is_private(finding) -> bool:
    return isinstance(finding, dict) and finding.get("id") in PRIVATE_RULES


def private_findings(report) -> list[dict]:
    findings = report.get("findings") if isinstance(report, dict) else None
    return [f for f in findings if is_private(f)] if isinstance(findings, list) else []


def private_counts(report) -> dict[str, int]:
    """The number of findings of each private rule in a report (redacted or not)."""
    counts: dict[str, int] = {}
    for finding in private_findings(report):
        counts[finding["id"]] = counts.get(finding["id"], 0) + 1
    return counts


def has_more(report_counts: dict[str, int], baseline: dict[str, int]) -> bool:
    """True when some private rule has more findings than in `baseline`."""
    return any(n > baseline.get(rule, 0) for rule, n in report_counts.items())


def redacted_finding(finding: dict) -> dict:
    """Only the rule id, severity and category stay. Every other field is set to nothing or left out, so a field
    a later mcpgrader adds is never carried through by mistake."""
    out = {
        "id": finding["id"], "severity": finding.get("severity"), "category": finding.get("category", "security"),
        "tool": None, "message": PRIVATE_MESSAGE, "fix": None, "specUrl": None, "jsonPointer": None,
    }
    if isinstance(finding.get("deduction"), int) and not isinstance(finding.get("deduction"), bool):
        out["deduction"] = finding["deduction"]
    return out


def secrets_of(report) -> list[str]:
    """The messages of the private findings of a report, which must never be published. The guard in aggregate.py
    searches the published files for them.

    Tool names and JSON pointers are not searched for: the tool list is public, so a tool name is on the page anyway,
    and a public finding (a missing parameter description, say) can point at the same parameter. What is kept back is
    that a private rule is about that tool and parameter, which the message says."""
    texts = []
    for finding in private_findings(report):
        value = finding.get("message")
        if isinstance(value, str) and value != PRIVATE_MESSAGE and len(normalise(value)) >= MIN_LEAK_CHARS:
            texts.append(value)
    return texts


def mentions(item, finding_ids: set[str], texts: list[str], tools: set[str]) -> bool:
    """True when `item` names a private rule, quotes a private finding, or names its tool as a whole word (so a short
    tool name such as `get` does not drop every item that contains those letters)."""
    text = json.dumps(item, ensure_ascii=False) if not isinstance(item, str) else item
    return (any(rule in text for rule in finding_ids) or any(t in text for t in texts)
            or any(tool and re.search(rf"(?<![A-Za-z0-9_-]){re.escape(tool)}(?![A-Za-z0-9_-])", text) for tool in tools))


def redact_report(report: dict) -> dict:
    """A copy of `report` with every private finding reduced to its rule id, severity and category, and every item of
    a quoting list (`caps`, `whyNotA`, `whyNotAParts`) that mentions one dropped."""
    found = private_findings(report)
    if not found:
        return report
    out = dict(report)
    out["findings"] = [redacted_finding(f) if is_private(f) else f for f in report["findings"]]
    ids = {f["id"] for f in found}
    texts = [t for f in found for t in (f.get("message"), f.get("fix"), f.get("jsonPointer")) if isinstance(t, str) and t]
    tools = {t for f in found for t in [f.get("tool"), *(f.get("affectedToolNames") or [])] if isinstance(t, str)}
    for key in QUOTING_LISTS:
        if isinstance(out.get(key), list):
            out[key] = [item for item in out[key] if not mentions(item, ids, texts, tools)]
    return out


TABLE_ROW_RE = re.compile(r"^\|\s*([^|]*?)\s*\|\s*([A-Z]{2,5}\d{3})\s*\|")


def redact_markdown(text: str, report: dict) -> str:
    """report.md with the rows of private findings reduced to severity, rule id and the private message. Any other
    line that names a private rule (such as the "Affected tools" list) is dropped."""
    ids = {f["id"] for f in private_findings(report)}
    if not ids:
        return text
    lines = []
    for line in text.splitlines():
        row = TABLE_ROW_RE.match(line)
        if row and row.group(2) in ids:
            lines.append(f"| {row.group(1)} | {row.group(2)} |  | {PRIVATE_MESSAGE} |  |")
        elif any(rule in line for rule in ids):
            continue
        else:
            lines.append(line)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def normalise(text: str) -> str:
    """Lower case letters and digits only, after removing HTML tags, entities and Markdown escapes, so a message
    is found whether it is shown as plain text, Markdown or HTML."""
    text = html.unescape(re.sub(r"<[^>]*>", "", text)).replace("\\", "")
    return re.sub(r"[^a-z0-9]", "", text.lower())


def leaks(text: str, secrets: list[str]) -> bool:
    """True when `text` holds any of `secrets`."""
    flat = normalise(text)
    return any(normalise(s) in flat for s in secrets if len(normalise(s)) >= MIN_LEAK_CHARS)
