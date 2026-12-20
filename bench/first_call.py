"""First-call token split for Claude Code sub-agents: what an agent pays before it reads your task.

  python first_call.py [path ...]     paths: subagent .jsonl files or folders (default: all of ~/.claude/projects)

For each transcript, prints the usage of its FIRST assistant API message:
uncached input, cache write, cache read, and the cost in input-token equivalents (ITE: write 1.25x, read 0.1x).
Agents launched in the same second usually show cache_read 0: each one wrote the whole prefix itself.
Standard library only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

WRITE_MULT = 1.25
READ_MULT = 0.1


def first_usage(path: Path) -> tuple[str, dict] | None:
    """Return (timestamp, usage) of the first assistant message that carries usage, or None."""
    try:
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if '"assistant"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                usage = rec.get("message", {}).get("usage")
                if rec.get("type") == "assistant" and usage:
                    return rec.get("timestamp", ""), usage
    except OSError as exc:
        print(f"skip {path}: {exc}", file=sys.stderr)
    return None


def transcripts(args: list[str]) -> list[Path]:
    roots = [Path(a) for a in args] or [Path.home() / ".claude" / "projects"]
    out: list[Path] = []
    for root in roots:
        if root.is_file():
            out.append(root)
        elif root.is_dir():
            out.extend(sorted(root.rglob("subagents/agent-*.jsonl")) or sorted(root.glob("*.jsonl")))
        else:
            print(f"not found: {root}", file=sys.stderr)
    return out


def main(argv: list[str]) -> int:
    rows = []
    for path in transcripts(argv):
        hit = first_usage(path)
        if not hit:
            continue
        ts, u = hit
        inp = u.get("input_tokens", 0)
        write = u.get("cache_creation_input_tokens", 0)
        read = u.get("cache_read_input_tokens", 0)
        ite = inp + WRITE_MULT * write + READ_MULT * read
        rows.append((ts, path.name, inp, write, read, inp + write + read, round(ite)))
    if not rows:
        print("no sub-agent transcripts with usage found")
        return 1
    print(f"{'started':24} {'transcript':32} {'uncached':>9} {'write':>8} {'read':>8} {'prefix':>8} {'ITE':>8}")
    for ts, name, inp, write, read, prefix, ite in sorted(rows):
        print(f"{ts[:23]:24} {name[:32]:32} {inp:>9,} {write:>8,} {read:>8,} {prefix:>8,} {ite:>8,}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
