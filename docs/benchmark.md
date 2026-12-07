# Offline public development benchmark

**development_only: true; official_evaluation_claim: false.** This is a reproducible engineering ablation on fixed public snapshots, not an official Harbor score or prediction of the three hidden cases.

## Data and provenance
benchmark/public_dev_corpus/ contains the supplied Crossref public REST API snapshot (14 work records with retained reference subsets) and Europe PMC public REST API snapshot (12 records, including public abstracts and version metadata). Primary sources are the retained snapshots themselves; no live calls, no fabricated edges. The seed is the AlphaFold2 article, DOI 10.1038/s41586-021-03819-2. Raw explicit DOI reference pairs: 74; canonical gold pairs after curated version equivalence: 58. Six observed pairs whose target is the seed are moved from reference arrays into a synthetic citingPaper/citations wrapper, with an assertion of exact pair equality. Both arms get the same transformed snapshot. The original files remain unchanged. SHA-256 fingerprints are recorded in dev_benchmark_metrics.json.

Gold direct targets/sources are independently computed from explicit Crossref DOI reference pairs. Parallel/coupled gold = named retained works (excluding direct and seed) sharing a reference with the seed or co-cited by a seed citer. Gold denominators: 6 backward, 4 forward, 1 parallel named work. Version pairs: the ColabFold, ESMFold and RoseTTAFold preprint/publication pairs in the two snapshots. This manually specified version label set is independent of extractor output. It is small, fixed and not an exhaustive external identity registry.

## Ablation and measured results

Baseline: single-hop seed outgoing references, normalized exact-title dedup, deterministic DOI order; ignores incoming wrappers and structural discovery. Skill v2: same input, directed multi-hop extraction, version rules, mixed path and structural roles/ranking. Scoring normalizes observed DOI aliases to gold paper-level equivalence; version F1 itself uses predicted pairs rather than gold-normalized aliases.

| Metric | Baseline | Skill v2 |
|---|---:|---:|
| Backward Recall | 1.00 | 1.00 |
| Forward Recall | 0.00 | 1.00 |
| Parallel/Coupled Discovery Recall | 0.00 | 1.00 |
| Version-Merge F1 | 0.80 | 0.80 |
| Edge-Direction Accuracy | 1.00 | 1.00 |
| Path Explanation Coverage | 1.00 | 1.00 |
| Precision@5 | 1.00 | 1.00 |

DOI-bearing candidates: 6 vs 32; emitted distinct canonical DOI-directed pairs: 6 vs 58. Both methods recover 2/3 labelled version pairs without false positives. RoseTTAFold's preprint and publication titles differ beyond the conservative threshold; no invented equivalence is inserted in v2. Exact-title baseline already merges the other two.

Recall is discovered gold works / gold works. Version F1 = 2 TP / (predicted pairs + gold pairs). Direction accuracy = correctly oriented gold pairs / emitted DOI pairs; it is conditional on emission, so the baseline can score 1 while missing forward edges. Path coverage = DOI-bearing discoveries with verified paths / DOI-bearing discoveries; baseline direct edge explains each discovery. Precision@5 = structurally gold-relevant works among first five distinct DOI-normalized discoveries / number returned up to five. These topology metrics do not assess scientific relevance, non-DOI references, PDF extraction, or official scoring.

## Reproduce
From the package directory:
```sh
python -I -X utf8 scripts/run_dev_benchmark.py
```
Writes benchmark/dev_benchmark_metrics.json deterministically; temporary transformed snapshots are deleted. No dependencies or network access. Use self_test.py for synthetic regression and PDF/parser checks.
