"""ObjectGraph engine: role views, BM25, dependency resolver, rendering levels, budgets, passages,
the whole-vs-selective read policy and the automatic mode chooser with full-context fallback.

Paper references (arXiv:2604.27820): Alg. 1 / Thm 1 (resolver), Prop. 1 (role views), eq. 1 (BM25),
3.4 (sessions), 3.5 (hinted index), 7.3 (budget), 7.4 (passages), 7.5 / eq. 5 (whole or partial), 8.1.
"""
from __future__ import annotations

import math
import re
from collections import Counter, deque
from dataclasses import dataclass, field

from og_format import STOPWORDS, Doc, Node, est_tokens, terms

K1, B = 1.2, 0.75
DEFAULT_DEPTH = 3
WHOLE_FILE_TOKENS = 1920       # paper 8.1: load shorter files whole
READ_THETA = 0.6               # predicted share above which the whole file is cheaper/safer
COVERAGE_MIN = 0.8             # share of query terms (present in the doc) that the delivery must contain
HINTS = 3
PASSAGE_TRY_TOKENS = 6400
SPLIT_BLOCK_TOKENS = 480       # lists/procedures/tables above this are cut into items/rows for passages      # above this, a dominant-node file is cut into passages instead of read whole
COMPLEXITY = {                 # adaptive budgets: k nodes, passages per node, budget share of file, floor
    "lookup": dict(k=3, passages=3, share=0.35, floor=1440),
    "task": dict(k=5, passages=0, share=0.6, floor=3200),
    "deep": dict(k=0, passages=0, share=1.0, floor=0),      # deep => whole file
}


# --------------------------------------------------------------------------- views and lexical scoring

def visible(doc: Doc, role: str = "all") -> list[Node]:
    """Prop. 1: a role sees scope=all plus nodes whose scope names its role."""
    return [n for n in doc.nodes if n.scope == "all" or n.scope == role or role == "*"]


def query_terms(q: str) -> list[str]:
    return [t for t in terms(q) if t not in STOPWORDS and len(t) > 1]


class BM25:
    def __init__(self, texts: list[str]):
        self.docs = [Counter(terms(t)) for t in texts]
        self.lens = [sum(c.values()) for c in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        self.df = Counter(t for c in self.docs for t in c)
        self.N = len(self.docs)

    def idf(self, t: str) -> float:
        return math.log(1 + (self.N - self.df[t] + 0.5) / (self.df[t] + 0.5))

    def score(self, q: list[str], i: int) -> float:
        c, s = self.docs[i], 0.0
        for t in q:
            tf = c.get(t, 0)
            if tf:
                s += self.idf(t) * tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lens[i] / (self.avg or 1)))
        return s

    def rank(self, q: list[str]) -> list[tuple[int, float]]:
        scored = [(i, self.score(q, i)) for i in range(self.N)]
        return sorted([x for x in scored if x[1] > 0], key=lambda x: -x[1])


# --------------------------------------------------------------------------- resolver (Algorithm 1)

def resolve(doc: Doc, ids: list[str], role: str = "all", depth: int = DEFAULT_DEPTH) -> tuple[list[Node], list[str], dict[str, int]]:
    """Depth-bounded dependency closure in prerequisite order. Returns (sequence, missing, distance)."""
    view = {n.id: n for n in visible(doc, role)}
    arcs = {nid: [w for w in n.requires if w in view] for nid, n in view.items()}
    roots, missing, dist, queue = [], [], {}, deque()
    for i in ids:
        if i not in view:
            missing.append(i)
        elif i not in dist:
            dist[i] = 0
            roots.append(i)
            queue.append(i)
    while queue:                                   # closure (BFS) first: Remark 1
        u = queue.popleft()
        if dist[u] < depth:
            for w in arcs[u]:
                if w not in dist:
                    dist[w] = dist[u] + 1
                    queue.append(w)
    seq, seen = [], set()

    def visit(u: str) -> None:                     # order (DFS post-order) inside the closure
        if u in seen:
            return
        seen.add(u)
        for w in arcs[u]:
            if w in dist:
                visit(w)
        seq.append(u)

    import sys
    sys.setrecursionlimit(max(1000, len(view) * 2 + 100))
    for r in roots:
        visit(r)
    return [view[i] for i in seq], missing, dist


# --------------------------------------------------------------------------- rendering

def _breadcrumb(doc: Doc, node: Node) -> str:
    parents = {c: n for n in doc.nodes for c in n.contains}
    chain, cur = [], parents.get(node.id)
    while cur is not None and len(chain) < 4:
        chain.append(cur.title)
        cur = parents.get(cur.id)
    return " > ".join(reversed(chain))


