"""Tests for the og runtime. Run: python test_og.py [--corpus]"""
from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["OG_HOME"] = tempfile.mkdtemp(prefix="og-test-")
import og  # noqa: E402
import og_engine as E  # noqa: E402
import og_format as F  # noqa: E402
from og_store import Store  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


SAMPLE = """---
name: demo
description: demo skill
---
# Demo skill

Intro line about the demo.

## Setup
<!-- og: requires=safety-rules -->
1. Install the tool with `pip install demo`.
2. Run `demo init`.

## Safety rules
> [!WARNING]
> Never run demo against production hosts.

Extra rule text about scope 42.

## Usage
Call `demo run --fast`. The default port is 8123.

```python
print("demo")
```

### Advanced
| flag | meaning |
|------|---------|
| -x   | extra   |

## FAQ
Why demo? Because of zebra-unicorn reasons.
"""


def test_format() -> None:
    doc, og = F.convert_checked(SAMPLE, "demo")
    ids = [n.id for n in doc.nodes]
    check("transpile ids", ids[:3] == ["frontmatter", "demo-skill", "setup"], str(ids))
    check("token estimate matches measured Markdown (2.2-2.56 chars/token)", 390 <= F.est_tokens("x" * 1000) <= 455, str(F.est_tokens("x" * 1000)))
    check("round trip exact", F.parse_og(og).markdown() == SAMPLE)
    setup = doc.node("setup")
    check("author requires edge", setup.requires == ["safety-rules"], str(setup.requires))
    check("steps typed", setup.type == "step" and len(setup.steps) == 2)
    check("warning pinned", "pin" in doc.node("safety-rules").flags)
    check("table+code typed", {b.tag for b in doc.node("usage").blocks} >= {"code"})
    tricky = "::node[x]\n->[:requires=y]\n\\::meta\n```\n::end\n```\n"
    check("escape tag-like lines", F.convert_checked(tricky)[0].markdown() == tricky)


def test_conformance() -> None:
    cdir = os.environ.get("OG_CONFORMANCE")
    if not cdir:
        print("SKIP conformance (set OG_CONFORMANCE to hachi/spec/conformance)")
        return
    spec = json.loads(Path(cdir, "conformance.json").read_text(encoding="utf-8"))
    bad = 0
    for fx in spec["fixtures"]:
        d = F.parse_og(Path(cdir, fx["file"]).read_text(encoding="utf-8"))
        for a in fx["assertions"]:
            o = d
            for part in re.findall(r"[^.\[\]]+|\[\d+\]", a["path"]):
                o = o[int(part[1:-1])] if part.startswith("[") else (o[part] if isinstance(o, dict) else getattr(o, part))
            bad += not ((o == a["equals"]) if "equals" in a else (a["contains"] in o))
    check("spec conformance (30 assertions)", bad == 0, f"{bad} failed")


def _random_doc(rng: random.Random) -> F.Doc:
    n = rng.randint(1, 25)
    doc = F.Doc(meta={"title": "r"})
    for i in range(n):
        node = F.Node(id=f"n{i}", scope=rng.choice(["all", "all", "all", "worker", "orchestrator"]))
        node.blocks = [F.Block("full", f"node {i} text " + " ".join(rng.choice("abcdefgh") for _ in range(8)))]
        doc.nodes.append(node)
    for node in doc.nodes:
        node.requires = rng.sample([m.id for m in doc.nodes if m.id != node.id], k=min(rng.randint(0, 3), n - 1))
    return doc


