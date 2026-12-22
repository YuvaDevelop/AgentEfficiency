"""Render the README benchmark charts as static SVG (light + dark) from the evidence JSON. Stdlib only.

Usage: python bench/make_charts.py            -> writes docs/charts/*.svg
Palette: categorical slots 1-2 (blue, orange) of the validated reference palette; text in ink, never series color.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
EV = HERE / "evidence"
OUT = HERE.parent / "docs" / "charts"

THEMES = {
    "light": dict(surface="#ffffff", ink="#191919", ink2="#666666", grid="#e7e7e7", axis="#c2c2c2",
                  s1="#257de0", s2="#f47230"),
    "dark": dict(surface="#191919", ink="#efefef", ink2="#9c9c9c", grid="#303030", axis="#474747",
                 s1="#338ced", s2="#e76624"),
}
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
W, PAD_L, PAD_R = 760, 190, 90


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def bar(x: float, y: float, w: float, h: float, fill: str, r: float = 4) -> str:
    """Bar anchored at the baseline (left); only the data end (right) is rounded."""
    r = min(r, w, h / 2)
    if w <= 0:
        return ""
    return (f'<path d="M{x:.1f},{y:.1f} H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} '
            f'V{y + h - r:.1f} Q{x + w:.1f},{y + h:.1f} {x + w - r:.1f},{y + h:.1f} H{x:.1f} Z" fill="{fill}"/>')


def frame(t: dict, title: str, sub: str, height: int, body: str, legend: list[tuple[str, str]] | None) -> str:
    leg = ""
    if legend:
        lx = PAD_L
        for name, color in legend:
            leg += (f'<rect x="{lx}" y="62" width="12" height="12" rx="3" fill="{color}"/>'
                    f'<text x="{lx + 18}" y="72.5" font-size="13" fill="{t["ink2"]}">{esc(name)}</text>')
            lx += 30 + 7.4 * len(name)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" '
            f'font-family="{FONT}" role="img" aria-label="{esc(title)}">'
            f'<rect width="{W}" height="{height}" rx="12" fill="{t["surface"]}"/>'
            f'<text x="24" y="32" font-size="18" font-weight="600" fill="{t["ink"]}">{esc(title)}</text>'
            f'<text x="24" y="52" font-size="13" fill="{t["ink2"]}">{esc(sub)}</text>{leg}{body}</svg>')


def axis(t: dict, top: float, bottom: float, vmax: float, ticks: list[float], fmt) -> str:
    span = W - PAD_L - PAD_R
    out = ""
    for v in ticks:
        x = PAD_L + span * v / vmax
        out += (f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="{t["grid"]}" stroke-width="1"/>'
                f'<text x="{x:.1f}" y="{bottom + 16}" font-size="11" text-anchor="middle" fill="{t["ink2"]}">{fmt(v)}</text>')
    return out + f'<line x1="{PAD_L}" y1="{top}" x2="{PAD_L}" y2="{bottom}" stroke="{t["axis"]}" stroke-width="1"/>'


def grouped(t: dict, title: str, sub: str, cats: list[str], a: list[float], b: list[float],
            names: tuple[str, str], vmax: float, ticks: list[float], fmt, label) -> str:
    """Two series per category: baseline (s2) above optimized (s1), 2px gap, value labels in ink."""
    bh, gap, group_gap, top = 16, 2, 22, 92
    span = W - PAD_L - PAD_R
    y, body = top, ""
    for c, va, vb in zip(cats, a, b):
        body += f'<text x="{PAD_L - 12}" y="{y + bh + 5}" font-size="13" text-anchor="end" fill="{t["ink"]}">{esc(c)}</text>'
        for i, (v, col) in enumerate(((va, t["s2"]), (vb, t["s1"]))):
            yy = y + i * (bh + gap)
            w = span * v / vmax
            body += bar(PAD_L, yy, w, bh, col)
            body += f'<text x="{PAD_L + w + 6:.1f}" y="{yy + 12.5}" font-size="12" fill="{t["ink"]}">{esc(label(v, i, va))}</text>'
        y += 2 * bh + gap + group_gap
    bottom = y - group_gap + 6
    return frame(t, title, sub, int(bottom + 34), axis(t, top - 6, bottom, vmax, ticks, fmt) + body,
                 [(names[0], t["s2"]), (names[1], t["s1"])])


def single(t: dict, title: str, sub: str, cats: list[str], vals: list[float], vmax: float, ticks: list[float],
           fmt, label, top: int = 76) -> str:
    bh, step = 22, 34
    span = W - PAD_L - PAD_R
    body = ""
    for k, (c, v) in enumerate(zip(cats, vals)):
        y = top + k * step
        w = span * v / vmax
        body += f'<text x="{PAD_L - 12}" y="{y + 15.5}" font-size="13" text-anchor="end" fill="{t["ink"]}">{esc(c)}</text>'
        body += bar(PAD_L, y, w, bh, t["s1"])
        txt = esc(label(k, v))
        if PAD_L + w + 7 * len(txt) > W - 8:          # long label would clip: put it inside the fill, white ink
            body += f'<text x="{PAD_L + w - 8:.1f}" y="{y + 15.5}" font-size="12.5" text-anchor="end" fill="#ffffff">{txt}</text>'
        else:
            body += f'<text x="{PAD_L + w + 6:.1f}" y="{y + 15.5}" font-size="12.5" fill="{t["ink"]}">{txt}</text>'
    bottom = top + len(cats) * step - step + bh + 8
    return frame(t, title, sub, int(bottom + 34), axis(t, top - 6, bottom, vmax, ticks, fmt) + body, None)


def load(name: str) -> list[dict]:
    return json.loads((EV / name).read_text(encoding="utf-8"))


def totals(rows: list[dict]) -> dict:
    agg: dict = {}
    for r in rows:
        a = agg.setdefault(r["cond"], dict(ite=0.0, raw=0.0, wall=0.0, out=0.0))
        a["ite"] += r["ite"]
        a["raw"] += r["input"] + r["cache_write"] + r["cache_read"] + r["output"]
        a["wall"] += r["wall_s"]
        a["out"] += r["output"]
    return agg


def charts() -> dict[str, callable]:
    r1, r2, r3, r4 = (load(f"report_r{i}.json") for i in (1, 2, 3, 4))       # rounds A, B, C, D
    mean = lambda k, c: statistics.mean(r["ite"] for r in r4 if r["task"] == k and r["cond"] == c) / 1000
    tasks = [("debug", "Debug (root cause)"), ("feature", "Feature (6 hidden tests)"),
             ("research", "Doc research (8 Qs)"), ("multi", "Multi-agent (3 workers)")]
    base = [mean(k, "base") for k, _ in tasks]
    opt = [mean(k, "opt") for k, _ in tasks]
    t4 = totals(r4)
    pct = lambda k: 100 * (1 - t4["opt"][k] / t4["base"][k])
    deltas = [("Raw tokens", pct("raw")), ("Cost (cache-weighted)", pct("ite")),
              ("Output tokens", pct("out"))]
    rounds = [("A: og + rtk + briefs", totals(r1)), ("B: + ae-worker, fixes", totals(r2)), ("C: research + og ask", totals(r3)),
              ("D: full system, 3 runs", t4)]
    rcut = [100 * (1 - t["opt"]["ite"] / t["base"]["ite"]) for _, t in rounds]
    look = [("Whole file", 100.0, "20/20"), ("og read -q", 31.3, "16/20"), ("og ask (n=6)", 3.4, "13/20")]
    return {
        "per-task": lambda t: grouped(
            t, "Cost per task: baseline vs AgentEfficiency",
            "Thousand input-token equivalents, mean of 3 runs (lower is better). Same model, all hidden tests passed.",
            [c for _, c in tasks], base, opt, ("Baseline (general-purpose agent, plain prompt)", "AgentEfficiency"),
            300, [0, 50, 100, 150, 200, 250, 300], lambda v: f"{v:.0f}K",
            lambda v, i, va: f"{v:.1f}K" if i == 0 else f"{v:.1f}K  (-{100 * (1 - v / va):.0f}%)"),
        "savings": lambda t: single(
            t, "What the full system saves", "Reduction vs baseline: 4 tasks, 3 runs each, round D (higher is better)",
            [d for d, _ in deltas], [v for _, v in deltas], 80, [0, 20, 40, 60, 80], lambda v: f"{v:.0f}%",
            lambda k, v: f"-{v:.1f}%"),
        "fixed-prompt": lambda t: single(
            t, "Fixed cost of spawning one sub-agent", "Tokens written to cache before the agent does any work",
            ["general-purpose agent", "ae-worker agent"], [60.0, 19.5], 70, [0, 10, 20, 30, 40, 50, 60, 70],
            lambda v: f"{v:.0f}K", lambda k, v: f"{v:.1f}K tokens" + ("  (-68%)" if k else "")),
        "rounds": lambda t: single(
            t, "How the savings were found", "Cost reduction vs baseline per benchmark round (higher is better)",
            [n for n, _ in rounds], rcut, 60, [0, 10, 20, 30, 40, 50, 60], lambda v: f"{v:.0f}%",
            lambda k, v: f"-{v:.1f}%"),
        "lookup": lambda t: single(
            t, "Doc lookup: share of file tokens delivered", "20 paraphrased questions over 4 real docs (7-29K tokens); label = answers found",
            [n for n, _, _ in look], [v for _, v, _ in look], 100, [0, 25, 50, 75, 100], lambda v: f"{v:.0f}%",
            lambda k, v: f"{v:.1f}% of tokens, {look[k][2]} answers"),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in charts().items():
        for mode, t in THEMES.items():
            (OUT / f"{name}-{mode}.svg").write_text(fn(t), encoding="utf-8")
    print(f"wrote {len(list(OUT.glob('*.svg')))} SVGs to {OUT}")


if __name__ == "__main__":
    main()
