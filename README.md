<div align="center">

# ⚡ AgentEfficiency

### Cut your AI agents' token bill in half. Keep every bit of their intelligence.

**−49% cost · −65% tokens · no quality loss measured**<br>
sub-agent work on coding, debugging, research and multi-agent tasks, 3 runs each, graded by hidden tests

[![CI](https://github.com/YuvaDevelop/AgentEfficiency/actions/workflows/ci.yml/badge.svg)](https://github.com/YuvaDevelop/AgentEfficiency/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![Works with](https://img.shields.io/badge/works_with-Claude_Code_·_Cursor_·_Copilot_·_Windsurf_·_Cline_·_Gemini-8A2BE2)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/per-task-dark.svg">
  <img alt="Cost per task: baseline vs AgentEfficiency. Debug 96.2K to 45.2K (-53%), Feature 130.6K to 68.0K (-48%), Doc research 103.8K to 61.4K (-41%), Multi-agent 294.9K to 147.2K (-50%)" src="docs/charts/per-task-light.svg" width="760">
</picture>

</div>

---

## 🔥 The hidden tax nobody measures

Every time your coding agent spawns a sub-agent, that sub-agent loads **~60,000 tokens of tool definitions
before it reads a single word of your task** (measured on our setup; yours depends on your tools, MCP servers and skills, so [measure it](#-your-numbers-will-differ-measure-your-own-first-call)). Fan out to 4 parallel workers and you just paid for 240K
tokens of boilerplate.

We measured it. Then we measured everything else: doc reading, shell output, agent briefs, reports.
**AgentEfficiency** is the result: one skill + one tiny tool that route every task to the cheapest setup
that still gets it *right*.

> **Core law: compress what is written, never what is thought.**
> Fewer tokens that cause a wrong answer cost more than the tokens they saved.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/fixed-prompt-dark.svg">
  <img alt="Fixed cost of spawning one sub-agent: general-purpose 60.0K tokens, ae-worker 19.5K tokens (-68%)" src="docs/charts/fixed-prompt-light.svg" width="760">
</picture>

---

## 🚀 Quick start (60 seconds)

```bash
git clone https://github.com/YuvaDevelop/AgentEfficiency
cd AgentEfficiency
```

| You use | Run |
|---|---|
| **Claude Code** (everything: skill, agent, og tool, hook, MCP) | `python install.py --claude` |
| **Cursor · Copilot · Windsurf · Cline · Kiro · Gemini CLI** | `python install.py --og` then `python install.py --project /path/to/repo` |
| **Any MCP client** (og as tools) | `python install.py --mcp` prints ready-to-paste configs |
| **ChatGPT · Gemini · Claude.ai Projects · local LLMs** | paste [`adapters/SYSTEM_PROMPT.md`](adapters/SYSTEM_PROMPT.md) into custom instructions |
| **No installer, copy by hand** | copy the file you need from [`adapters/`](adapters) into your repo |

Python 3.9+, **standard library only**. Add `--dry-run` to see every change first. Existing files are never
overwritten: rules go between `<!-- AgentEfficiency:begin/end -->` markers, edited files get a `.bak-ae` copy.

---

## 🧠 How it works: 4 layers, one router

```mermaid
flowchart LR
    T([Task]) --> R{Router<br/>pick cheapest<br/>tier that fits}
    R -->|1-3 tool calls| I[Inline<br/>no agents]
    R -->|parallel parts| W[ae-worker agents<br/>19.5K not 60K]
    subgraph IN [What enters context]
      OG[ObjectGraph og<br/>only the needed<br/>doc sections]
      RTK[rtk<br/>compressed<br/>shell output]
    end
    subgraph TALK [What agents write]
      STE[STE-LEAN briefs<br/>ASD-STE100]
      CAVE[Adaptive voice<br/>caveman levels]
    end
    I --> IN
    W --> IN
    W <--> KB[(og kb<br/>shared facts,<br/>not shared state)]
    IN --> TALK --> V{Check result<br/>before done}
    V -->|fail| R
    V -->|pass| D([Done])
```

| Layer | Controls | How |
|---|---|---|
| **1. ObjectGraph (`og`)** | which context enters | Big docs become a graph of nodes. Agents fetch the sections they need plus prerequisites and pinned warnings, not the whole file. Falls back to the whole file whenever selection looks risky. |
| **2. Router + lean agents** | who does the work | 1-3 tool calls stay inline. Parallel work goes to `ae-worker` (file, shell and `og` tools only, 19.5K fixed prompt). Shared fact ledger (`og kb`) so workers never repeat research. |
| **3. STE-LEAN protocol** | what agents say to each other | Briefs and reports in ASD-STE100 Simplified Technical English: GOAL / SCOPE / DONE WHEN / LIMIT in, STATUS / RESULT / EVIDENCE out. Negations and caveats are never dropped. |
| **4. Output compression** | what tools and replies cost | rtk compresses shell output (never pytest results; no rewriting in auto mode, where it causes refused calls; run the installer again after `rtk init`, which restores its own hook); adaptive voice levels for agent traffic; full sentences kept for warnings, irreversible steps and anything sent as you. |

---

## 📊 Benchmarks

Same 4 tasks in both setups, same model (Claude Sonnet sub-agents), graded by **hidden tests and an answer key the agents
never see**. Token counts are exact, parsed from the agent transcripts, not estimated.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/savings-dark.svg">
  <img alt="What the full system saves: raw tokens -65.4%, cost -48.6%, output tokens -34.5%" src="docs/charts/savings-light.svg" width="760">
</picture>

### Round D: full system vs baseline, 3 runs per task

| Task | Setup | Tool calls | Cache write | Cache read | Output | Cost (ITE), mean | Range of 3 runs | Tests or answer key |
|---|---|---:|---:|---:|---:|---:|---:|:-:|
| debug | Baseline | 5.3 | 43,485 | 311,347 | 2,140 | 96,202 | 92.6-103.1K | ✅ 3/3 |
| debug | **AgentEfficiency** | 4.0 | 24,964 | 87,272 | 1,045 | **45,163** | 44.9-45.4K | ✅ 3/3 |
| feature | Baseline | 6.7 | 55,445 | 377,743 | 4,703 | 130,605 | 122.8-138.7K | ✅ 3/3 |
| feature | **AgentEfficiency** | 5.3 | 31,164 | 134,829 | 3,103 | **67,964** | 63.6-71.2K | ✅ 3/3 |
| research | Baseline | 7.7 | 50,385 | 313,569 | 1,881 | 103,752 | 96.3-112.5K | ✅ 3/3 |
| research | **AgentEfficiency** | 5.7 | 34,634 | 123,234 | 1,155 | **61,402** | 55.4-64.7K | ✅ 3/3 |
| multi (3 workers) | Baseline | 18.7 | 138,868 | 915,387 | 5,946 | 294,885 | 279.3-308.0K | ✅ 3/3 |
| multi (3 workers) | **AgentEfficiency** | 11.3 | 81,263 | 241,053 | 4,298 | **147,197** | 144.3-151.7K | ✅ 3/3 |
| **All tasks** | Baseline | | | | 14,670 | 625,443 | | 12/12 |
| **All tasks** | **AgentEfficiency** | | | | 9,601 | **321,726 (−48.6%)** | | **12/12** |

The cost saving per run was −51.0%, −48.0% and −46.4%.

**Speed: no reliable gain.** Runs 1 and 3 finished 20% and 14% sooner, run 2 took 90% longer, and the total is 19% slower.
In run 2 two optimized agents took 170 and 160 seconds; the first spent 133 of them waiting for one API reply. An earlier version of this
README claimed −21% time from one run; we withdrew it.

\* **Cost (ITE)** = input-token equivalents = input + 1.25 × cache write + 0.1 × cache read + 5 × output
(the relative prices of Anthropic's API). Optimization overhead (index lines,
routing hints, og/hook runtime) is **included** in these totals.

| Condition | Baseline ("how people use agents today") | AgentEfficiency |
|---|---|---|
| Agent | general-purpose (all tools, ~60K fixed prompt) | `ae-worker` (~19.5K fixed prompt) |
| Brief | natural, polite, verbose prompt | STE-LEAN brief |
| Docs | normal file reads and grep | `og read` / `og ask` / `og kb` |
| Shell | plain PowerShell | Bash through rtk, `rtk proxy` for exact output |

### The tasks

| Task | What the agent must do | Graded by |
|---|---|---|
| **Debug** | Find and fix the root cause of a failing test in a small ledger library, following a 13.5K-token dev guide | 3 hidden tests |
| **Feature** | Add a public `category_summary()` API that obeys 6 conventions buried in the dev guide (rounding, errors, sorting, value objects, public API) | 6 hidden tests |
| **Doc research** | Answer 8 factual questions from 4 real docs of 7K-29K tokens | answer key |
| **Multi-agent** | 3 parallel workers on one repo: one debugs, one builds the feature, one researches | all 9 hidden tests + answer key |

### How the savings were found (and what did *not* work)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/rounds-dark.svg">
  <img alt="Cost reduction per round: A (og + rtk + briefs) -3.1%, B (+ ae-worker and fixes) -46.8%, C (research + og ask) -26.5%, D (full system, 3 runs per task) -48.6%" src="docs/charts/rounds-light.svg" width="760">
</picture>

| Round | Change | Cost change | Lesson |
|---|---|---:|---|
| **A** | Smart doc reading + rtk + short briefs, still on general-purpose agents | **−3.1%** | Real savings (10-20K per task) were **drowned by the 60K fixed prompt**. Optimizing text alone is not enough. |
| **B** | + `ae-worker` lean agent, `rtk proxy` rule for test counts | **−46.8%** | The fixed prompt was the bottleneck. Cutting tool schemas tripled the gain. |
| **C** | + `og ask` batch lookups (research task only) | **−26.5%** | Chaining 8 doc reads overflowed shell output (105 KB); batching fixed it (13 KB). |
| **D** | Full system after the real-use fixes below, 3 runs per task, newer Sonnet | **−48.6%** | The saving repeats. The time saving did not. |

**Bottlenecks we found and fixed along the way:**
1. **Sub-agent fixed prompt (60K → 19.5K on our setup).** Biggest single lever.
2. **Cold-cache fan-out.** Parallel agents launched together each pay the full cache write; a staggered start re-reads 32K of 60K from cache.
3. **rtk misreports pytest** ("No tests collected" when tests ran). Rule: `rtk proxy` for test counts, hashes and diffs.
4. **Shell output truncation** when chaining doc reads. Fix: `og ask`, one call with a shared budget.

### After ten days of real use (one machine, 13-22 December 2026)

We audited our own transcripts. Two of our ideas did not survive contact with real work, so we changed them.

| Finding | Evidence | Change |
|---|---|---|
| The lean agent holds up | median first call: `ae-worker` 21.0K tokens (200 runs), general-purpose 60.1K (59 runs) | none needed |
| Blocking large doc reads did not save tokens | 44 blocks, 38 files read in full anyway, including all 12 over 5K tokens | the Read hook now acts only above one Read page (~25K tokens) |
| `og gain` counted those blocks as 95.9% saved | same data | it now reports re-reads and a net figure |
| Automatic rtk rewriting clashes with Claude Code auto mode | 139 refused calls: 76 rewritten, 63 in the same message as a refused or changed call | `rtk_hook.py` skips auto mode; agents type `rtk` themselves |
| cavecrew agents had no `tools:` line | ~61K tokens on the first call | the installer adds one if it is missing |

Round D ran with these changes. The saving stayed about the same as in round B (−48.6% vs −46.8%), on a newer model,
so we do not claim that they save extra tokens in the benchmark. They fix waste seen in real use.

### 📏 Your numbers will differ: measure your own first call

The 60K and 19.5K figures come from **one machine with many MCP servers and no deferred tool loading**. A
trimmed setup can start far smaller, a heavier one far bigger. The *mechanism* travels; the *constants* do not.
Our measured first-call split (from the transcripts, per agent):

| First call | Uncached input | Cache write | Cache read | Cost (ITE) |
|---|---:|---:|---:|---:|
| general-purpose, launched in one batch (cold) | 2 | ~60,000 | 0 | ~75K |
| general-purpose, cache warm | 2 | ~27,700 | 32,366 | ~38K |
| `ae-worker`, cache warm | 2 | ~13,250 | 6,613 | ~17K |

- **The cost sits in cache write, not uncached input.** Every agent launched in the same second showed 0 cache
  read: each wrote the whole prefix itself. **Stagger the first spawn of each agent type**; it is free.
- **Each agent type caches separately.** A warm agent still writes the part of the prefix specific to its type.
- **Independent confirmation (Milton, 16 headless runs on a different setup).** His trimmed general agent
  (12 tools, deferred loading) started at only **23,720 tokens**, so the constants differ, but the batch effect
  held exactly: on the per-directory part of the prefix, **4 agents launched together paid 46,684 tokens of
  cache writes; staggered, they paid 11,673**. Same work, 35,011 tokens saved for free. He also found that
  **loading 3 skills added 25,015 tokens**, more than his whole tool prefix, and that restricting tools with a
  CLI flag pulled in his full MCP registry (102 tools). Shared with permission from the
  Reddit launch thread; thank you, Milton.
- **Restrict tools in the agent file** (`tools:` in the frontmatter, as `agents/ae-worker.md` does). Measured here:
  `ae-worker` ran on a machine with many MCP servers connected and still started at ~19.8K, so this route did not
  load the MCP registry. The CLI-flag route is **not yet compared side by side**; measure the route you use.
- **Restart after editing an agent file.** An open session may keep the old tool list for a while.
- **Skills can outweigh tools.** Loading our own `SKILL.md` (11.2K characters) added **~4.5-5.2K tokens** in real
  sessions, not the ~2.8K that characters ÷ 4 predicts. Skill markdown runs about **2.2-2.5 characters per token**.
  Keep always-on text short ([`rules/CORE.md`](rules/CORE.md), under 30 lines) and load full skills only when used.

- **One user report:** k2718 (Reddit) measured **80% less** starting context per sub-agent after moving a custom
  superpowers setup to the lean agent. First-call size only, not a full-task result.

Measure yours in one command (reads `~/.claude/projects`, standard library only):

```bash
python bench/first_call.py            # or pass specific subagents/agent-*.jsonl files
```

### Doc lookup accuracy vs cost

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/lookup-dark.svg">
  <img alt="Doc lookup on 20 paraphrased questions: whole file 100% of tokens 20/20 answers; og read 31.3% of tokens 16/20; og ask 3.4% of tokens 13/20" src="docs/charts/lookup-light.svg" width="760">
</picture>

A miss is never a wrong answer: agents follow an **escalation ladder** (`og ask` → `og read` → `og get` → whole
file) and stop only when the answer is *stated* in what they read. Every agent run in every round answered
**8/8** research questions correctly.

### Honest limits

- **3 runs per task in round D, 1 in rounds A-C.** One machine, one model family, small tasks. Treat the percentages as estimates, not laws.
- Not covered by round D: the `ae-reviewer` agent and the "missing tool" rule in `ae-worker`. The change of the `og` token estimate came between runs 2 and 3; it selects the same text on 40 test lookups.
- Research-only savings vary most: −10% in round B, −27% in C, −33% to −46% in D. They depend on how well the baseline greps.
- The baseline still loaded the author's global rules file, so it is slightly better than a truly vanilla setup. Real-world savings are likely **higher**, not lower.
- **Fixed costs depend on the setup.** The 60K / 19.5K constants are from one machine; see [measure your own first call](#-your-numbers-will-differ-measure-your-own-first-call).
- **It pays when you use sub-agents.** A single agent on one long task gains much less: the fixed prompt is written once, then the work itself dominates. Extra tool rounds can even cost more. Measure before you adopt it for that.
- `og` estimates 2.5 characters per token, measured on real Markdown (2.2-2.56). It is an estimate, not a tokenizer.
- `og` reads documents, not code. In a large codebase, workers still search blindly unless you add a code index such as [codegraph](https://github.com/colbymchenry/codegraph).
- Overhead: each `og` call takes 0.26-0.34 s; the Claude Read hook adds ~0.1 s per file read.

Everything is reproducible: [`bench/`](bench) has the fixture builder, hidden-test grader, transcript usage
meter, first-call meter (`first_call.py`), the exact [briefs](bench/BRIEFS.md), chart generator and raw JSON. See [`bench/REPORT.md`](bench/REPORT.md).

---

## 🛠️ `og`: read 3% of a doc instead of 100%

```bash
og ask questions.txt                      # many facts, one call: "id [file: path] question" per line
og read big.md -q "how do I deploy?"      # one fact: needed sections + prerequisites + warnings
og get  big.md#deploy,rollback            # known sections, dependencies first
og index big.md                           # table of contents with token sizes
og search "rate limit"                    # which file and section, across your docs
og kb find "date ranges"                  # facts other agents already confirmed (with evidence + staleness)
```

- **Lossless.** Markdown → ObjectGraph conversion is byte-exact (round-trip verified on 6,600+ local files).
- **Safe by default.** Warnings and safety rules are pinned and always delivered. Low coverage → whole file. Big whole files → handed to your editor's normal Read.
- **Shared, not tangled.** One SQLite index (WAL) shared by all parallel agents; content-hash cache with incremental updates; each agent keeps its own de-dup session.
- **Everywhere.** CLI, MCP server (`og_read`, `og_get`, `og_index`, `og_search`, `og_kb`), and an optional Claude Code hook that answers a whole-file read of a `.md` too big for one Read (~25K tokens) with its index first.
- **Spec-compliant.** CI runs the official `.og` conformance suite from OpenGigantic/hachi plus 300 randomized resolver/role-view property tests.

---

## 💡 Use cases

| You are | Use it for |
|---|---|
| **Solo dev on Claude Code** | Every session: cheaper sub-agents, big skills/runbooks read by section, compressed test output |
| **Team with a big `AGENTS.md` / runbooks** | Agents load the 3 sections they need instead of 30K tokens of docs per task |
| **Multi-agent orchestration** | 3-10 parallel workers with STE-LEAN briefs, disjoint scopes and a shared fact ledger: no duplicate research, no conflicting state |
| **Cursor / Copilot / Windsurf users** | Drop-in rules that make the agent answer first, change less code and verify before "done" |
| **Bug fixing** | Root cause, not symptom: briefs force "fix at the root, every caller correct" with a test as the DONE WHEN |
| **Docs Q&A / onboarding** | `og ask` answers dozens of questions over large docs in one call with line numbers |
| **Security / pentest work** | Long methodology docs and tool output without blowing the context window |
| **Rate-limited or budget-capped plans** | About half the usage for the sub-agent part of your work |
| **Local / small-context models** | Selective doc delivery keeps prompts inside small context windows |
| **Prompt & agent builders** | A measured, reproducible baseline for your own optimizations (`bench/`) |

---

## 📁 What's in the box

| Path | What |
|---|---|
| [`skills/AgentEfficiency/SKILL.md`](skills/AgentEfficiency/SKILL.md) | The full rules: router, STE-LEAN brief template, voice levels, multi-agent protocol, og usage |
| [`rules/CORE.md`](rules/CORE.md) | Short always-on version for any AI |
| [`adapters/`](adapters) | CORE rules pre-wrapped for Cursor, Copilot, AGENTS.md, Windsurf, Cline, Kiro, Gemini, Claude + `SYSTEM_PROMPT.md` + MCP configs |
| [`tools/og/`](tools/og) | ObjectGraph engine, CLI, MCP server, Claude hook, tests |
| [`agents/ae-worker.md`](agents/ae-worker.md) | The lean worker agent. Add `model: opus` (or another model) above `tools:` if you want; the installer keeps that line |
| [`agents/ae-reviewer.md`](agents/ae-reviewer.md) | Reviewer with Read, Grep and Glob only: no shell, so it cannot change your files |
| [`bench/`](bench) | Benchmark fixture, grader, usage meter, first-call meter, chart generator, raw results |
| [`install.py`](install.py) | One cross-platform installer |

### Recommended companions (optional, not bundled)

The skill works without them and uses them when present. `python install.py --claude` tells you which ones you have.

| Companion | Adds |
|---|---|
| [rtk](https://github.com/rtk-ai/rtk) | 60-90% smaller shell output |
| [caveman](https://github.com/JuliusBrussee/caveman) | terse output voice, `caveman-compress` for memory files, cavecrew investigator/builder/reviewer agents |
| [ponytail](https://github.com/DietrichGebert/ponytail) | "laziest senior dev" smallest-change coding mode |
| [codegraph](https://github.com/colbymchenry/codegraph) | code index for "where is X / what calls Y" |

---

## ❓ FAQ

**Does compressing text make the model dumber?** No, and that is the core rule: only *written* text is compressed, never reasoning. Every compression level keeps negations, caveats, code, paths and numbers verbatim, and every task ends with a check (test, command) before "done". The benchmark found zero quality loss.

**Do I need Claude?** No. The rules work in any AI; `og` is plain Python with a CLI and an MCP server. The sub-agent savings apply to any tool that spawns agents with large tool schemas.

**What if a lean worker needs a tool it does not have?** It reports `STATUS: blocked` and names the tool; the main session reruns that job on a general agent. Browser, web and other MCP jobs should go there from the start.

**Will it overwrite my AGENTS.md / CLAUDE.md?** No. It adds a marked block and keeps your content; re-running is idempotent. `--dry-run` shows everything first.

**How do I turn it off?** Delete the marked block, `OG_HOOK=0` or a `.og-off` file disables the hook, `claude mcp remove og -s user` removes the MCP server. Backups end in `.bak-ae`.

---

## 🤝 Contributing

Benchmarks with more runs, more models and more task types are the most valuable contribution.
See [CONTRIBUTING.md](CONTRIBUTING.md). Run the tests with `python tools/og/test_og.py`.

---

## 🙏 Credits and references

AgentEfficiency stands on the shoulders of these works. Thank you.

| Work | Author(s) | Used for |
|---|---|---|
| **[.OG: A Native File Format for the Agentic Era](https://arxiv.org/abs/2604.27820)** (arXiv:2604.27820) | **Mohit Dubey**, Open Gigantic | The ObjectGraph format, two-call protocol, Algorithm 1 dependency resolver, role views, budget and whole-vs-partial rules that `og` implements |
| **[OpenGigantic/hachi](https://github.com/OpenGigantic/hachi)** (Apache-2.0) | Open Gigantic | Reference implementation, `.og` spec v1.0 and the conformance suite our CI runs against. `og` is an independent implementation; no hachi code is copied |
| **[ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/)** | ASD (AeroSpace and Defence Industries Association of Europe) | The controlled-language rules behind the STE-LEAN agent protocol |
| **[caveman](https://github.com/JuliusBrussee/caveman)** (Apache-2.0) | Julius Brussee | Compressed output voice levels, cavecrew agent pattern |
| **[ponytail](https://github.com/DietrichGebert/ponytail)** (MIT) | Dietrich Gebert | Smallest-change coding discipline |
| **[Andrej Karpathy's LLM coding guidelines](https://github.com/multica-ai/andrej-karpathy-skills)** | after Andrej Karpathy | Think before coding, simplicity, surgical changes, goal-driven verification |
| **[rtk](https://github.com/rtk-ai/rtk)** (Apache-2.0) | rtk-ai | Shell output compression layer |
| **[codegraph](https://github.com/colbymchenry/codegraph)** (MIT) | Colby McHenry | Code-location routing |
| **Okapi BM25** | S. Robertson, H. Zaragoza | Lexical ranking in `og` (k1 = 1.2, b = 0.75, as in the paper) |
| **[ECC](https://github.com/affaan-m/ECC)** (MIT) and **[ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)** (MIT) | Affaan Mustafa; nextlevelbuilder | Real-world docs used in the lookup benchmark |
| **[Claude Code](https://www.anthropic.com/claude-code)** | Anthropic | Agent runtime, hooks, sub-agents and MCP used for every benchmark run |

If you use the ObjectGraph ideas, please cite the paper:

```bibtex
@misc{dubey2026og,
  title         = {.OG: A Native File Format for the Agentic Era},
  author        = {Dubey, Mohit},
  year          = {2026},
  eprint        = {2604.27820},
  archivePrefix = {arXiv},
  institution   = {Open Gigantic}
}
```

---

<div align="center">

**Built by [@YuvaDevelop](https://github.com/YuvaDevelop) · Shadow Hacker** · Apache-2.0

If this saved you tokens, **⭐ star the repo**: it helps other people find it.

</div>