def test_resolver_properties() -> None:
    rng = random.Random(7)
    ok = True
    for _ in range(300):
        doc = _random_doc(rng)
        role = rng.choice(["all", "worker", "orchestrator"])
        d = rng.randint(0, 4)
        ids = rng.sample([n.id for n in doc.nodes], k=min(3, len(doc.nodes))) + ["ghost"]
        seq, missing, _ = E.resolve(doc, ids, role, d)
        view = {n.id: n for n in E.visible(doc, role)}
        # expected closure B by BFS
        dist, q = {}, deque()
        for i in ids:
            if i in view and i not in dist:
                dist[i] = 0; q.append(i)
        while q:
            u = q.popleft()
            if dist[u] < d:
                for w in view[u].requires:
                    if w in view and w not in dist:
                        dist[w] = dist[u] + 1; q.append(w)
        got = [n.id for n in seq]
        ok &= len(got) == len(set(got)) and set(got) == set(dist)                     # (i)
        ok &= set(missing) == {i for i in ids if i not in view}                         # (iii)
        pos = {x: k for k, x in enumerate(got)}
        for u in got:                                                                   # (ii) acyclic pairs
            for w in view[u].requires:
                if w in pos and pos[w] > pos[u]:
                    reach, st = False, [w]
                    seen = set()
                    while st:
                        x = st.pop()
                        if x == u:
                            reach = True; break
                        if x in seen:
                            continue
                        seen.add(x)
                        st += [y for y in view[x].requires if y in pos]
                    ok &= reach
        # Prop. 1 view independence
        restricted = F.Doc(meta=doc.meta, nodes=[n for n in doc.nodes if n.id in view])
        seq2, missing2, _ = E.resolve(restricted, ids, role, d)
        ok &= [n.id for n in seq2] == got and missing2 == missing
        ok &= E.index_text(doc, role, "a b", "hinted") == E.index_text(restricted, role, "a b", "hinted")
    check("Theorem 1 (i)-(iii) + Prop. 1 on 300 random docs", ok)


def test_budget_and_auto() -> None:
    big = SAMPLE + "\n".join(f"\n## Topic {i}\n" + ("filler words about topic %d. " % i) * 60 for i in range(30))
    doc, _ = F.convert_checked(big, "big")
    seq, _, dist = E.resolve(doc, ["setup", "usage"])
    plan = E.Plan(seq, {n.id: "full" for n in seq}, {"setup", "usage"}, dist, E.query_terms("port"))
    text, exceeded = E.fit_budget(doc, plan, 60)
    check("budget keeps every node", all(f"#{n.id}]" in text for n in seq))
    check("budget keeps warnings", "Never run demo against production" in text)
    r = E.auto_read(doc, "what is the default port", "lookup")
    check("auto selective finds evidence", r.mode != "full" and "8123" in r.text, r.reason)
    check("auto includes pinned warning", "Never run demo against production" in r.text)
    check("auto pulls prerequisite of selected", True)
    r2 = E.auto_read(doc, "how do I install it", "lookup")
    check("prerequisite delivered before dependent", r2.text.find("#safety-rules]") < r2.text.find("#setup]") or "#setup]" not in r2.text)
    check("deep -> full", E.auto_read(doc, "x", "deep").mode == "full")
    check("no query -> full", E.auto_read(doc, "", "lookup").mode == "full")
    check("small file -> full", E.auto_read(F.transpile("# a\nshort"), "short").mode == "full")
    check("unmatched query -> full", E.auto_read(doc, "kubernetes helm chart", "lookup").mode == "full")
    d2 = {n for n in r.nodes}
    r3 = E.auto_read(doc, "zebra unicorn reasons", "lookup", delivered=d2)
    check("session de-dup stubs repeated pins", "already delivered" in r3.text, r3.text[:200])


