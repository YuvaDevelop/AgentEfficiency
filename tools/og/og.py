"""og: ObjectGraph context runtime for agents. One API used by the CLI, the MCP server and the Read hook.

  og read FILE -q "question" [-c lookup|task|deep] [-b tokens] [-r role]   auto: whole / selective / passage
  og index FILE [-q "question"]                                           pass 1: compact (hinted) index
  og get FILE#id[,id...] [-d depth] [--level full|dense]                  resolve ids + prerequisites
  og search "question" [--root DIR ...] [-k 5]                            workspace BM25 across files
  og convert FILE... [--out DIR]                                          write .og (fidelity-checked)
  og ws [ROOT ...]                                                         incremental workspace index
  og gain                                                                  delivered vs whole-file tokens
  og kb find "query" | og kb add "topic" "fact" [-e path:line] | og kb claim "topic" --agent NAME   shared facts across agents
Session de-dup key: --session or $OG_SESSION (one per agent conversation; off by default).
"""
from __future__ import annotations

import argparse
import json
import re
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import og_engine as E  # noqa: E402
from og_format import est_tokens, serialize  # noqa: E402
from og_store import Store, norm  # noqa: E402

INLINE_MAX_TOKENS = 9600          # ~24K chars: largest whole file og prints inline
# Folders/files `og search` and `og ws` index. Override with OG_ROOTS (os.pathsep-separated) for other IDEs.
DEFAULT_ROOTS = [r for r in os.environ.get("OG_ROOTS", "").split(os.pathsep) if r] or [
    str(Path.home() / ".claude" / "skills"), str(Path.home() / ".claude" / "CLAUDE.md"), str(Path.home() / ".claude" / "rules")]


def _session(explicit: str = "") -> str:
    # Only an explicit session de-dups: parallel subagents share CLAUDE_CODE_SESSION_ID but not context.
    return explicit or os.environ.get("OG_SESSION", "")


def _split_ref(ref: str) -> tuple[str, list[str]]:
    path, _, ids = ref.rpartition("#") if "#" in ref else (ref, "", "")
    return path, [i for i in ids.split(",") if i]


def op_read(store: Store, path: str, query: str = "", complexity: str = "lookup", budget: int = 0,
            role: str = "all", session: str = "") -> str:
    session = _session(session)
    doc = store.load(path)
    res = E.auto_read(doc, query, complexity, role, budget, store.delivered(session, path), ref_prefix=Path(path).name)
    if res.mode == "full" and res.tokens > INLINE_MAX_TOKENS:
        # Shell/MCP output truncates near 30K chars: never dump a big file there. Hand off to the Read tool.
        store.log(session, "read", path, "redirect", res.file_tokens, res.file_tokens, res.reason)
        return (f"<!-- og: mode=whole-file-needed ({res.file_tokens}t) | {res.reason} -->\n"
                f"Use the Read tool on {path} (whole file; the og hook allows it now), or Read with offset/limit "
                f"at the L lines below. Nodes marked * match the question.\n" + E.index_text(doc, role, query, "hinted"))
    store.mark(session, path, [i for i in res.nodes])
    store.log(session, "read", path, res.mode, res.tokens, res.file_tokens, res.reason)
    return res.header() + "\n" + res.text


ASK_LINE = re.compile(r"^\s*(?:(?P<id>\S+)\s+\[file:\s*(?P<f1>[^\]]+)\]\s*(?P<q1>.+)|(?P<f2>.+?)\s+::\s+(?P<q2>.+))$")


def parse_ask(text: str) -> list[tuple[str, str, str]]:
    """Lines 'id [file: path] question' or 'path :: question' -> (id, path, question)."""
    items = []
    for n, line in enumerate(text.splitlines(), 1):
        m = ASK_LINE.match(line)
        if not m or line.lstrip().startswith("#"):
            continue
        items.append((m["id"], m["f1"].strip(), m["q1"].strip()) if m["f1"] else (f"q{n}", m["f2"].strip(), m["q2"].strip()))
    return items


