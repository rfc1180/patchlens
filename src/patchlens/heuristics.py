from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

from .git_diff import DiffBundle

SEVERITY_ORDER = {"low": 1, "medium": 2, "high": 3}


@dataclass
class Finding:
    severity: str  # "high" | "medium" | "low"
    category: str  # "security" | "bug" | "perf" | "hygiene"
    file: str
    line: int
    title: str
    suggestion: str
    source: str = "local"


_RULES: Tuple[Tuple[re.Pattern[str], str, str, str, str], ...] = (
    (
        re.compile(r"(?:xai-|sk-|ghp_|gho_|AKIA)[A-Za-z0-9_\-]{12,}"),
        "high",
        "security",
        "Potential hardcoded API key or token",
        "Move secrets to environment variables or a secret manager before committing.",
    ),
    (
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        "high",
        "security",
        "Private key detected in diff",
        "Remove the private key immediately and rotate it if it was ever exposed.",
    ),
    (
        re.compile(r"\b(?:eval|exec)\s*\("),
        "high",
        "security",
        "Dynamic code execution via eval/exec",
        "Avoid evaluating untrusted input; use safe parsing (e.g. ast.literal_eval or json.loads).",
    ),
    (
        re.compile(r"subprocess\.[A-Za-z_]+\([^)]*shell\s*=\s*True"),
        "medium",
        "security",
        "Subprocess invoked with shell=True",
        "Pass an argument list with shell=False to prevent shell injection.",
    ),
    (
        re.compile(r"\b(?:breakpoint|pdb\.set_trace)\s*\("),
        "medium",
        "hygiene",
        "Leftover Python debugger statement",
        "Remove interactive debugger hooks before committing.",
    ),
    (
        re.compile(r"\bdebugger\s*;?"),
        "medium",
        "hygiene",
        "Leftover JavaScript debugger statement",
        "Remove debugger statements before merging.",
    ),
    (
        re.compile(r"\bconsole\.log\s*\("),
        "low",
        "hygiene",
        "Debug console.log added",
        "Replace with structured logging or remove if temporary.",
    ),
    (
        re.compile(r"#\s*(?:TODO|FIXME|XXX)\b|//\s*(?:TODO|FIXME|XXX)\b"),
        "low",
        "hygiene",
        "Unresolved TODO/FIXME marker",
        "Track follow-up work in an issue or resolve before merging.",
    ),
)


def run_local_heuristics(bundle: DiffBundle) -> List[Finding]:
    findings: List[Finding] = []
    for file_diff in bundle.files:
        for added in file_diff.added_lines:
            for pattern, severity, category, title, suggestion in _RULES:
                if pattern.search(added.content):
                    findings.append(
                        Finding(
                            severity=severity,
                            category=category,
                            file=file_diff.path,
                            line=added.line_no,
                            title=title,
                            suggestion=suggestion,
                            source="local",
                        )
                    )
                    break
    return findings


def max_severity(findings: List[Finding]) -> int:
    if not findings:
        return 0
    return max(SEVERITY_ORDER.get(f.severity.lower(), 1) for f in findings)
