"""Minimal MCP server (stdio, JSON-RPC 2.0, stdlib only) exposing the og runtime to every agent."""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import og  # noqa: E402
from og_store import Store  # noqa: E402

S = {"type": "string"}
TOOLS = [
    dict(name="og_read", description=(
        "Read a Markdown/.og document through ObjectGraph. Auto-chooses whole file, selected nodes "
        "(+ prerequisites + pinned warnings) or passages from the question; falls back to the whole file when "
        "selection risks accuracy. Use instead of Read for docs > ~2,000 tokens when you need specific facts. "
        "complexity: lookup (one fact) | task (doing a job from the doc) | deep (need it all)."),
        inputSchema=dict(type="object", required=["path"], properties=dict(
            path=S, query=S, complexity=dict(type="string", enum=["lookup", "task", "deep"]),
            budget=dict(type="integer"), role=S))),
    dict(name="og_index", description="Pass 1: compact index of a document (node id | tokens | keywords); with query, best matches marked *.",
         inputSchema=dict(type="object", required=["path"], properties=dict(path=S, query=S, role=S))),
    dict(name="og_get", description="Resolve node ids from a document with their prerequisites, in order. ref = <path>#id1,id2.",
         inputSchema=dict(type="object", required=["ref"], properties=dict(
             ref=S, depth=dict(type="integer"), level=dict(type="string", enum=["full", "dense"]), role=S, query=S,
             budget=dict(type="integer")))),
    dict(name="og_search", description="BM25 search across the indexed workspace (skills, CLAUDE.md, rules, or given roots). Returns path#id refs for og_get.",
         inputSchema=dict(type="object", required=["query"], properties=dict(
             query=S, roots=dict(type="array", items=S), k=dict(type="integer"), role=S))),
]


TOOLS += [
    dict(name="og_kb", description=("Shared knowledge ledger for parallel agents. action=find (query) before researching; "
         "action=claim (topic, agent = your name, required) to take a research topic; action=add (topic, fact, evidence = absolute path:line) after verifying a fact. "
         "Facts whose evidence file changed are marked STALE."),
         inputSchema=dict(type="object", required=["action"], properties=dict(
             action=dict(type="string", enum=["find", "add", "claim"]), query=S, topic=S, fact=S, evidence=S, agent=S))),
]


def call(store: Store, name: str, a: dict) -> str:
    if name == "og_kb":
        args = [a.get("query", "")] if a["action"] == "find" else ([a.get("topic", "")] + ([a.get("fact", "")] if a["action"] == "add" else []))
        return og.op_kb(store, a["action"], args, a.get("evidence", ""), a.get("agent", ""))
    if name == "og_read":
        return og.op_read(store, a["path"], a.get("query", ""), a.get("complexity", "lookup"), a.get("budget", 0), a.get("role", "all"))
    if name == "og_index":
        return og.op_index(store, a["path"], a.get("query", ""), a.get("role", "all"))
    if name == "og_get":
        return og.op_get(store, a["ref"], a.get("depth", 3), a.get("level", "full"), a.get("role", "all"), "",
                         a.get("query", ""), a.get("budget", 0))
    if name == "og_search":
        return og.op_search(store, a["query"], a.get("roots"), a.get("k", 5), a.get("role", "all"))
    raise ValueError(f"unknown tool {name}")


def main() -> None:
    store = Store()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid, method = msg.get("id"), msg.get("method", "")
        if mid is None:
            continue                                  # notifications
        try:
            if method == "initialize":
                res = dict(protocolVersion=msg.get("params", {}).get("protocolVersion", "2024-11-05"),
                           capabilities=dict(tools={}), serverInfo=dict(name="og", version="1.0.0"))
            elif method == "tools/list":
                res = dict(tools=TOOLS)
            elif method == "tools/call":
                p = msg["params"]
                try:
                    text, err = call(store, p["name"], p.get("arguments") or {}), False
                except Exception as e:  # tool errors are results, not protocol errors
                    text, err = f"og error: {e}", True
                res = dict(content=[dict(type="text", text=text)], isError=err)
            elif method == "ping":
                res = {}
            else:
                out.write(json.dumps(dict(jsonrpc="2.0", id=mid, error=dict(code=-32601, message=method))) + "\n")
                out.flush()
                continue
            out.write(json.dumps(dict(jsonrpc="2.0", id=mid, result=res)) + "\n")
        except Exception:
            out.write(json.dumps(dict(jsonrpc="2.0", id=mid, error=dict(code=-32603, message=traceback.format_exc()[-500:]))) + "\n")
        out.flush()


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    main()