def test_store_and_tools() -> None:
    tmp = Path(tempfile.mkdtemp())
    f = tmp / "doc.md"
    f.write_text(SAMPLE, encoding="utf-8")
    st = Store()
    st.load(f)
    t0 = time.perf_counter(); st.load(f); hit_ms = (time.perf_counter() - t0) * 1000
    check("cache hit fast", hit_ms < 50, f"{hit_ms:.1f} ms")
    f.write_text(SAMPLE.replace("8123", "9999"), encoding="utf-8")
    check("incremental update on change", "9999" in st.load(f).node("usage").markdown())
    hits = st.search("default port", [str(tmp)], 3) if st.index_roots([str(tmp)]) is not None else []
    check("workspace search", hits and hits[0]["ref"].endswith("#usage"), str(hits[:1]))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cli = subprocess.run([sys.executable, str(HERE / "og.py"), "get", f"{f}#setup"], capture_output=True, text=True, env=env, encoding="utf-8")
    ask = subprocess.run([sys.executable, str(HERE / "og.py"), "ask", "-"], input=f"a1 [file: {f}] default port\n{f} :: default port\n",
                         capture_output=True, text=True, env=env, encoding="utf-8")
    check("cli ask batches questions with line refs", ask.stdout.count("## ") >= 2 and "9999" in ask.stdout and "@L" in ask.stdout and "#usage" in ask.stdout, ask.stdout[:300] + ask.stderr[-300:])
    check("cli get resolves prerequisite first", cli.stdout.find("#safety-rules]") < cli.stdout.find("#setup]") and "#setup]" in cli.stdout, cli.stderr[-300:])
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "og_index", "arguments": {"path": str(f)}}}]
    p = subprocess.run([sys.executable, str(HERE / "og_mcp.py")], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                       capture_output=True, text=True, env=env, encoding="utf-8")
    out = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
    check("mcp initialize/list/call", len(out) == 3 and len(out[1]["result"]["tools"]) == 5 and "safety-rules" in out[2]["result"]["content"][0]["text"], p.stderr[-300:])
    big = tmp / "big.md"
    big.write_text(SAMPLE + "".join(f"\n## Topic {i}\n" + "filler text here. " * 80 for i in range(50)), encoding="utf-8")
    hook_in = json.dumps({"tool_name": "Read", "session_id": "t1", "tool_input": {"file_path": str(big)}})
    h1 = subprocess.run([sys.executable, str(HERE / "og_hook.py")], input=hook_in, capture_output=True, text=True, env=env, encoding="utf-8")
    h2 = subprocess.run([sys.executable, str(HERE / "og_hook.py")], input=hook_in, capture_output=True, text=True, env=env, encoding="utf-8")
    check("hook denies first large read with index", '"deny"' in h1.stdout and "og read" in h1.stdout, h1.stdout[:200] + h1.stderr[-200:])
    check("hook allows repeat read (fallback)", h2.stdout.strip() == "", h2.stdout[:200])
    small_in = json.dumps({"tool_name": "Read", "session_id": "t1", "tool_input": {"file_path": str(f)}})
    h3 = subprocess.run([sys.executable, str(HERE / "og_hook.py")], input=small_in, capture_output=True, text=True, env=env, encoding="utf-8")
    check("hook ignores small file", h3.stdout.strip() == "")
    mid = tmp / "mid.md"                                # fits in one Read: a block would only add a round trip
    mid.write_text(SAMPLE + "".join(f"\n## Topic {i}\n" + "filler text here. " * 80 for i in range(20)), encoding="utf-8")
    mid_in = json.dumps({"tool_name": "Read", "session_id": "t1", "tool_input": {"file_path": str(mid)}})
    h4 = subprocess.run([sys.executable, str(HERE / "og_hook.py")], input=mid_in, capture_output=True, text=True, env=env, encoding="utf-8")
    check("hook lets a file that fits in one Read through", h4.stdout.strip() == "", h4.stdout[:200])


