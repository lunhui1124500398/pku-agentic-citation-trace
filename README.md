# Citation graph tracer v6

Offline evidence-first citation lineage, version resolution and scientific review. A compiler builds a data-rich partial checkpoint. Incremental SDK review adds source-verified updates and case-specific contract mappings while preserving the last valid output.

1. Run scripts/compile_workspace.py.
2. Read case.json, task.md and the Action Checklist in review_brief.md. Inspect every local PDF and core candidate.
3. Write review.json and apply it in distinct batches, supplying all bespoke contract fields. Use WorkspaceSDK for custom structured results.
4. Inspect result.json and report.md, then run scripts/audit_output.py. Validity and completion readiness are reported separately.

Harbor paths: /skills/weekly-skill, /input, /app/work and /app/output. Offline Python 3.10+ with optional PDF readers and diagram renderers.

## Development verification

```sh
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

See [methods](docs/USAGE_AND_METHODS.md), [fields](docs/field-dictionary.md), [benchmark](docs/benchmark.md), [limitations](docs/limitations.md), [example](examples/minimal_call.md), [edge and path schema](references/edge-and-path-schema.md) and [identity rules](references/entity-resolution-rules.md). Public development metrics describe retained snapshots.
