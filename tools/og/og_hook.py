"""PreToolUse hook for Read: progressive disclosure for Markdown documents too big for one Read.

Measured on 44 real blocks: all 12 files over 5K tokens were then read in full anyway, so blocking a file that
fits in one Read only adds a round trip. Above Read's 25K-token page limit a whole read cannot succeed in one
call, and the index with line numbers is what the agent needs next.

First whole-file Read of such a .md in a session -> denied once, with the compact index and the og commands
in the reason (costs ~5-15% of the file). The same Read again within 15 minutes is allowed (full-context
fallback; also needed before Edit). Reads with offset/limit, small files and other types pass untouched.
Disable: set OG_HOOK=0. Any error -> allow (never blocks work).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

MIN_TOKENS = 25_000               # one Read page
MAX_INDEX_SHARE = 0.25            # if the index itself is this large, just read the file
RETRY_WINDOW_S = 15 * 60
EXTS = {".md", ".mdx", ".markdown"}


def decide(data: dict) -> dict | None:
    if os.environ.get("OG_HOOK", "1") == "0" or data.get("tool_name") != "Read":
        return None
    ti = data.get("tool_input") or {}
    path = ti.get("file_path", "")
    if not path or Path(path).suffix.lower() not in EXTS or ti.get("offset") or ti.get("limit"):
        return None
    if any((d / ".og-off").exists() for d in Path(path).resolve().parents):   # per-folder opt-out
        return None
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from og_format import CHARS_PER_TOKEN
    if size / CHARS_PER_TOKEN < MIN_TOKENS:
        return None
    import og_engine as E
    from og_format import est_tokens
    from og_store import Store, norm
    store = Store()
    session = data.get("session_id", "") or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    key = norm(path)
    recent = store.db.execute(
        "select ts from events where ((op='hook-deny' and session=?) or (op='read' and mode='redirect')) "
        "and path=? and ts>?", (session, key, time.time() - RETRY_WINDOW_S)).fetchone()
    if recent:
        store.log(session, "hook-allow", path, "full", int(size / CHARS_PER_TOKEN), int(size / CHARS_PER_TOKEN), "retry after index")
        return None
    doc = store.load(path)
    T = sum(est_tokens(n.markdown()) for n in doc.nodes)
    idx = E.index_text(doc)
    if T < MIN_TOKENS or est_tokens(idx) > T * MAX_INDEX_SHARE:
        return None
    store.log(session, "hook-deny", path, "index", est_tokens(idx), T, "")
    reason = (
        f"og: {Path(path).name} is ~{T} tokens. Read only what you need (ObjectGraph progressive disclosure):\n"
        f"  og read \"{path}\" -q \"<your question>\"        (auto: selective nodes or whole file)\n"
        f"  og get \"{path}#<id>[,<id>]\"                     (nodes + prerequisites)\n"
        f"Or MCP tools og_read / og_get. If you need the whole file (editing, full review, or selection "
        f"is unsure), repeat this exact Read and it will be allowed.\n\n{idx}")
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        out = decide(data)
        if out:
            sys.stdout.reconfigure(encoding="utf-8")
            print(json.dumps(out))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
