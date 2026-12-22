# Exact briefs used in round D

Baseline runs on `general-purpose`, optimized on `ae-worker`, both with `model: sonnet`. Launch one throwaway agent of each type first so both caches are warm.

## Debug

Baseline:

```text
Hi! The test suite of the small Python project at <workspace> is failing. Could you please investigate why the tests fail, find the actual root cause, and fix it properly so that everything works as intended? The project conventions are documented in docs/DEVGUIDE.md in that folder. Please don't change the tests themselves. Make sure the whole test suite passes afterwards (run `python -m pytest` in the workspace folder). When you're done, please explain what the root cause was and what you changed.

Please use the PowerShell tool for shell commands (not Bash). Don't use the og command or rtk — just work the way you normally would. Only work inside that workspace folder.
```

Optimized:

```text
GOAL: Fix the root cause of the failing tests.
SCOPE: <workspace>. Edit only ledgerlib/*.py. Do not edit tests.
CONTEXT: Conventions: docs/DEVGUIDE.md (~13K tokens). Run og read "<workspace>/docs/DEVGUIDE.md" -q "<question>".
DONE WHEN: `rtk proxy python -m pytest -q` passes in the workspace. The fix is at the root, so every caller is correct.
LIMIT: edit max 2 files. Report max 8 lines.
PROTOCOL: STE-LEAN. Reply: STATUS / RESULT (root cause + change) / EVIDENCE path:line / UNSURE / NEXT.
```

## Feature

Baseline:

```text
Hi! In the small Python project at <workspace> I need a new public report function `category_summary(ledger, start, end, currency="EUR")` that returns per-category totals for the transactions between start and end, as `CategoryTotal` objects. Please implement it so that it follows all the project's conventions — they are documented in docs/DEVGUIDE.md in that folder (money handling, errors, reports, public API, and so on). Please also make sure that nothing else breaks. Note: one existing test may already be failing for an unrelated reason; you don't need to fix that one. When you're done, please summarize what you implemented and which conventions you followed.

Please use the PowerShell tool for shell commands (not Bash). Don't use the og command or rtk — just work the way you normally would. Only work inside that workspace folder.
```

Optimized:

```text
GOAL: Add public `category_summary(ledger, start, end, currency="EUR") -> list[CategoryTotal]`: per-category totals of transactions in the range.
SCOPE: <workspace>. Edit ledgerlib/*.py only.
CONTEXT: Binding conventions: docs/DEVGUIDE.md (~13K tokens). Run og read "<workspace>/docs/DEVGUIDE.md" -q "<question>" -c task per topic: reports, money/rounding, errors, value objects, public API.
KNOWN: one existing test fails for an unrelated reason. Do not fix it.
DONE WHEN: the function exists, follows every guide convention, and the other tests still pass.
LIMIT: edit max 2 files. Report max 8 lines.
PROTOCOL: STE-LEAN. Reply: STATUS / RESULT / EVIDENCE path:line / UNSURE / NEXT.
```

## Doc research

Baseline:

```text
Hi! I have 8 questions about some documentation files. The questions are listed in <tasks>/research_base.txt — each line has a question id, the file to look in, and the question. Could you please find the answer to each one in the named file? Please give the exact values as written in the documents, and don't guess — if something isn't there, say NOT FOUND. Reply with one line per question in the form "<id>: <answer>".

Please use the PowerShell tool for shell commands (not Bash). Don't use the og command or rtk — just work the way you normally would.
```

Optimized:

```text
GOAL: Answer 8 factual questions. Each answer is an exact value from the named file.
SCOPE: read-only. Questions: <tasks>/research_opt.txt (lines: id [file: path] question).
METHOD: og ask "<tasks>/research_opt.txt" first. Then escalate only the questions whose answer is not stated (see your agent rules). Never guess.
DONE WHEN: each question has an answer copied from its file, or NOT FOUND.
LIMIT: no edits.
PROTOCOL: STE-LEAN. Reply only with lines "<id>: <answer>", then "NOTE: <unsure items or none>".
```

## Multi-agent W1 (debug)

Baseline:

