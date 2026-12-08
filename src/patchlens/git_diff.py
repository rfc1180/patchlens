from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

NOISY_FILE_PATTERNS: Tuple[str, ...] = (
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    "go.sum",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.svg",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.webp",
    "*.pdf",
    "*.woff",
    "*.woff2",
)

DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class AddedLine:
    line_no: int
    content: str


@dataclass
class FileDiff:
    path: str
    raw: str
    additions: int = 0
    deletions: int = 0
    added_lines: List[AddedLine] = field(default_factory=list)
    skipped_reason: Optional[str] = None


@dataclass
class DiffBundle:
    files: List[FileDiff]
    skipped_files: List[FileDiff]
    truncated: bool = False

    @property
    def total_additions(self) -> int:
        return sum(f.additions for f in self.files)

    @property
    def total_deletions(self) -> int:
        return sum(f.deletions for f in self.files)

    @property
    def raw_text(self) -> str:
        return "\n".join(f.raw for f in self.files)

    @property
    def estimated_tokens(self) -> int:
        # Rough heuristic (~4 chars per token for mixed code/diff).
        text = self.raw_text
        return max(1, (len(text) + 3) // 4) if text else 0


def is_noisy_path(path: str, extra_ignore: Sequence[str] = ()) -> bool:
    basename = path.rsplit("/", 1)[-1]
    patterns = (*NOISY_FILE_PATTERNS, *extra_ignore)
    for pattern in patterns:
        if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(basename, pattern):
            return True
    return False


def collect_git_diff(
    staged: bool = False,
    base: Optional[str] = None,
    commit: Optional[str] = None,
    cwd: Optional[str] = None,
) -> str:
    cmd = ["git", "diff", "--no-color", "--unified=3"]
    if commit:
        cmd = ["git", "show", "--no-color", "--format=", "--unified=3", commit]
    elif base:
        cmd.append(f"{base}...HEAD")
    elif staged:
        cmd.append("--cached")

    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip() or f"git exited with code {proc.returncode}"
        raise RuntimeError(err)
    return proc.stdout


def parse_unified_diff(
    diff_text: str,
    max_tokens: int = 12000,
    extra_ignore: Sequence[str] = (),
) -> DiffBundle:
    if not diff_text.strip():
        return DiffBundle(files=[], skipped_files=[])

    chunks: List[Tuple[str, List[str]]] = []
    current_path: Optional[str] = None
    current_lines: List[str] = []

    for line in diff_text.splitlines():
        match = DIFF_HEADER_RE.match(line)
        if match:
            if current_path is not None:
                chunks.append((current_path, current_lines))
            current_path = match.group(2)
            current_lines = [line]
        elif current_path is not None:
            current_lines.append(line)

    if current_path is not None:
        chunks.append((current_path, current_lines))

    kept: List[FileDiff] = []
    skipped: List[FileDiff] = []
    char_budget = max(500, max_tokens * 4)
    used_chars = 0
    truncated = False

    for path, lines in chunks:
        raw = "\n".join(lines)
        if "Binary files " in raw or "GIT binary patch" in raw:
            skipped.append(FileDiff(path=path, raw="", skipped_reason="binary"))
            continue
        if is_noisy_path(path, extra_ignore=extra_ignore):
            skipped.append(FileDiff(path=path, raw="", skipped_reason="ignored/lockfile"))
            continue

        additions = 0
        deletions = 0
        added_lines: List[AddedLine] = []
        new_line_no = 0

        for line in lines:
            hunk = HUNK_HEADER_RE.match(line)
            if hunk:
                new_line_no = int(hunk.group(1))
                continue
            if line.startswith("+++") or line.startswith("---"):
                continue
            if line.startswith("+"):
                additions += 1
                added_lines.append(AddedLine(line_no=new_line_no, content=line[1:]))
                new_line_no += 1
            elif line.startswith("-"):
                deletions += 1
            elif line.startswith(" "):
                new_line_no += 1

        if used_chars + len(raw) > char_budget and kept:
            truncated = True
            skipped.append(FileDiff(path=path, raw="", skipped_reason="token budget"))
            continue

        used_chars += len(raw)
        kept.append(
            FileDiff(
                path=path,
                raw=raw,
                additions=additions,
                deletions=deletions,
                added_lines=added_lines,
            )
        )

    return DiffBundle(files=kept, skipped_files=skipped, truncated=truncated)