def _passages(node: Node) -> list[tuple[str, str]]:
    """Split a node into (kind, text) passages for passage-level delivery (paper 7.4).
    Paragraphs split on blank lines. Long lists/procedures split into top-level items; long tables into
    rows (header kept). Short lists, procedures, tables and all code stay atomic. Text is never altered."""
    out = []
    for b in node.content_blocks():
        if b.tag in ("full", "yaml"):
            out += [(b.tag, para) for para in re.split(r"\n\s*\n", b.text) if para.strip()]
        elif b.tag in ("list", "steps") and est_tokens(b.text) > SPLIT_BLOCK_TOKENS:
            item: list[str] = []
            for line in b.text.split("\n"):
                if re.match(r"^ {0,3}([-*+]|\d{1,9}[.)])(\s|$)", line) and item:
                    out.append(("item", "\n".join(item)))
                    item = []
                item.append(line)
            if item:
                out.append(("item", "\n".join(item)))
        elif b.tag == "table" and est_tokens(b.text) > SPLIT_BLOCK_TOKENS:
            rows = b.text.split("\n")
            out.append(("thead", "\n".join(rows[:2])))
            out += [("row", r) for r in rows[2:] if r.strip()]
        elif b.text.strip():
            out.append((b.tag, b.text))
    return out


def render(doc: Doc, node: Node, level: str, q: list[str] | None = None, passages: int = 3,
           ref_prefix: str = "") -> str:
    """level: full | passage | dense | stub. Every rendering keeps ::warning text (Prop. 6)."""
    head = f"[{ref_prefix}#{node.id}]"
    crumb = _breadcrumb(doc, node)
    if crumb:
        head += f" ({crumb})"
    if level == "stub":
        return f"{head} already delivered in this session; request it by id to get it again."
    warnings = [b.text for b in node.blocks if b.tag == "warning"]
    if level == "dense":
        body = f"dense: {node.dense}"
        return "\n".join([head, body] + warnings)
    if level == "passage" and q:
        ps = _passages(node)
        keep_always = {i for i, (k, t) in enumerate(ps)
                       if k in ("warning", "thead") or (k == "steps" and est_tokens(t) <= SPLIT_BLOCK_TOKENS)}
        heading_idx = {i for i, (k, _) in enumerate(ps) if k == "heading"}
        if len(ps) > passages + len(keep_always) + len(heading_idx):
            bm = BM25([t for _, t in ps])
            ranked = [i for i, _ in bm.rank(q)][:passages]
            if ranked:                               # a node with no matching passage is returned whole
                keep = sorted(set(ranked) | keep_always | heading_idx)
                parts, last = [head], -1
                for i in keep:
                    if i - last > 1:
                        parts.append(f"[... {i - last - 1} passage(s) omitted]")
                    parts.append(ps[i][1])
                    last = i
                if last < len(ps) - 1:
                    parts.append(f"[... {len(ps) - 1 - last} passage(s) omitted; og get {ref_prefix}#{node.id} for all]")
                return "\n".join(parts)
    return head + "\n" + node.markdown().strip("\n")


def index_text(doc: Doc, role: str = "all", q: str = "", form: str = "compact") -> str:
    """Pass 1. compact: id | keywords (drops keywords repeating id words). hinted: marks top-h by BM25."""
    nodes = visible(doc, role)
    hinted: set[str] = set()
    if q and form == "hinted":
        bm = BM25([n.markdown() for n in nodes])
        hinted = {nodes[i].id for i, _ in bm.rank(query_terms(q))[:HINTS]}
    start, line = {}, 1
    for n in nodes:      # line of each node in the role's view = source line when no node is scoped (Prop. 1 safe)
        start[n.id] = line
        line += n.markdown().count("\n") + 1 if n.content_blocks() else 0
    rows = []
    for n in nodes:
        if not n.markdown().strip():
            continue                                   # blank-only nodes exist for exact round trip only
        if form == "plain":
            kws = n.keywords
        else:
            idw = set(n.id.split("-"))
            kws = [k for k in n.keywords if k not in idw]
        flag = "!" if "pin" in n.flags else ""
        mark = "*" if n.id in hinted else ""
        rows.append(f"{mark}{n.id}{flag} | L{start[n.id]} | {est_tokens(n.markdown())}t | {', '.join(kws)}")
    title = doc.meta.get("title", "")
    return f"# index: {title} ({len(nodes)} nodes, {sum(est_tokens(n.markdown()) for n in nodes)}t; ! = pinned, * = matches query, L = source line)\n" + "\n".join(rows)


# --------------------------------------------------------------------------- budgets (Prop. 6)

