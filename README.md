# Citation graph tracer v4

Offline, evidence-first scientific citation lineage. One compiler performs two-pass extraction, cluster-constrained identity resolution, full directional traversal and schema-aware initial result synthesis. Scientific review is incremental and transactional.

1. Run scripts/compile_workspace.py.
2. Read the exact case contract, fact pack, citation brief and targeted PDF pages.
3. Apply reviews through scripts/tracer_sdk.py or use WorkspaceSDK for bespoke contracts.
4. Run scripts/audit_output.py; fix exact JSONPath errors.

Harbor paths: /skills/weekly-skill, /input, /app/work and /app/output. All scripts are offline, Python 3.10+ with optional PDF/OCR and diagram renderers.

## Development verification

```sh
python -I -X utf8 outputs/scripts/self_test.py
python -I -X utf8 outputs/scripts/run_dev_benchmark.py
```

See [methods](docs/USAGE_AND_METHODS.md), [fields](docs/field-dictionary.md), [benchmark](docs/benchmark.md), [limitations](docs/limitations.md), [example](examples/minimal_call.md). Public development metrics do not predict the official evaluation.
