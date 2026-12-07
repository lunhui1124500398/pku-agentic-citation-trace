# Citation Graph Tracer v2

Offline, source-anchored citation tracing for the Bohrium Academic Efficiency Track Challenge 4. Accepts scientific PDFs, retained reference graphs, Crossref/Europe PMC/publisher records and organizer-local import states. Resolves work versions, traverses both directions, discovers structural peers, explains paths, and projects into the actual output contract.

## Quick start

Python 3.10+ standard library; optional existing PDF extractors. No network, API keys or package installation. Use separate input/work/output directories. Harbor installs the package at /skills/weekly-skill.

```sh
python -I -X utf8 scripts/citation_pipeline.py init --case input/case.json --task input/task.md --input-root input --work work --output run_output
python -I -X utf8 scripts/citation_pipeline.py trace --work work
# Read work/corpus_brief.md and work/agent_brief.md; write work/agent_review.json.
python -I -X utf8 scripts/citation_pipeline.py finalize --work work
python -I -X utf8 scripts/validate_result.py --work work
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

- [SKILL.md](SKILL.md): five-step Agent SOP.
- [Usage and methods](docs/USAGE_AND_METHODS.md): extraction, identity, traversal and review.
- [Field dictionary](docs/field-dictionary.md): schema and contract aliases.
- [Limitations](docs/limitations.md): evidence and failure boundaries.
- [Benchmark](docs/benchmark.md): reproducible public snapshot ablation; development only, no official Harbor score.
- [Edge/path definitions](references/edge-and-path-schema.md), [identity rules](references/entity-resolution-rules.md).
- config/trace_defaults.json: configurable thresholds. examples/ contains synthetic illustrations only.

GitHub link is recorded in GITHUB_URL.txt.
