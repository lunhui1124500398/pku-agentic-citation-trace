# Offline public development benchmark

Run `python -I -X utf8 scripts/run_dev_benchmark.py` from the repository root. The script reads the two immutable public snapshots, uses the AlphaFold2 seed 10.1038/s41586-021-03819-2, and derives reference labels from explicit Crossref DOI references and three independently declared preprint/publication pairs. Seed-directed references are represented as incoming wrappers for direction regression without adding citations.

The single-hop baseline uses direct backward references with exact normalized-title deduplication. Skill v5 uses all retained evidence, directional and mixed traversal, and version resolution.

| Metric | Baseline | Skill v5 |
|---|---:|---:|
| Backward recall | 1.00 | 1.00 |
| Forward recall | 0.00 | 1.00 |
| Named parallel/coupled discovery recall | 0.00 | 1.00 |
| Version-merge F1 | 0.80 | 1.00 |
| Edge-direction accuracy | 1.00 | 1.00 |
| Path explanation coverage | 1.00 | 1.00 |
| Precision@5 | 1.00 | 1.00 |

See dev_benchmark_metrics.json for exact counts, input hashes, elapsed time, and output JSON byte sizes. Timing is machine-dependent. Edge-direction accuracy is conditional on emitted DOI edges; recall accounts for missing discoveries. Ranking labels reflect graph structure, and path coverage is measured among DOI-bearing discoveries. This is development-only, with no official evaluation claim. No hidden cases or network calls are used.
