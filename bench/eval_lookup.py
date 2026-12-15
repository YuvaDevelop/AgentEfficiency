"""Offline recall/cost of lookup strategies on the 20-question key (evidence substring must be delivered).
Usage: python eval_lookup.py [questions.json]"""
import json, sys, re
from pathlib import Path
sys.path.insert(0, str(Path.home() / ".claude/tools/og"))
import og_engine as E
from og_format import est_tokens
from og_store import Store

def norm(s): return re.sub(r"\s+", " ", s).strip().lower()

def found(text, q):
    """Every expected answer value appears in the delivered text (case/space-insensitive, markdown stripped)."""
    t = norm(re.sub(r"[`*|]", " ", text))
    return all(norm(re.sub(r"[`*|]", " ", a)) in t for a in q["answers"])

def main():
    qs = json.load(open(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "tasks/questions20.json"))
    st = Store()
    strategies = {
        "read_lookup": lambda d, q: E.auto_read(d, q, "lookup").text,
        "ask_n4": lambda d, q: E.hits_text(E.line_hits(d, q, hits=4), 10**6),
        "ask_n6": lambda d, q: E.hits_text(E.line_hits(d, q, hits=6), 10**6),
        "ask_n8": lambda d, q: E.hits_text(E.line_hits(d, q, hits=8), 10**6),
        "ask_n6_w6": lambda d, q: E.hits_text(E.line_hits(d, q, hits=6, window=6), 10**6),
    }
    res = {k: [0, 0, []] for k in strategies}
    whole = 0
    for q in qs:
        d = st.load(q["file"]); T = est_tokens("\n".join(n.markdown() for n in d.nodes)); whole += T
        for k, f in strategies.items():
            out = f(d, q["q"]); ok = found(out, q)
            res[k][0] += ok; res[k][1] += est_tokens(out)
            if not ok: res[k][2].append(q["id"])
    print(f"whole file: 20/20 recall, {whole} tokens")
    for k, (ok, tok, miss) in res.items():
        print(f"{k:12} recall {ok}/{len(qs)}  tokens {tok:6} ({100*tok/whole:.1f}% of whole)  miss {miss}")

if __name__ == "__main__":
    main()
