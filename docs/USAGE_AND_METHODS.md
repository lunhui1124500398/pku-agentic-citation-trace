# Usage and methods

## 1. Compile an offline workspace

```sh
python -I -X utf8 /skills/weekly-skill/scripts/compile_workspace.py --case /input/case.json --task /input/task.md --input-root /input --work /app/work --output /app/output
```

Python 3.10+ supports JSON/JSONL, CSV/TSV, XML, BibTeX, RIS and Markdown tables. Optional PDF readers include pdftotext, fitz and pypdf. Low-text pages may use pdftoppm/tesseract (20-second OCR budget per PDF). Info fallback supplies metadata. Page-marked PDF text is capped at 250,000 characters in work/pdf_texts. JSON contains compact previews and anchors.

Pass one harvests records and namespaced IDs. Pass two resolves reference mentions against all harvested works. Identity decisions have three states.

- Merged works share global identifiers, explicit version links, compatible namespaced IDs or strongly matching title/author/year. DOI-less bibliography mentions require matching first author, year and strong title overlap.
- Distinct works have conflicting formal identifiers, authors or editions, or independent notices. Each canonical record preserves primary metadata, alternate versions and provenance.
- Unresolved borderline or tied matches are logged. Titled references keep their own nodes and observed citations.

Each citation_edges.json object has source (citing canonical ID), target (cited canonical ID), relation ("cites"), evidence (anchors) and contexts (inline quotes/cues). Anchors have file, locator and optional excerpt. Ambiguous connections stay separate in facts.json.

## 2. Configure and inspect

config/defaults.json defines max_hops (3, clamped to 1–4), branch_similarity (0.02, low-signal tagging), parallel_similarity (0.22, lexical signal threshold), and render_lineage (true). Without changing the package, supply /app/work/trace_config.json with seeds, focus_terms, max_hops or render_lineage, or pass --config to the compiler.

Directional BFS follows verified edges within the hop limit and tags low-signal discoveries. Ranking combines distance, IDF relevance, co-citation/coupling and corroboration. The brief prefers pure directed shortest paths. Disconnected local PDFs remain eligible.

Read fact_pack.md, citation_brief.md and core PDF pages. Optional cairosvg, rsvg-convert or matplotlib render PNG and available PDF previews. An SVG is copied to output when a PNG exists or the task explicitly requests it.

## 3. Refine and audit

```sh
python -I -X utf8 /skills/weekly-skill/scripts/tracer_sdk.py apply --reviews /app/work/reviews.json
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```

The compiler publishes a contract-shaped draft. If a custom assertion cannot be satisfied, it publishes a best-effort checkpoint with an allowed partial status where possible, saves exact diagnostics to work/audit_report.json, and exits 0. Repair invalid fields before final submission.

Batch reviews by S1/C1, DOI or canonical ID. Use contract_overrides or WorkspaceSDK.draft_result() and save_result() for bespoke structure. SDK updates require a passing audit. Invalid updates exit 1 and preserve the previous result. The standalone auditor writes only work/audit_report.json.

## 4. Reproduce development checks

```sh
python -I -X utf8 outputs/scripts/self_test.py
python -I -X utf8 outputs/scripts/run_dev_benchmark.py
```

The regression suite includes strict nested contracts, unresolved-reference retention, DOI-less coupling, paths, identifier normalization and transactional rejection. Development scores are measured on immutable retained public snapshots.
