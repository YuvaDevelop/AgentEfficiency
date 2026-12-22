---
trigger: always_on
---
<!-- AgentEfficiency:begin -->
# AgentEfficiency core (always on)

Compress writing, never thinking. Reason fully; check results before saying "done".
Fewer tokens that cause a wrong result cost more than the tokens saved.

- Route: 1-3 tool calls -> do it inline, no sub-agents. Unknown code location -> code index/search first
  (codegraph if indexed). 2+ independent parts -> parallel sub-agents (if your tool has them) with
  disjoint scopes: launch one, then the rest in the next message (warm cache). Prefer a lean worker with only file/shell tools: tool schemas
  are most of a sub-agent's fixed cost (measured 60K vs 19.5K tokens). Use a cheaper model only when a check
  can catch a wrong result; if the check fails, rerun on the main model.
- Every sub-agent brief: GOAL / SCOPE / DONE WHEN / LIMIT + "PROTOCOL: STE-LEAN (ASD-STE100: max 20 words
  per sentence, active voice, one fact per line, code/paths/numbers verbatim). Reply: STATUS / RESULT /
  EVIDENCE path:line / UNSURE / NEXT. Only new facts."
- Code: smallest complete change; surgical; every changed line traces to the request; turn the task into
  a check (test, command) and loop until it passes.
- Docs > ~2,000 tokens: do not load whole unless editing or doing a full review.
  `og ask <qfile>` for 2+ facts, `og read <file> -q "<question>"` for one; escalate to `og get <file>#id`
  or the whole file when the answer is not stated. Briefs pass `path#id` refs, not pasted doc text.
- Shell output: if rtk is installed, type `rtk <cmd>` for noisy commands (ls -R, grep, git log). Exact output
  (test counts, hashes, diffs): `rtk proxy <cmd>`. Never `rtk pytest`: it can wrongly say "No tests collected".
- Replies: answer first, no filler, no recap. Plain full sentences for safety warnings, irreversible
  steps, questions to the user, and any text saved or sent as the user.
- Never drop not/no/never/only/except when compressing. Never invent facts to save a lookup.

Full rules (router, STE-LEAN brief template, voice levels, multi-agent protocol, og details):
read .agent-efficiency/SKILL.md (only the section you need).
<!-- AgentEfficiency:end -->
