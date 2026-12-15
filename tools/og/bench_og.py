"""Offline benchmark (no model calls): tokens delivered and evidence recall per question.

  python bench_og.py questions.json        hand-written key: [{file, q, answers:[...]}]
  python bench_og.py --auto [N]            auto questions from code spans in large local docs (lexically biased)

Conditions: whole file | og auto (lookup) | og auto (task) | bm25 top-3 nodes (ablation: no pins,
no prerequisites, no fallback). Recall = every answer string occurs in the delivered text.
"""
from __future__ import annotations

import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import og_engine as E  # noqa: E402
from og_format import est_tokens  # noqa: E402
from og_store import Store  # noqa: E402


def bm25_top3(doc, q: str) -> str:
    nodes = E.visible(doc)
    bm = E.BM25([n.markdown() for n in nodes])
    return "\n".join(nodes[i].markdown() for i, _ in bm.rank(E.query_terms(q))[:3])


def run(questions: list[dict]) -> dict:
    st = Store()
    rows = []
    for qd in questions:
        t0 = time.perf_counter()
        doc = st.load(qd["file"])
        load_ms = (time.perf_counter() - t0) * 1000
        whole = "\n".join(n.markdown() for n in E.visible(doc))
        T = est_tokens(whole)
        res = {}
        for name, fn in [
            ("whole", lambda: (whole, "full")),
            ("og_lookup", lambda: (lambda r: (r.text, r.mode))(E.auto_read(doc, qd["q"], "lookup", delivered=set()))),
            ("og_task", lambda: (lambda r: (r.text, r.mode))(E.auto_read(doc, qd["q"], "task", delivered=set()))),
            ("bm25_top3", lambda: (bm25_top3(doc, qd["q"]), "nodes")),
        ]:
            t1 = time.perf_counter()
            text, mode = fn()
            ms = (time.perf_counter() - t1) * 1000
            hit = all(a in text for a in qd["answers"])
            res[name] = dict(tokens=est_tokens(text), share=est_tokens(text) / T, recall=hit, mode=mode, ms=ms)
        rows.append(dict(id=qd.get("id", ""), type=qd.get("type", "single"), T=T, load_ms=load_ms, **res))
    return summarize(rows)


def summarize(rows: list[dict]) -> dict:
    out = {"n": len(rows), "mean_file_tokens": round(statistics.mean(r["T"] for r in rows))}
    for c in ("whole", "og_lookup", "og_task", "bm25_top3"):
        sub = [r[c] for r in rows]
        out[c] = dict(recall=round(100 * sum(s["recall"] for s in sub) / len(sub), 1),
                      mean_share=round(100 * statistics.mean(s["share"] for s in sub), 1),
                      tokens=sum(s["tokens"] for s in sub),
                      full_fallbacks=sum(s["mode"] == "full" for s in sub),
                      ms_p50=round(statistics.median(s["ms"] for s in sub), 2))
    for t in sorted({r["type"] for r in rows}):
        sub = [r for r in rows if r["type"] == t]
        out[f"og_lookup_recall_{t}"] = round(100 * sum(r["og_lookup"]["recall"] for r in sub) / len(sub), 1)
        out[f"og_task_recall_{t}"] = round(100 * sum(r["og_task"]["recall"] for r in sub) / len(sub), 1)
    out["misses_og_task"] = [r["id"] for r in rows if not r["og_task"]["recall"]]
    out["misses_og_lookup"] = [r["id"] for r in rows if not r["og_lookup"]["recall"]]
    return out


def auto_questions(n: int, seed: int = 1) -> list[dict]:
    rng = random.Random(seed)
    home = Path.home() / ".claude"
    files = [p for p in list((home / "skills").rglob("*.md")) + list((home / "plugins/marketplaces/ecc/docs").glob("*.md"))
             + [home / "plugins/marketplaces/ecc/README.md"]
             if ".trash" not in p.parts and 4800 < p.stat().st_size < 400_000]
    st, qs = Store(), []
    for f in sorted(files):
        doc = st.load(f)
        cands = []
        for node in doc.nodes:
            for line in node.markdown().split("\n"):
                for span in re.findall(r"`([^`]{3,40})`", line):
                    rest = re.sub(r"`[^`]*`|[*_#>|\[\]()]", " ", line.replace(f"`{span}`", " "))
                    if len(E.query_terms(rest)) >= 5:
                        cands.append(dict(id=f"{f.stem}:{node.id}", file=str(f), q=rest.strip()[:200], answers=[span], type="auto"))
        qs += rng.sample(cands, min(2, len(cands)))
    rng.shuffle(qs)
    return qs[:n]


if __name__ == "__main__":
    if sys.argv[1:2] == ["--auto"]:
        qs = auto_questions(int(sys.argv[2]) if len(sys.argv) > 2 else 200)
    else:
        qs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(run(qs), indent=1))
