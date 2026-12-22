# AgentEfficiency unified system: benchmark evidence (rounds A-C 2026-12-13, round D 2026-12-22)

**Round D (current): full system vs baseline, 4 tasks, 3 runs each, 24 runs (36 agents), claude-sonnet-5-6.**

| | Run 1 | Run 2 | Run 3 | Total |
|---|---:|---:|---:|---:|
| Cost (ITE) | -51.0% | -48.0% | -46.4% | **-48.6%** |
| Raw tokens | -66.8% | -65.6% | -63.8% | **-65.4%** |
| Output tokens | -37.1% | -36.8% | -29.3% | **-34.5%** |
| Wall time | -20.3% | +89.9% | -14.0% | +19.4% (no reliable gain) |

Quality: every code run passed its hidden tests, and all 72 research answers were correct, in both setups. A script matched
64 answers to the key; the other 8 give the same values in different words and were checked by hand.
Raw data: evidence/report_r4.json. Exact prompts: BRIEFS.md. Both agent types were cache-warm before each run set.
Between runs 2 and 3 the og token estimate changed from 4 to 2.5 characters per token with thresholds scaled to match;
the selected text was identical on 40 test lookups. The ae-worker prompt was the same in all three runs.

# Rounds A-C (2026-12-13)

**Result: round B (full optimized system) vs unoptimized workflow, same 4 tasks in both setups, same model (Sonnet subagents):
-46.8% cost, -65.2% raw tokens, -20.9% wall time, -22.9% output tokens, identical pass rate (4/4 vs 4/4).** The wall-time gain did not repeat in round D.

## Conditions
| | Baseline ("unoptimized") | Optimized |
|---|---|---|
| Agent | general-purpose (all tools, ~60K fixed prompt) | `ae-worker` (~19.5K fixed prompt) |
| Brief | natural, verbose prompt | STE-LEAN brief (GOAL/SCOPE/DONE WHEN/LIMIT) |
| Docs | normal reads/grep, `.og-off` in workspace | og read / og ask / og kb |
| Shell | PowerShell (no rtk) | Bash through rtk, `rtk proxy` for test counts |
Caveat: both still load ~/.claude/CLAUDE.md (it carries the AE core), so the baseline is not fully "vanilla".

## Tasks (fixture: build_fixture.py -> ledgerlib + 13.5K-token DEVGUIDE.md; hidden tests graded by run.py)
debug (root-cause range bug), feature (category_summary, 6 hidden tests), research (8 doc questions, 4 real files
of 7-29K tokens), multi (3 parallel workers: debug + feature + 4 questions on one workspace).

## Results (exact usage from subagent transcripts, ae_usage.py; ITE = input + 1.25 cache_write + 0.1 cache_read + 5 output)
| Round | What changed | Cost (ITE) base -> opt | Raw tokens | Wall | Quality |
|---|---|---|---|---|---|
| A | og + rtk + STE briefs, both on general-purpose | 831,774 -> 806,330 (-3.1%) | +5.2% | +1.1% | all pass both |
| B | + ae-worker, rtk-proxy rule, cold kb | 563,499 -> 299,744 (-46.8%) | -65.2% | -20.9% | all pass both |
| C | research only, + `og ask` | 100,678 -> 73,961 (-26.5%) | -45% | 0% | 8/8 both |

Per task, round B (ITE): debug 91.0K -> 45.7K; feature 133.1K -> 60.9K; research 67.9K -> 60.8K; multi 271.5K -> 132.3K.
Quality: every run passed all hidden tests of its task; every debug run named `_in_range` as root cause and fixed it there.
Optimized feature workers obeyed scope ("do not fix the unrelated test"); baseline feature workers fixed it anyway (helpful here, scope creep in general).

## Bottlenecks found and fixed
1. **Agent fixed prompt** (biggest): every general-purpose subagent writes ~60K tokens of tool schemas to cache before work.
   Round A showed og/rtk savings (~10-20K) were drowned by it. Fix: `ae-worker` agent (5 tools + og MCP) = 19.5K.
2. **Cold-cache fan-out**: parallel agents launched together all pay the full cache write; a later agent read 32K of 60K from cache.
   Fix: guidance "launch one, then the rest".
3. **rtk pytest filter** prints "No tests collected" when tests ran (pytest.ini addopts -q). Correctness hazard.
   Fix: rule "use `rtk proxy` for test counts" in skill + ae-worker; agents followed it in round B.
4. **Chained og reads overflow shell output** (8 reads = 105KB, agent fell back to grep). Fix: `og ask` batch lookups:
   ranked line windows with line numbers + node refs, 13KB for 8 questions; escalation ladder to og read / og get / Read.

## Offline lookup recall (eval_lookup.py, 20 paraphrased questions, answer must be in delivered text)
see evidence/lookup_eval.txt. og read lookup 16/20 at 31% of file tokens; og ask 13/20 at 3.4%. Agents escalate on a miss,
so agent accuracy stayed 8/8 in every research run.

## Overhead (evidence/overhead_ms.json)
og ask 8 questions 335 ms; og read on a 29K-token file 264 ms; Read hook ~100 ms per Read (python start).
Token overhead (index lines, routing tail, headers) is inside the measured totals above.

## Targets
- 50-70% fewer total tokens: **met on raw tokens (-65%)**; cost-weighted -47% (just under 50%). Research-only tasks: -11% to -27%.
- Faster: -21% wall in round B, not confirmed by round D.
- No measurable quality loss: none observed (hidden tests + answer key), but n = 1 run per cell per round.
  Run-to-run spread is about +-20% (opt research 60.8K in B vs 74.0K in C). Treat percentages as estimates.

## Reproduce
python build_fixture.py; python run.py new <cond>-<task>-rN; launch agents with natural (base) and STE-LEAN (opt) briefs;
python run.py grade <run>; fill results_rN.json (agent ids, success); python run.py report results_rN.json.
Clean headless reruns need `claude` CLI login (OAuth expired here), so these runs used in-session subagents.

Note: the research/lookup question sets used private documents and are not shipped. eval_lookup.py takes your own
questions.json: [{"id", "file", "q", "answers": [...]}]. The ledgerlib coding fixture is fully included.