@dataclass
class Plan:
    seq: list[Node]
    levels: dict[str, str]
    requested: set[str]
    dist: dict[str, int]
    q: list[str] = field(default_factory=list)


def _render_plan(doc: Doc, plan: Plan, passages: int, ref_prefix: str) -> str:
    return "\n\n".join(render(doc, n, plan.levels[n.id], plan.q, passages, ref_prefix) for n in plan.seq)


def fit_budget(doc: Doc, plan: Plan, budget: int, passages: int = 3, ref_prefix: str = "") -> tuple[str, bool]:
    """Shorten nodes in a fixed order until the result fits. Never removes a node. Returns (text, exceeded)."""
    text = _render_plan(doc, plan, passages, ref_prefix)
    if not budget or est_tokens(text) <= budget:
        return text, False
    deps = sorted([n for n in plan.seq if n.id not in plan.requested and plan.levels[n.id] in ("full", "passage")],
                  key=lambda n: -plan.dist.get(n.id, 99))
    reqs = [n for n in reversed(plan.seq) if n.id in plan.requested]
    steps: list[tuple[str, str]] = [(n.id, "dense") for n in deps]
    for n in reqs:
        if plan.q:
            steps.append((n.id, "passage"))
        steps.append((n.id, "dense"))
    for nid, lvl in steps:
        if lvl == "passage" and plan.levels[nid] != "full":
            continue
        plan.levels[nid] = lvl
        text = _render_plan(doc, plan, passages, ref_prefix)
        if est_tokens(text) <= budget:
            return text, False
    return text, True


# --------------------------------------------------------------------------- read policy and auto mode

def routing_tail(doc: Doc, nodes: list[Node], sent: set[str], ranked: list[tuple[int, float]], T: int,
                 ref_prefix: str) -> str:
    """Semantic safety net for lexical misses: list the nodes NOT delivered (id, line, size, keywords) so the
    model, which understands paraphrase, can pick the right one with og get. Costs <= ~8% of the file."""
    order = [nodes[i] for i, _ in ranked] + [n for n in nodes]
    seen, rows = set(), []
    for n in order:
        if n.id in sent or n.id in seen or not n.markdown().strip():
            continue
        seen.add(n.id)
        rows.append(f"{n.id} | {est_tokens(n.markdown())}t | {n.title[:50]} | {', '.join(n.keywords[:4])}")
    out, used = [], 0
    for r in rows:
        if used + est_tokens(r) > max(192, int(T * 0.06)):
            out.append(f"... {len(rows) - len(out)} more: og index {ref_prefix}")
            break
        out.append(r)
        used += est_tokens(r)
    return ("\n\n# not delivered (answer missing? pick by meaning, then: og get <file>#id):\n" + "\n".join(out)) if out else ""


def predicted_share(doc: Doc, k: int, role: str = "all") -> float:
    """Eq. 5: rho = min(1, (c_n + k * eta * S) / T), eta = sum of squared node shares."""
    nodes = visible(doc, role)
    sizes = [est_tokens(n.markdown()) for n in nodes]
    S = sum(sizes) or 1
    eta = sum((s / S) ** 2 for s in sizes)
    c_n = est_tokens(index_text(doc, role))
    return min(1.0, (c_n + k * eta * S) / S)


def coverage(text: str, q: list[str], doc_terms: set[str]) -> float:
    """Share of the query terms that occur in the document and also occur in the delivered text."""
    want = {t for t in q if t in doc_terms}
    if not want:
        return 1.0
    got = set(terms(text))
    return len(want & got) / len(want)


@dataclass
class ReadResult:
    mode: str                      # full | selective | passage
    text: str
    reason: str
    tokens: int
    file_tokens: int
    nodes: list[str] = field(default_factory=list)

    def header(self) -> str:
        pct = 100 * self.tokens // max(1, self.file_tokens)
        tip = "" if self.mode == "full" else " | answer missing? og index <file> -q, og get <file>#id, or -c deep"
        return f"<!-- og: mode={self.mode} {self.tokens}t of {self.file_tokens}t ({pct}%) | {self.reason}{tip} -->"


