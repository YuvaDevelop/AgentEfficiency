# og: ObjectGraph context runtime for Claude Code agents

Implements "ObjectGraph: A Native File Format for the Agentic Era" (arXiv:2604.27820) and the `.og` spec v1.0
(reference: OpenGigantic/hachi, Apache-2.0) as a small standard-library Python runtime. It is the context
layer of the `AgentEfficiency` skill: ObjectGraph picks what enters context, ASD-STE100 keeps agent text
precise, caveman compresses it, rtk compresses tool output.

## Pieces

| File | Role |
|---|---|
| `og_format.py` | Markdown -> nodes transpiler (paper 4.1-4.2), `.og` serializer/parser, byte-exact fidelity check |
| `og_engine.py` | role views, BM25 (eq. 1), resolver (Alg. 1), render levels, budgets (Prop. 6), passages (7.4), read policy (eq. 5), auto mode + fallback |
| `og_store.py` | SQLite cache (`~/.claude/og-cache`): content-hash incremental index, node hash check, session de-dup, workspace search, usage log |
| `og.py` | CLI + shared API (`og read/index/get/search/convert/ws/gain`) |
| `og_mcp.py` | MCP server (`og_read`, `og_index`, `og_get`, `og_search`), registered at user scope |
| `og_hook.py` | PreToolUse Read hook: a `.md` too big for one Read (~25K tokens) returns its index first; a repeat Read is allowed |
| `rtk_hook.py` | PreToolUse Bash hook: runs `rtk hook claude`, except in auto mode and for pytest |
| `test_og.py` | spec conformance, Theorem 1 + Prop. 1 on 300 random graphs, budgets, auto mode, store, CLI, MCP, hook; `--corpus` = round trip of every local .md |
| `bench_og.py` | offline benchmark: tokens and evidence recall vs whole file and BM25 |

## Use

```
og read FILE -q "question"            # auto: whole file, nodes (+prerequisites, pinned warnings) or passages
og read FILE -q "job" -c task         # bigger selection;  -c deep = whole file
og index FILE [-q "question"]         # compact index, best matches marked *
og get FILE#id1,id2                   # nodes + prerequisites in order
og search "question" [--root DIR]     # BM25 across skills, rules, CLAUDE.md (or given roots)
og convert FILE... [--out DIR]        # write .og (exact round trip checked)
og gain                               # tokens delivered vs whole files
```

Author hints inside Markdown (invisible when rendered): `<!-- og: requires=node-a,node-b scope=worker pin -->`.

## Safety rules built in

- Conversion never changes content: every node keeps its verbatim lines; a file that does not round-trip byte for byte is refused.
- Whole file when: no question, `-c deep`, file < 1,920 tokens, predicted share >= 0.6, no node matches, or the selection misses > 20% of the question's terms.
- Budgets shorten nodes (full -> passages -> dense) but never drop a node or a warning.
- Pinned nodes (warnings, safety/security/rules headings, front matter) always come along.
- Hook: never blocks twice; any hook error allows the Read; `OG_HOOK=0` turns it off.

## Undo

Remove the `Read` entry from `PreToolUse` in `~/.claude/settings.json` (backup: `settings.json.bak-before-og`),
run `claude mcp remove -s user og`, delete `~/.local/bin/og*` and `~/.claude/og-cache`.