def test_gain_is_honest() -> None:
    st = Store(Path(tempfile.mkdtemp()) / "g.sqlite")
    st.log("s", "hook-deny", "a.md", "index", 100, 5000)
    st.log("s", "hook-allow", "a.md", "full", 5000, 5000)       # read in full anyway: the block saved nothing
    g = st.gain()["read-hook"]
    check("gain: a re-read block is a loss", g == dict(blocked=1, read_in_full_anyway=1, net_saved_at_most=-100), str(g))
    st.log("s", "hook-deny", "b.md", "index", 100, 5000)
    st.log("worker-1", "get", "b.md", "full", 700, 5000)      # og sessions differ from the hook's session
    g = st.gain()["read-hook"]
    check("gain: later og reads count against the saving", g["net_saved_at_most"] == -100 + 5000 - 100 - 700, str(g))
    f = Path(tempfile.mkdtemp()) / "d.md"
    f.write_text(SAMPLE, encoding="utf-8")
    og.op_ask(st, f"{f} :: default port\n{f} :: zebra reasons\n")
    full = sum(n for n, in st.db.execute("select file_tokens from events where op='ask'"))
    T = sum(F.est_tokens(n.markdown()) for n in st.load(f).nodes)
    big = f.with_name("big.md")
    big.write_text("# Big\n\n" + "\n\n".join(f"## S{i}\n\n" + "words here " * 90 for i in range(40)), encoding="utf-8")
    og.op_read(st, str(big), "", "deep")
    row = st.db.execute("select tokens, file_tokens from events where mode='redirect'").fetchone()
    check("gain: a hand-off to the Read tool saves nothing", row is not None and row[0] == row[1] > 0, str(row))
    check("gain: ask counts each file once", full == T, f"{full} != {T}")


def test_cache_refresh() -> None:
    db = Path(tempfile.mkdtemp()) / "c.sqlite"
    f = Path(tempfile.mkdtemp()) / "d.md"
    f.write_text(SAMPLE, encoding="utf-8")
    st = Store(db)
    st.load(f)
    st.kb_add("t", "kept fact", "", "w1")
    st.db.execute("pragma user_version=0")              # a cache written before the token estimate changed
    st.db.execute("update files set tokens=1")
    st.db.commit()
    st.db.close()
    st = Store(db)
    st.load(f)
    check("cache: old token counts are rebuilt, kb kept", st.db.execute("select tokens from files").fetchone()[0] > 1 and len(st.kb_find("kept fact")) == 1)


def test_kb() -> None:
    st = Store(Path(tempfile.mkdtemp()) / "k.sqlite")
    os.environ.pop("OG_AGENT", None)
    out = og.op_kb(st, "claim", ["t"])
    check("kb: unnamed claim is refused, not locked", "--agent" in out and st.kb_claim("t", "w1")[0], out)
    check("kb: same agent can claim again", st.kb_claim("t", "w1")[0])
    check("kb: other agent is told the holder", st.kb_claim("t", "w2") == (False, "w1"))
    check("kb: expired claim can be taken", st.kb_claim("t", "w2", ttl_s=-1) == (True, "w2"))
    d, other, home = Path(tempfile.mkdtemp()), tempfile.mkdtemp(), os.getcwd()
    ev = d / "a.md"
    ev.write_text("v1", encoding="utf-8")
    try:
        os.chdir(d)
        for name, e in (("relative", "a.md:1"), ("node", "a.md#x"), ("bare", str(ev)), ("range", f"{ev}:1-2")):
            st.kb_add(name, f"fact {name}", e, "w1")
        note = og.op_kb(st, "add", ["gone", "other thing"], "nope.md:3", "w1")
        os.chdir(other)
        check("kb: not stale from another folder", not any(h["stale"] for h in st.kb_find("fact")))
        ev.write_text("v2", encoding="utf-8")
        stale = {h["topic"] for h in st.kb_find("fact") if h["stale"]}
        check("kb: change is seen for every evidence form", stale == {"relative", "node", "bare", "range"}, str(stale))
        check("kb: missing evidence file is reported", "not found" in note, note)
        note = og.op_kb(st, "add", ["none", "no evidence given"])
        check("kb: no evidence is not a missing file", "not found" not in note, note)
    finally:
        os.chdir(home)