def auto_read(doc: Doc, query: str = "", complexity: str = "lookup", role: str = "all",
              budget: int = 0, delivered: set[str] | None = None, ref_prefix: str = "",
              ids: list[str] | None = None) -> ReadResult:
    """Choose whole file, selective nodes or passages. Fall back to the whole file when selection risks accuracy."""
    cfg = COMPLEXITY.get(complexity, COMPLEXITY["lookup"])
    nodes = visible(doc, role)
    full_text = "\n".join(n.markdown() for n in nodes)
    T = est_tokens(full_text)
    q = query_terms(query)

    def whole(reason: str) -> ReadResult:
        return ReadResult("full", full_text, reason, T, T, [n.id for n in nodes])

    if complexity == "deep":
        return whole("complexity=deep needs everything")
    if not q and not ids:
        return whole("no query: cannot select safely")
    if T < WHOLE_FILE_TOKENS:
        return whole(f"file < {WHOLE_FILE_TOKENS}t: index + nodes would cost about as much")
    k = cfg["k"]
    rho = predicted_share(doc, k, role)
    passage_first = False
    if rho >= READ_THETA and not ids:
        if T < PASSAGE_TRY_TOKENS:
            return whole(f"predicted share {rho:.2f} >= {READ_THETA}: one dominant node")
        passage_first = True                    # big file, one dominant node: select passages inside it

    bm = BM25([n.markdown() for n in nodes])
    ranked = bm.rank(q)
    if not ranked and not ids:
        return whole("no node matches the query terms")
    doc_terms = set(bm.df)
    pinned = [n.id for n in nodes if "pin" in n.flags]
    chosen = list(ids or [])
    budget = budget or max(cfg["floor"], int(T * cfg["share"]))
    delivered = delivered if delivered is not None else set()

    attempts = [(k, 3), (k + 3, 6)] if passage_first else ([(k, cfg["passages"] or 3)] if ids else [(k, cfg["passages"] or 3), (k + 3, cfg["passages"] or 3)])
    for attempt_k, n_pass in attempts:
        sel = chosen + [nodes[i].id for i, _ in ranked[:attempt_k] if nodes[i].id not in chosen]
        seq, _missing, dist = resolve(doc, sel + [p for p in pinned if p not in sel], role)
        levels = {}
        for n in seq:
            if n.id in delivered and n.id not in sel:
                levels[n.id] = "stub"            # 3.4: dedup dependencies/pins already sent
            else:
                levels[n.id] = "passage" if (passage_first and n.id in sel) else "full"   # budget shortens further
        plan = Plan(seq, levels, set(sel), dist, q)
        text, exceeded = fit_budget(doc, plan, budget, n_pass, ref_prefix)
        cov = coverage(text, q, doc_terms)
        if cov >= COVERAGE_MIN or ids:
            mode = "passage" if any(v == "passage" for v in plan.levels.values()) else "selective"
            tok = est_tokens(text)
            if tok >= T * 0.9:
                return whole("selection would cost >= 90% of the file")
            note = f"{len(seq)} nodes, coverage {cov:.2f}" + (", budget exceeded" if exceeded else "")
            if T >= PASSAGE_TRY_TOKENS:
                text += routing_tail(doc, nodes, {n.id for n in seq}, ranked, T, ref_prefix)
            return ReadResult(mode, text, note, est_tokens(text), T, [n.id for n in seq])
    return whole(f"query-term coverage {cov:.2f} < {COVERAGE_MIN}: evidence likely spread; full file is safer")


# --------------------------------------------------------------------------- line-window lookup (batch ask)

ASK_WINDOW_LINES = 4            # lines per candidate window (step = half of it)
ASK_HITS = 6                    # windows returned per question


def line_hits(doc: Doc, query: str, role: str = "all", hits: int = ASK_HITS,
              window: int = ASK_WINDOW_LINES) -> list[tuple[int, str, list[str]]]:
    """Rank small line windows of the role view by BM25: (first line no., heading, lines).
    Cheaper than node delivery for factual lookups; line numbers match the file when role=all."""
    lines = "\n".join(n.markdown() for n in visible(doc, role)).split("\n")
    heads, cur = [], ""
    for ln in lines:
        if ln.startswith("#"):
            cur = ln.lstrip("#").strip()
        heads.append(cur)
    step = max(1, window // 2)
    starts = [s for s in range(0, max(1, len(lines) - window + 1), step) if any(x.strip() for x in lines[s:s + window])]
    q = query_terms(query)
    if not q or not starts:
        return []
    bm = BM25(["\n".join(lines[s:s + window]) for s in starts])
    picked: list[int] = []
    for i, score in bm.rank(q):
        s = starts[i]
        if score <= 0 or any(abs(s - p) < window for p in picked):
            continue
        picked.append(s)
        if len(picked) >= hits:
            break
    return [(s + 1, heads[s], lines[s:s + window]) for s in picked]


def hits_text(hits: list[tuple[int, str, list[str]]], max_line_chars: int = 400) -> str:
    out = []
    for first, head, ls in hits:
        out.append(f"@L{first} [{head[:60]}]")
        out += [f"{first + j}: {l[:max_line_chars]}" for j, l in enumerate(ls) if l.strip()]
    return "\n".join(out)
