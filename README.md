# Citation graph tracer v3

An offline, evidence-first skill for scientific citation lineage. It extracts citation facts once, computes deterministic graph evidence, lets the agent author the task-specific contract directly, and independently audits the result.

## Workflow

1. Run `scripts/extract_fact_pack.py` to create an early partial result, compact fact pack, normalized graph and page-marked PDF text files.
2. Run `scripts/run_citation_engine.py` to compute directional BFS, mixed shortest paths, structural roles, co-citation and coupling.
3. Use the supplied case contract and every core paper's actual evidence to write `build_result.py`, `result.json` and `report.md`.
4. Run `scripts/audit_output.py`. Fix reported JSONPaths in your builder and repeat until valid.

The installed skill uses /skills/weekly-skill, /input, /app/work and /app/output. Each tool accepts explicit paths for local testing. Python 3.10+ standard library; optional PDF readers and OCR executables are detected at runtime. All runtime processing is offline.

## Development verification

```sh
python -I -X utf8 outputs/scripts/self_test.py
python -I -X utf8 outputs/scripts/run_dev_benchmark.py
```

See [usage and methods](docs/USAGE_AND_METHODS.md), [field dictionary](docs/field-dictionary.md), [development benchmark](docs/benchmark.md), [limitations](docs/limitations.md) and [minimal example](examples/minimal_call.md).