def op_ask(store: Store, spec: str, hits: int = E.ASK_HITS, role: str = "all") -> str:
    """Many factual lookups in one call: top line windows per question, with file line numbers.
    Missing answer -> og read <file> -q (nodes) or Read with offset at the @L lines."""
    items = parse_ask(spec)
    if not items:
        return "og ask: no questions (format: 'id [file: path] question' or 'path :: question')"
    out = [f"<!-- og ask: {len(items)} questions, top {hits} line windows each. Not there? og read <file> -q \"...\" -->"]
    counted: set[str] = set()
    for qid, path, q in items:
        full = 0
        try:
            doc = store.load(path)
            body = E.hits_text(E.line_hits(doc, q, role, hits)) or "(no lexical match)"
            nodes = E.visible(doc, role)
            if norm(path) not in counted:                  # one whole-file Read would have served every question on it
                counted.add(norm(path))
                full = sum(est_tokens(n.markdown()) for n in nodes)
            top = E.BM25([n.markdown() for n in nodes]).rank(E.query_terms(q))[:3]
            body += "\nnodes: " + ", ".join(f"{Path(path).name}#{nodes[i].id}" for i, _ in top) if top else ""
        except (OSError, ValueError) as e:
            body = f"(error {type(e).__name__}: {e})"
        store.log("", "ask", path, "lines", E.est_tokens(body), full, qid)
        out.append(f"## {qid} | {path}\n{body}")
    return "\n".join(out)


def op_index(store: Store, path: str, query: str = "", role: str = "all", session: str = "") -> str:
    doc = store.load(path)
    text = E.index_text(doc, role, query, "hinted" if query else "compact")
    T = sum(est_tokens(n.markdown()) for n in E.visible(doc, role))
    store.log(_session(session), "index", path, "index", est_tokens(text), T)
    return text + f"\n# next: og get {path}#<id>[,<id>]  (prerequisites added automatically)"


def op_get(store: Store, ref: str, depth: int = E.DEFAULT_DEPTH, level: str = "full", role: str = "all",
           session: str = "", query: str = "", budget: int = 0) -> str:
    path, ids = _split_ref(ref)
    session = _session(session)
    doc = store.load(path)
    for i in ids:
        store.get_node(path, i)                          # hash check on fetch
    seq, missing, dist = E.resolve(doc, ids, role, depth)
    sent = store.delivered(session, path)
    levels = {n.id: ("stub" if (n.id in sent and n.id not in ids) else level) for n in seq}
    plan = E.Plan(seq, levels, set(ids), dist, E.query_terms(query))
    text, exceeded = E.fit_budget(doc, plan, budget, 3, Path(path).name)
    if missing:
        text += f"\n[missing or not visible to role '{role}': {', '.join(missing)}]"
    store.mark(session, path, [n.id for n in seq])
    T = sum(est_tokens(n.markdown()) for n in E.visible(doc, role))
    store.log(session, "get", path, level, est_tokens(text), T, ",".join(ids))
    return text + ("\n[budget exceeded]" if exceeded else "")


def op_search(store: Store, query: str, roots: list[str] | None = None, k: int = 5, role: str = "all") -> str:
    roots = roots or DEFAULT_ROOTS
    store.index_roots(roots)
    hits = store.search(query, roots, k, role)
    if not hits:
        return "no match"
    return "\n".join(f"{h['ref']} | {h['tokens']}t | {h['score']} | {h['dense'][:120]}" for h in hits) + \
        "\n# next: og get <ref>  or  og read <file> -q \"...\""


def op_convert(store: Store, paths: list[str], out: str = "") -> str:
    lines = []
    for p in paths:
        doc = store.load(p)
        og = serialize(doc)
        target = Path(out) / (Path(p).stem + ".og") if out else store.mirror_path(p)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(og, encoding="utf-8")
        T = sum(est_tokens(n.markdown()) for n in doc.nodes)
        lines.append(f"{norm(p)} -> {norm(target)} | {len(doc.nodes)} nodes | {T}t | exact round trip")
    return "\n".join(lines)


