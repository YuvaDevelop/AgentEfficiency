"""ae-bench runner: fresh workspace per run, grading with hidden tests, usage report from transcripts.

  python run.py new <run_name>                  -> runs/<run_name>/workspace (prints path)
  python run.py grade <run_name>                -> JSON: visible + hidden debug/feature pass counts
  python run.py report results.json             -> table of usage (ae_usage) + grades per condition
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.home() / ".claude" / "tools" / "og"))


def new(name: str) -> Path:
    import build_fixture
    d = HERE / "runs" / name
    if d.exists():
        shutil.rmtree(d)
    build_fixture.build(d)
    return d / "workspace"


def _pytest(ws: Path, target: str) -> dict:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-o", "addopts=", "-p", "no:cacheprovider", target, "--rootdir", str(ws)],
                       cwd=ws, capture_output=True, text=True, timeout=300)
    import re
    lines = [l for l in r.stdout.splitlines() if re.search(r"\d+ (passed|failed|error)", l)]
    tail = lines[-1] if lines else (r.stdout + r.stderr).strip()[-300:]
    num = lambda k: sum(int(x) for x in re.findall(rf"(\d+) {k}", tail))
    return dict(passed=num("passed"), failed=num("failed") + num("errors?"), tail=tail)


def grade(name: str) -> dict:
    d = HERE / "runs" / name
    ws = d / "workspace"
    out = {"visible": _pytest(ws, "tests")}
    for h in sorted((d / "hidden").glob("test_*.py")):
        tmp = ws / f"_grade_{h.name}"
        shutil.copy(h, tmp)
        try:
            out[h.stem.replace("test_hidden_", "")] = _pytest(ws, tmp.name)
        finally:
            tmp.unlink(missing_ok=True)
    return out


def report(path: str) -> None:
    import ae_usage
    res = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for r in res:
        u = [ae_usage.usage(ae_usage.find(a)) for a in r["agents"]]
        tot = {k: sum(x[k] for x in u) for k in ("turns", "tool_calls", "input", "cache_write", "cache_read", "output", "ite")}
        tot["usd"] = round(sum(x["usd"] for x in u), 4)
        tot["wall_s"] = max(x["seconds"] or 0 for x in u)
        rows.append(dict(task=r["task"], cond=r["cond"], rep=r.get("rep", 1), success=r["success"], quality=r.get("quality"), **tot))
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    cmd, arg = sys.argv[1], sys.argv[2]
    if cmd == "new":
        print(new(arg))
    elif cmd == "grade":
        print(json.dumps(grade(arg), indent=1))
    else:
        report(arg)
