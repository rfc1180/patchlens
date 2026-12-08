from __future__ import annotations

import json
from dataclasses import asdict
from typing import List, Optional

from .git_diff import DiffBundle
from .heuristics import Finding, SEVERITY_ORDER

ANSI = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "yellow": "\033[33m",
    "cyan": "\033[36m",
    "green": "\033[32m",
}


def _color(text: str, code: str, use_color: bool) -> str:
    if not use_color:
        return text
    return f"{ANSI[code]}{text}{ANSI['reset']}"


def _sort_findings(findings: List[Finding]) -> List[Finding]:
    return sorted(
        findings,
        key=lambda f: (-SEVERITY_ORDER.get(f.severity, 0), f.file, f.line),
    )


def format_text(
    bundle: DiffBundle,
    findings: List[Finding],
    summary: Optional[str] = None,
    mode_label: str = "offline",
    use_color: bool = True,
) -> str:
    lines: List[str] = []
    header = (
        f"patchlens ({mode_label}) — "
        f"{len(bundle.files)} file(s), +{bundle.total_additions}/-{bundle.total_deletions} lines, "
        f"~{bundle.estimated_tokens} tokens"
    )
    lines.append(_color(header, "bold", use_color))

    if bundle.skipped_files:
        skipped_names = ", ".join(f"{f.path} ({f.skipped_reason})" for f in bundle.skipped_files)
        lines.append(_color(f"Skipped: {skipped_names}", "dim", use_color))

    if summary:
        lines.append("")
        lines.append(f"Summary: {summary}")

    sorted_findings = _sort_findings(findings)
    lines.append("")
    if not sorted_findings:
        lines.append(_color("No issues found.", "green", use_color))
        return "\n".join(lines)

    sev_color = {"high": "red", "medium": "yellow", "low": "cyan"}
    for f in sorted_findings:
        badge = _color(f"[{f.severity.upper()}]", sev_color.get(f.severity, "cyan"), use_color)
        loc = f"{f.file}:{f.line}" if f.line else f.file
        lines.append(f"{badge} {f.category} {loc} ({f.source})")
        lines.append(f"  {f.title}")
        if f.suggestion:
            lines.append(_color(f"  Fix: {f.suggestion}", "dim", use_color))
    return "\n".join(lines)


def format_markdown(
    bundle: DiffBundle,
    findings: List[Finding],
    summary: Optional[str] = None,
    mode_label: str = "offline",
) -> str:
    lines: List[str] = [
        f"### patchlens review (`{mode_label}`)",
        "",
        f"- **Files reviewed:** {len(bundle.files)} (`+{bundle.total_additions}` / `-{bundle.total_deletions}`)",
        f"- **Estimated tokens:** ~{bundle.estimated_tokens}",
    ]
    if summary:
        lines.extend(["", f"> {summary}"])

    sorted_findings = _sort_findings(findings)
    lines.append("")
    if not sorted_findings:
        lines.append("No issues found.")
        return "\n".join(lines)

    lines.append("| Severity | Category | Location | Issue | Suggestion |")
    lines.append("| --- | --- | --- | --- | --- |")
    for f in sorted_findings:
        loc = f"`{f.file}:{f.line}`" if f.line else f"`{f.file}`"
        lines.append(
            f"| **{f.severity.upper()}** | `{f.category}` | {loc} | {f.title} | {f.suggestion} |"
        )
    return "\n".join(lines)


def format_json(
    bundle: DiffBundle,
    findings: List[Finding],
    summary: Optional[str] = None,
    mode_label: str = "offline",
) -> str:
    payload = {
        "mode": mode_label,
        "summary": summary,
        "stats": {
            "files": len(bundle.files),
            "skipped_files": len(bundle.skipped_files),
            "additions": bundle.total_additions,
            "deletions": bundle.total_deletions,
            "estimated_tokens": bundle.estimated_tokens,
            "truncated": bundle.truncated,
        },
        "findings": [asdict(f) for f in _sort_findings(findings)],
    }
    return json.dumps(payload, indent=2)
