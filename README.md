# Citation graph tracer v5

Offline, evidence-first scientific citation lineage. One compiler performs two-pass extraction, cluster-constrained identity resolution, full directional traversal and schema-aware initial result synthesis. Scientific review and source-verified graph updates are transactional.

1. Run scripts/compile_workspace.py.
2. Read case.json, task.md, review_brief.md and targeted PDF pages.
3. Write one review.json and run scripts/tracer_sdk.py apply to finalize the partial checkpoint.
4. Run scripts/audit_output.py; fix exact JSONPath errors.

Harbor paths: /skills/weekly-skill, /input, /app/work and /app/output. All scripts are offline, Python 3.10+ with optional PDF readers and diagram renderers.

## Development verification

```sh
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

See [methods](docs/USAGE_AND_METHODS.md), [fields](docs/field-dictionary.md), [benchmark](docs/benchmark.md), [limitations](docs/limitations.md), [example](examples/minimal_call.md). Public development metrics do not predict the official evaluation.