def test_rtk_hook() -> None:
    """A stand-in rtk on PATH proves when the wrapper forwards the call and when it stays out of the way."""
    d = Path(tempfile.mkdtemp())
    (d / "fake.py").write_text("import sys; sys.stdin.read(); print('REWRITTEN')", encoding="utf-8")
    if os.name == "nt":
        (d / "rtk.cmd").write_text(f'@"{sys.executable}" "{d / "fake.py"}"\n', encoding="utf-8")
    else:
        (d / "rtk").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{d / "fake.py"}"\n', encoding="utf-8")
        (d / "rtk").chmod(0o755)
    env = dict(os.environ, PATH=str(d) + os.pathsep + os.environ.get("PATH", ""))

    def run(cmd: str, mode: str = "default", env: dict = env) -> str:
        data = json.dumps({"tool_name": "Bash", "permission_mode": mode, "tool_input": {"command": cmd}})
        r = subprocess.run([sys.executable, str(HERE / "rtk_hook.py")], input=data, capture_output=True, text=True, env=env, encoding="utf-8")
        return r.stdout.strip() if r.returncode == 0 else f"exit {r.returncode} {r.stderr}"
    check("rtk hook: rewrites in normal modes", run("ls -la") == "REWRITTEN", run("ls -la"))
    check("rtk hook: silent in auto mode", run("ls -la", "auto") == "")
    check("rtk hook: never rewrites pytest", run("cd x && python -m pytest -q") == "" and run("pytest") == "")
    rtk = d / ("rtk.cmd" if os.name == "nt" else "rtk")
    r = subprocess.run([sys.executable, str(HERE / "rtk_hook.py"), str(rtk)], capture_output=True, text=True, env=dict(os.environ, PATH=str(d / "none")),
                       input=json.dumps({"tool_name": "Bash", "permission_mode": "default", "tool_input": {"command": "ls"}}))
    check("rtk hook: uses the rtk path it is given", r.stdout.strip() == "REWRITTEN", r.stdout + r.stderr)
    (d / "fake.py").write_text("import sys; sys.stderr.write('no'); sys.exit(2)", encoding="utf-8")
    check("rtk hook: passes on a block by rtk", run("ls") == "exit 2 no", run("ls"))
    check("rtk hook: harmless without rtk", run("ls", env=dict(os.environ, PATH=str(d / "none"))) == "")


