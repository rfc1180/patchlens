# patchlens

[![CI](https://github.com/rfc1180/patchlens/actions/workflows/ci.yml/badge.svg)](https://github.com/rfc1180/patchlens/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Zero-dependency Python CLI for fast local & **xAI Grok**-powered `git diff` code reviews.

`patchlens` filters noisy files (lockfiles, minified bundles, binaries), tracks token budgets, runs instant offline safety heuristics (hardcoded secrets, leftover debuggers, `eval`/`shell=True`, `TODO`s), and optionally sends the clean diff to **xAI Grok** (`grok-code-fast-1` by default) or any OpenAI-compatible API for structured bug & security review.

## Features

- **Zero external dependencies** — pure Python 3.9+ stdlib, installs in a second.
- **xAI Grok native default** — works out of the box with `XAI_API_KEY` (`https://api.x.ai/v1`), plus OpenAI-compatible endpoints.
- **Offline mode (`--offline`)** — fast local diff heuristics with zero network calls.
- **Noise filtering & token budget** — automatically skips lockfiles, binaries, and minified assets.
- **CI & PR ready** — outputs clean terminal text, GitHub-flavored Markdown (`--format md`), or JSON (`--format json`), with configurable exit codes (`--fail-on high`).

## Install

```bash
# Try instantly without installing (requires uv)
uvx --from git+https://github.com/rfc1180/patchlens.git patchlens --help

# Or install permanently
pip install git+https://github.com/rfc1180/patchlens.git
```

Or run directly without installing:

```bash
PYTHONPATH=src python3 -m patchlens --help
```

## Quick Start

### 1. Offline pre-commit check (no API key required)

```bash
patchlens --staged --offline --fail-on high
```

### 2. AI diff review with xAI Grok

```bash
export XAI_API_KEY="xai-..."
patchlens --staged
```

Review a branch against `main` and format as a Markdown PR comment:

```bash
patchlens --base main --format md
```

Review a specific commit with a custom Grok model:

```bash
patchlens --commit HEAD --model grok-4
```

### 3. Example output

```text
patchlens (xai:grok-code-fast-1) — 1 file(s), +3/-0 lines, ~95 tokens
Skipped: package-lock.json (ignored/lockfile)

Summary: Adds login helper with a hardcoded API key and leftover debugger hook.

[HIGH] security app/auth.py:12 (local)
  Potential hardcoded API key or token
  Fix: Move secrets to environment variables or a secret manager before committing.
[MEDIUM] hygiene app/auth.py:13 (local)
  Leftover Python debugger statement
  Fix: Remove interactive debugger hooks before committing.
```

## Options

| Flag | Description |
| --- | --- |
| `--staged` | Review staged changes (`git diff --cached`) |
| `--base REF` | Review branch changes (`REF...HEAD`) |
| `--commit SHA` | Review a single commit |
| `--diff-file PATH` | Read a unified diff from a file or `-` for stdin |
| `--offline` | Run local heuristics only |
| `--provider {xai,openai}` | LLM provider (default: `xai`) |
| `--model MODEL` | Override model name (default: `grok-code-fast-1`) |
| `--base-url URL` | Override OpenAI-compatible API endpoint |
| `--max-tokens N` | Diff token budget before skipping extra files (default: `12000`) |
| `--format {text,md,json}` | Output format |
| `--fail-on {none,low,medium,high}` | Exit with code `1` when findings meet threshold |

## Development

```bash
python3 -m unittest discover -s tests -v
```

## Related

- [promptbench](https://github.com/rfc1180/promptbench) — repeatable LLM prompt eval & latency benchmark runner
- [tokencut](https://github.com/rfc1180/tokencut) — codebase LLM token-weight & context budget profiler

## License

MIT
