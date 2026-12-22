"""Exact token accounting for Claude Code transcripts (main session or subagent JSONL).

  python ae_usage.py <transcript.jsonl | agentId> [...]   -> JSON per transcript + totals
Counts each assistant API message once (dedup by message id): input, cache write, cache read, output,
turns, tool calls, wall time. Cost is given in input-token equivalents (ITE) with Anthropic's standard
multipliers (cache write 1.25x, cache read 0.1x, output 5x the input price), plus USD for a given
input price per million tokens (--usd-per-mtok, default 3.0 = Sonnet-class; set yours).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

SUB_DIRS = list((Path.home() / ".claude" / "projects").glob("*/*/subagents"))


def find(arg: str) -> Path:
    p = Path(arg)
    if p.exists():
        return p
    for d in SUB_DIRS:
        hit = d / f"agent-{arg}.jsonl"
        if hit.exists():
            return hit
    raise FileNotFoundError(arg)


def usage(path: Path, usd_per_mtok: float = 3.0) -> dict:
    seen, tot = {}, dict(input=0, cache_write=0, cache_read=0, output=0)
    tools, t0, t1 = 0, None, None
    for line in path.open(encoding="utf-8"):
        try:
            o = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = o.get("timestamp")
        if ts and (t0 or o.get("type") == "user"):      # earlier attachments can predate the launch
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            t0, t1 = (t if t0 is None or t < t0 else t0), (t if t1 is None or t > t1 else t1)
        if o.get("type") != "assistant":
            continue
        m = o.get("message") or {}
        tools += sum(1 for c in m.get("content") or [] if isinstance(c, dict) and c.get("type") == "tool_use")
        u, mid = m.get("usage"), m.get("id")
        if u and mid:
            seen[mid] = u                      # streamed chunks repeat usage; keep the last (final) one
    for u in seen.values():
        tot["input"] += u.get("input_tokens", 0) or 0
        tot["cache_write"] += u.get("cache_creation_input_tokens", 0) or 0
        tot["cache_read"] += u.get("cache_read_input_tokens", 0) or 0
        tot["output"] += u.get("output_tokens", 0) or 0
    ite = tot["input"] + 1.25 * tot["cache_write"] + 0.1 * tot["cache_read"] + 5 * tot["output"]
    return dict(file=path.name, turns=len(seen), tool_calls=tools, **tot,
                total=sum(tot.values()), ite=round(ite), usd=round(ite * usd_per_mtok / 1e6, 4),
                seconds=round((t1 - t0).total_seconds(), 1) if t0 and t1 else None)


def main(argv: list[str]) -> None:
    price = 3.0
    if "--usd-per-mtok" in argv:
        i = argv.index("--usd-per-mtok"); price = float(argv[i + 1]); del argv[i:i + 2]
    rows = [usage(find(a), price) for a in argv]
    total = {k: sum(r[k] for r in rows) for k in ("turns", "tool_calls", "input", "cache_write", "cache_read", "output", "total", "ite", "usd")}
    total["usd"] = round(total["usd"], 4)
    total["wall_seconds_max"] = max((r["seconds"] or 0) for r in rows) if rows else 0
    print(json.dumps(dict(rows=rows, total=total), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
