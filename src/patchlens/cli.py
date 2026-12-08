from __future__ import annotations

import argparse
import sys
from typing import List, Optional, Sequence

from . import __version__
from .formatters import format_json, format_markdown, format_text
from .git_diff import collect_git_diff, parse_unified_diff
from .heuristics import SEVERITY_ORDER, max_severity, run_local_heuristics
from .llm import PROVIDERS, request_llm_review


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="patchlens",
        description="Zero-dependency CLI for fast local & Grok-powered git diff reviews.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    target = parser.add_mutually_exclusive_group()
    target.add_argument("--staged", action="store_true", help="Review staged changes (git diff --cached)")
    target.add_argument("--base", metavar="REF", help="Review branch diff against REF (REF...HEAD)")
    target.add_argument("--commit", metavar="SHA", help="Review a specific commit")
    target.add_argument("--diff-file", metavar="PATH", help="Read a unified diff from a file ('-' for stdin)")

    parser.add_argument("--offline", action="store_true", help="Run local heuristics only (no API calls)")
    parser.add_argument(
        "--provider",
        choices=sorted(PROVIDERS.keys()),
        default="xai",
        help="LLM provider (default: xai)",
    )
    parser.add_argument("--model", help="Override LLM model (default: grok-code-fast-1 for xai)")
    parser.add_argument("--base-url", help="Override OpenAI-compatible API base URL")
    parser.add_argument("--max-tokens", type=int, default=12000, help="Diff token budget (default: 12000)")
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        help="Extra glob pattern to ignore (repeatable)",
    )
    parser.add_argument(
        "--format",
        choices=("text", "md", "json"),
        default="text",
        help="Output format (default: text)",
    )
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors in text output")
    parser.add_argument(
        "--fail-on",
        choices=("none", "low", "medium", "high"),
        default="none",
        help="Exit with code 1 if any finding meets or exceeds this severity",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.diff_file:
            if args.diff_file == "-":
                diff_text = sys.stdin.read()
            else:
                with open(args.diff_file, "r", encoding="utf-8") as fh:
                    diff_text = fh.read()
        else:
            diff_text = collect_git_diff(
                staged=args.staged,
                base=args.base,
                commit=args.commit,
            )
    except Exception as exc:
        print(f"patchlens error: {exc}", file=sys.stderr)
        return 2

    bundle = parse_unified_diff(
        diff_text,
        max_tokens=args.max_tokens,
        extra_ignore=args.ignore,
    )

    if not bundle.files:
        print("patchlens: no reviewable diff changes found.")
        return 0

    findings = run_local_heuristics(bundle)
    summary: Optional[str] = None
    mode_label = "offline"

    if not args.offline:
        try:
            review = request_llm_review(
                bundle=bundle,
                provider=args.provider,
                model=args.model,
                base_url=args.base_url,
            )
            findings.extend(review.findings)
            summary = review.summary
            mode_label = f"{review.provider}:{review.model}"
        except Exception as exc:
            print(f"patchlens error: {exc}", file=sys.stderr)
            return 2

    use_color = sys.stdout.isatty() and not args.no_color
    if args.format == "json":
        output = format_json(bundle, findings, summary=summary, mode_label=mode_label)
    elif args.format == "md":
        output = format_markdown(bundle, findings, summary=summary, mode_label=mode_label)
    else:
        output = format_text(
            bundle,
            findings,
            summary=summary,
            mode_label=mode_label,
            use_color=use_color,
        )
    print(output)

    if args.fail_on != "none":
        threshold = SEVERITY_ORDER[args.fail_on]
        if max_severity(findings) >= threshold:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
