from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .git_diff import DiffBundle
from .heuristics import Finding

PROVIDERS: Dict[str, Tuple[str, str, str]] = {
    # provider: (default_base_url, default_model, api_key_env)
    "xai": ("https://api.x.ai/v1", "grok-code-fast-1", "XAI_API_KEY"),
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY"),
}

SYSTEM_PROMPT = """You are a senior software engineer performing a concise, high-signal code review on a unified git diff.
Return ONLY valid JSON with this exact schema:
{
  "summary": "1-2 sentence overview of the change and overall risk",
  "findings": [
    {
      "severity": "high" | "medium" | "low",
      "category": "bug" | "security" | "perf" | "hygiene",
      "file": "relative/path.py",
      "line": 42,
      "title": "short issue title",
      "suggestion": "concrete fix in 1 sentence"
    }
  ]
}
Rules:
- Focus on real bugs, regressions, security issues, race conditions, and edge cases.
- Do not nitpick formatting or invent issues when the diff is clean.
- If there are no real issues, return an empty findings array.
"""


@dataclass
class ReviewResult:
    summary: str
    findings: List[Finding]
    model: str
    provider: str


def resolve_provider_config(
    provider: str = "xai",
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Tuple[str, str, Optional[str]]:
    if provider not in PROVIDERS:
        raise ValueError(f"Unsupported provider '{provider}'. Choose from: {', '.join(PROVIDERS)}")
    default_url, default_model, env_var = PROVIDERS[provider]
    resolved_url = (base_url or os.environ.get("PATCHLENS_BASE_URL") or default_url).rstrip("/")
    resolved_model = model or os.environ.get("PATCHLENS_MODEL") or default_model
    resolved_key = api_key or os.environ.get(env_var) or os.environ.get("PATCHLENS_API_KEY")
    return resolved_url, resolved_model, resolved_key


def parse_llm_response(raw_content: str, model: str, provider: str) -> ReviewResult:
    text = raw_content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()

    data = json.loads(text)
    summary = str(data.get("summary") or "Review complete.").strip()
    parsed: List[Finding] = []
    for item in data.get("findings") or []:
        severity = str(item.get("severity", "low")).lower()
        if severity not in ("high", "medium", "low"):
            severity = "low"
        category = str(item.get("category", "bug")).lower()
        file_path = str(item.get("file", "unknown"))
        try:
            line_no = int(item.get("line", 0))
        except (TypeError, ValueError):
            line_no = 0
        parsed.append(
            Finding(
                severity=severity,
                category=category,
                file=file_path,
                line=line_no,
                title=str(item.get("title", "Issue")).strip(),
                suggestion=str(item.get("suggestion", "")).strip(),
                source=provider,
            )
        )
    return ReviewResult(summary=summary, findings=parsed, model=model, provider=provider)


def request_llm_review(
    bundle: DiffBundle,
    provider: str = "xai",
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: int = 45,
) -> ReviewResult:
    resolved_url, resolved_model, resolved_key = resolve_provider_config(
        provider=provider, model=model, base_url=base_url, api_key=api_key
    )
    if not resolved_key:
        env_var = PROVIDERS[provider][2]
        raise RuntimeError(
            f"Missing API key for provider '{provider}'. Set {env_var} or pass --offline."
        )

    payload = {
        "model": resolved_model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Review this unified git diff:\n\n{bundle.raw_text}",
            },
        ],
    }

    req = urllib.request.Request(
        url=f"{resolved_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {resolved_key}",
            "User-Agent": "patchlens/0.1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"LLM API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting {resolved_url}: {exc.reason}") from exc

    content = body["choices"][0]["message"]["content"]
    return parse_llm_response(content, model=resolved_model, provider=provider)