def op_kb(store: Store, action: str, args: list[str], evidence: str = "", agent: str = "") -> str:
    agent = agent or os.environ.get("OG_AGENT", "")
    if action == "add":
        if len(args) < 2:
            raise SystemExit('usage: og kb add "<topic>" "<fact>" [-e path:line]')
        note = "" if not evidence or store._ev_sha(evidence) else " (evidence file not found: later changes will not be flagged)"
        return f"kb#{store.kb_add(args[0], args[1], evidence, agent)} saved{note}"
    if action == "claim":
        if not agent:       # a guessed id locks the same agent out (new shell) or lets two agents in (shared MCP server)
            return "not claimed: say who you are with --agent <name> (MCP: agent) or $OG_AGENT"
        ok, holder = store.kb_claim(args[0], agent)
        return f"claimed: {args[0]}" if ok else f"taken by {holder}: wait for its facts (og kb find), do not repeat"
    hits = store.kb_find(" ".join(args))
    if not hits:
        return "no shared facts"
    return "\n".join(f"kb#{h['id']} [{h['topic']}] {h['fact']}" + (f" ({h['evidence']})" if h['evidence'] else "")
                     + (" STALE: evidence changed, re-check" if h['stale'] else "") for h in hits)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="og", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-r", "--role", default="all")
    common.add_argument("-s", "--session", default="")
    r = sub.add_parser("read", parents=[common]); r.add_argument("file"); r.add_argument("-q", "--query", default="")
    r.add_argument("-c", "--complexity", default="lookup", choices=list(E.COMPLEXITY)); r.add_argument("-b", "--budget", type=int, default=0)
    q = sub.add_parser("ask", parents=[common]); q.add_argument("spec", help="questions file, or - for stdin")
    q.add_argument("-n", "--hits", type=int, default=E.ASK_HITS)
    i = sub.add_parser("index", parents=[common]); i.add_argument("file"); i.add_argument("-q", "--query", default="")
    g = sub.add_parser("get", parents=[common]); g.add_argument("ref"); g.add_argument("-d", "--depth", type=int, default=E.DEFAULT_DEPTH)
    g.add_argument("--level", default="full", choices=["full", "dense"]); g.add_argument("-q", "--query", default="")
    g.add_argument("-b", "--budget", type=int, default=0)
    s = sub.add_parser("search", parents=[common]); s.add_argument("query"); s.add_argument("--root", action="append")
    s.add_argument("-k", type=int, default=5)
    c = sub.add_parser("convert"); c.add_argument("files", nargs="+"); c.add_argument("--out", default="")
    w = sub.add_parser("ws"); w.add_argument("roots", nargs="*")
    sub.add_parser("gain")
    k = sub.add_parser("kb"); k.add_argument("action", choices=["add", "find", "claim"]); k.add_argument("args", nargs="+")
    k.add_argument("-e", "--evidence", default=""); k.add_argument("--agent", default="")
    a = ap.parse_args(argv)
    st = Store()
    if a.cmd == "read":
        out = op_read(st, a.file, a.query, a.complexity, a.budget, a.role, a.session)
    elif a.cmd == "ask":
        spec = sys.stdin.read() if a.spec == "-" else Path(a.spec).read_text(encoding="utf-8")
        out = op_ask(st, spec, a.hits, a.role)
    elif a.cmd == "index":
        out = op_index(st, a.file, a.query, a.role, a.session)
    elif a.cmd == "get":
        out = op_get(st, a.ref, a.depth, a.level, a.role, a.session, a.query, a.budget)
    elif a.cmd == "search":
        out = op_search(st, a.query, a.root, a.k, a.role)
    elif a.cmd == "convert":
        out = op_convert(st, a.files, a.out)
    elif a.cmd == "ws":
        out = json.dumps(st.index_roots(a.roots or DEFAULT_ROOTS))
    elif a.cmd == "kb":
        out = op_kb(st, a.action, a.args, a.evidence, a.agent)
    else:
        out = json.dumps(st.gain(), indent=1)
    sys.stdout.reconfigure(encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