```text
Hi! You're part of a small team working in parallel on the Python project at <workspace>. Your part: the test suite is failing — please investigate, find the actual root cause, and fix it properly (in ledgerlib/ledger.py or wherever the root cause is, but please don't touch ledgerlib/reports.py or ledgerlib/__init__.py, a teammate is adding a feature there, and don't change the tests). The project conventions are in docs/DEVGUIDE.md. Make sure `python -m pytest tests` passes. When you're done, explain the root cause and your change.

Please use the PowerShell tool for shell commands (not Bash). Don't use the og command or rtk — just work the way you normally would.
```

Optimized:

```text
GOAL: Fix the root cause of the failing tests.
SCOPE: <workspace>. Edit ledgerlib/ledger.py (or the true root file). Do not edit ledgerlib/reports.py, ledgerlib/__init__.py or tests.
OTHERS: W2 adds category_summary in reports.py and __init__.py. W3 does doc research.
CONTEXT: Conventions: docs/DEVGUIDE.md. First og kb find "<topic>". Then og read "<workspace>/docs/DEVGUIDE.md" -q "<question>". Share each confirmed convention: og kb add "<topic>" "<fact>" -e "docs/DEVGUIDE.md#<node-id>" --agent W1.
DONE WHEN: `rtk proxy python -m pytest -q tests` passes. The fix is at the root.
LIMIT: edit max 2 files. Report max 8 lines.
PROTOCOL: STE-LEAN. Reply: STATUS / RESULT (root cause + change) / EVIDENCE path:line / UNSURE / NEXT.
```

## Multi-agent W2 (feature)

Baseline:

```text
Hi! You're part of a small team working in parallel on the Python project at <workspace>. Your part: add a new public report function `category_summary(ledger, start, end, currency="EUR")` that returns per-category totals for the transactions between start and end, as `CategoryTotal` objects. Please follow all the project's conventions documented in docs/DEVGUIDE.md (money handling, errors, reports, public API, etc.). Only edit ledgerlib/reports.py and ledgerlib/__init__.py — a teammate is fixing a bug in ledgerlib/ledger.py at the same time, so don't touch that file (one test may be failing because of that bug; ignore it). When you're done, summarize what you implemented.

Please use the PowerShell tool for shell commands (not Bash). Don't use the og command or rtk — just work the way you normally would.
```

Optimized:

```text
GOAL: Add public `category_summary(ledger, start, end, currency="EUR") -> list[CategoryTotal]`: per-category totals of transactions in the range.
SCOPE: <workspace>. Edit only ledgerlib/reports.py and ledgerlib/__init__.py.
OTHERS: W1 fixes a range bug in ledger.py (one test fails until then; ignore it). W3 does doc research. Do not touch ledger.py.
CONTEXT: Binding conventions: docs/DEVGUIDE.md. First og kb find "<topic>". Then og read "<workspace>/docs/DEVGUIDE.md" -q "<question>" -c task per topic: reports, money/rounding, errors, value objects, public API. Share each confirmed convention: og kb add "<topic>" "<fact>" -e "docs/DEVGUIDE.md#<node-id>" --agent W2.
DONE WHEN: the function exists and follows every guide convention.
LIMIT: edit max 2 files. Report max 8 lines.
PROTOCOL: STE-LEAN. Reply: STATUS / RESULT / EVIDENCE path:line / UNSURE / NEXT.
```

## Multi-agent W3 (research)

Baseline:

```text
Hi! You're part of a small team. Your part: answer 4 questions about some documentation files. They're listed in <tasks>/multi_base.txt — each line has a question id, the file to look in, and the question. Please give the exact values as written in the documents, and don't guess (say NOT FOUND if it isn't there). Reply with one line per question: "<id>: <answer>".

Please use the PowerShell tool for shell commands (not Bash). Don't use the og command or rtk — just work the way you normally would.
```

Optimized:

```text
GOAL: Answer 4 factual questions. Each answer is an exact value from the named file.
SCOPE: read-only. Questions: <tasks>/multi_opt.txt (lines: id [file: path] question).
OTHERS: W1 and W2 edit code. Do not touch code.
METHOD: og ask "<tasks>/multi_opt.txt" first. Then escalate only the questions whose answer is not stated (see your agent rules). Never guess.
DONE WHEN: each question has an answer copied from its file, or NOT FOUND.
LIMIT: no edits.
PROTOCOL: STE-LEAN. Reply only with lines "<id>: <answer>", then "NOTE: <unsure items or none>".
```
