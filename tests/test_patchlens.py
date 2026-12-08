from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from patchlens.cli import main
from patchlens.formatters import format_json, format_markdown, format_text
from patchlens.git_diff import parse_unified_diff
from patchlens.heuristics import run_local_heuristics
from patchlens.llm import parse_llm_response

SAMPLE_DIFF = """diff --git a/package-lock.json b/package-lock.json
index 1111111..2222222 100644
--- a/package-lock.json
+++ b/package-lock.json
@@ -1,2 +1,3 @@
 {
+  "lockfileVersion": 3
 }
diff --git a/app/auth.py b/app/auth.py
index 3333333..4444444 100644
--- a/app/auth.py
+++ b/app/auth.py
@@ -10,4 +10,7 @@ def login(user):
     if not user:
         return None
+    api_key = "xai-1234567890abcdef123456"
+    breakpoint()
+    # TODO: wire real auth
     return user
"""


class PatchlensTests(unittest.TestCase):
    def test_parse_diff_skips_lockfiles_and_tracks_lines(self) -> None:
        bundle = parse_unified_diff(SAMPLE_DIFF)
        self.assertEqual(len(bundle.files), 1)
        self.assertEqual(bundle.files[0].path, "app/auth.py")
        self.assertEqual(bundle.files[0].additions, 3)
        self.assertEqual(len(bundle.skipped_files), 1)
        self.assertEqual(bundle.skipped_files[0].path, "package-lock.json")
        self.assertEqual(bundle.skipped_files[0].skipped_reason, "ignored/lockfile")
        self.assertEqual(bundle.files[0].added_lines[0].line_no, 12)

    def test_local_heuristics_detect_secret_debugger_and_todo(self) -> None:
        bundle = parse_unified_diff(SAMPLE_DIFF)
        findings = run_local_heuristics(bundle)
        severities = [f.severity for f in findings]
        self.assertIn("high", severities)
        self.assertIn("medium", severities)
        self.assertIn("low", severities)
        self.assertEqual(len(findings), 3)

    def test_parse_llm_response_handles_fenced_json(self) -> None:
        raw = """```json
        {
          "summary": "Adds auth hook with a hardcoded token.",
          "findings": [
            {
              "severity": "high",
              "category": "security",
              "file": "app/auth.py",
              "line": 12,
              "title": "Hardcoded xAI key",
              "suggestion": "Read XAI_API_KEY from environment."
            }
          ]
        }
        ```"""
        result = parse_llm_response(raw, model="grok-code-fast-1", provider="xai")
        self.assertEqual(result.provider, "xai")
        self.assertEqual(result.model, "grok-code-fast-1")
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(result.findings[0].severity, "high")

    def test_formatters_output_valid_shapes(self) -> None:
        bundle = parse_unified_diff(SAMPLE_DIFF)
        findings = run_local_heuristics(bundle)
        text = format_text(bundle, findings, use_color=False)
        self.assertIn("[HIGH]", text)
        md = format_markdown(bundle, findings)
        self.assertIn("| Severity | Category |", md)
        parsed = json.loads(format_json(bundle, findings))
        self.assertEqual(parsed["stats"]["files"], 1)
        self.assertEqual(len(parsed["findings"]), 3)

    def test_cli_offline_fail_on_high(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(SAMPLE_DIFF)):
            with redirect_stdout(buf):
                rc = main(["--diff-file", "-", "--offline", "--fail-on", "high", "--format", "json"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["mode"], "offline")
        self.assertGreaterEqual(len(payload["findings"]), 1)


if __name__ == "__main__":
    unittest.main()
