# Contributing

Thanks for helping make agents cheaper without making them dumber.

## Most wanted
1. **More benchmark runs.** Repeat `bench/` tasks (more reps, other models, other agent tools) and open a PR with the raw JSON in `bench/evidence/`.
2. **New task types** for the fixture (refactors, migrations, multi-file features) with hidden tests.
3. **Adapters** for more AI tools (one file in `install.py` `ADAPTERS` + `python install.py --build`).

## Rules
- Correctness first: a change that saves tokens but loses accuracy on the benchmark is rejected.
- `og` stays standard-library Python 3.9+.
- Run `python tools/og/test_og.py` (set `OG_CONFORMANCE` to a clone of `OpenGigantic/hachi/spec/conformance` for the spec suite).
- Regenerate charts with `python bench/make_charts.py` when evidence changes.
- Keep the rules text in ASD-STE100 style: short sentences, active voice, one instruction per sentence.