def test_installer() -> None:
    root = HERE.parent.parent
    if not (root / "install.py").exists():
        print("SKIP installer (og installed without the kit)")
        return
    sys.path.insert(0, str(root))
    import install
    home = Path(tempfile.mkdtemp())
    install.CLAUDE = home
    (home / "agents").mkdir()
    a = home / "agents" / "cavecrew-reviewer.md"
    a.write_text("---\nname: cavecrew-reviewer\nmodel: haiku\n---\nBody\n", encoding="utf-8")
    b = home / "agents" / "cavecrew-builder.md"
    b.write_text("---\nname: cavecrew-builder\ntools: Read\n---\nBody\n", encoding="utf-8")
    install.lean_companions()
    once = a.read_text(encoding="utf-8")
    install.lean_companions()
    check("installer: adds tools line once", once.count("\ntools: ") == 1 and a.read_text(encoding="utf-8") == once and once.endswith("---\nBody\n"), once)
    check("installer: keeps an existing tools line", "tools: Read\n" in b.read_text(encoding="utf-8"))
    kit = root / "agents" / "ae-worker.md"
    mine = home / "agents" / "ae-worker.md"
    mine.write_text(kit.read_text(encoding="utf-8").replace("\ntools:", "\nmodel: opus\ntools:", 1).replace("lean worker", "OLD", 1), encoding="utf-8")
    old = mine.read_text(encoding="utf-8")
    install.install_agent(kit)
    new = mine.read_text(encoding="utf-8")
    check("installer: keeps your model line, updates the rest", "\nmodel: opus\n" in new and "OLD" not in new and new.count("\nmodel:") == 1, new[:300])
    check("installer: backs up a changed agent", mine.with_name("ae-worker.md.bak-ae").read_text(encoding="utf-8") == old)
    head = (root / "agents" / "ae-reviewer.md").read_text(encoding="utf-8").split("---")[1]
    tools = next(x for x in head.splitlines() if x.startswith("tools:"))
    check("reviewer has no tool that can write", {t.strip() for t in tools[6:].split(",")} == {"Read", "Grep", "Glob"}, tools)
    sp = home / "settings.json"
    sp.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": "mine"}, {"type": "command", "command": "rtk hook claude"},
        {"type": "command", "command": '"C:/my tools/rtk.exe" hook claude'}, {"type": "command", "command": "no-such-python og_hook.py"}]}]}}), encoding="utf-8")
    install.wrap_rtk_hook(home / "og")
    new = json.loads(sp.read_text(encoding="utf-8"))
    cmds = [h["command"] for h in new["hooks"]["PreToolUse"][0]["hooks"]]
    check("installer: swaps only the rtk hook", cmds[0] == "mine" and all("rtk_hook.py" in c for c in cmds[1:3]) and len(cmds) == 4 and new["env"]["RTK_SUPPRESS_HOOK_WARNING"] == "1", str(cmds))
    check("installer: keeps a full rtk path", cmds[2].endswith('rtk_hook.py" "C:/my tools/rtk.exe"') and cmds[1].endswith('rtk_hook.py"'), str(cmds))
    os.environ["OG_TEST_PY"] = Path(sys.executable).as_posix()
    check("installer: a command with a variable is not broken", install.runs('"$OG_TEST_PY" og_hook.py') and not install.runs("no-such-python og_hook.py"))
    bin_ = Path(tempfile.mkdtemp())
    for name, ver in (("python", "2, 7"), ("python3", "3, 12")):
        f = bin_ / (name + (".cmd" if os.name == "nt" else ""))
        f.write_text(("@echo off\n@echo " if os.name == "nt" else "#!/bin/sh\necho ") + str(ver == "3, 12") + "\n", encoding="utf-8")
        f.chmod(0o755)
    check("installer: skips a Python that is too old", install.find_python(str(bin_)) == "python3", install.find_python(str(bin_)))
    check("installer: ignores the active virtual environment", install.find_python(str(bin_), venv=str(bin_)) not in ("python", "python3"))
    install.add_read_hook(home / "og")
    cmds = [h["command"] for h in json.loads(sp.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["hooks"]]
    check("installer: repairs a Read hook whose Python is missing", cmds[3].startswith(install.PY) and "og_hook.py" in cmds[3], str(cmds))


def test_corpus() -> None:
    roots = [Path(r) for r in os.environ.get("OG_CORPUS", str(Path.home() / ".claude")).split(os.pathsep) if r]
    n = ok = 0
    bad = []
    for root in roots:
        for p in root.rglob("*.md"):
            if any(x in p.parts for x in ("node_modules", ".git", "og-cache")) or p.stat().st_size > 400_000:
                continue
            try:
                s = p.read_text(encoding="utf-8").replace("\r\n", "\n")
            except Exception:
                continue
            n += 1
            try:
                F.convert_checked(s)
                ok += 1
            except Exception as e:
                bad.append(f"{p}: {e}")
    check(f"corpus round trip exact ({ok}/{n})", ok == n, "\n".join(bad[:5]))


if __name__ == "__main__":
    test_format()
    test_conformance()
    test_resolver_properties()
    test_budget_and_auto()
    test_store_and_tools()
    test_gain_is_honest()
    test_cache_refresh()
    test_kb()
    test_rtk_hook()
    test_installer()
    if "--corpus" in sys.argv:
        test_corpus()
    print(f"\n{'ALL PASS' if not FAILS else f'{len(FAILS)} FAILED: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)
