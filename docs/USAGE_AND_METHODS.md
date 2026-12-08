# Usage and methods

## 1. Compile an offline workspace

```sh
python -I -X utf8 /skills/weekly-skill/scripts/compile_workspace.py --case /input/case.json --task /input/task.md --input-root /input --work /app/work --output /app/output
```

Python 3.10+ supports JSON/JSONL, CSV/TSV, XML, BibTeX, RIS, YAML, HTML, NBIB, plain text and Markdown tables. Optional PDF readers include pdftotext, fitz and pypdf. Optional pdftoppm and tesseract recover low-text pages within a 20-second PDF OCR budget; remaining low-text pages require manual review. Info fallback supplies metadata. Page-marked PDF text is capped at 250,000 characters in work/pdf_texts. JSON contains compact previews and anchors.

Pass one harvests records and namespaced IDs, including Crossref relations, DataCite relatedIdentifiers, Scopus coredata/bibliography and Dublin Core fields. Pass two resolves reference mentions against all harvested works. Identity decisions have three states.

- Merged works share global identifiers, explicit version links, compatible namespaced IDs or strongly matching title/author/year. DOI-less bibliography mentions require matching first author, year and strong title overlap.
- Distinct works have conflicting formal identifiers, authors or editions, or independent notices. Each canonical record preserves primary metadata, backfills missing fields from ranked members, and retains alternate versions and provenance.
- Unresolved borderline or tied matches are logged. Titled references keep their own nodes and observed citations.

Each citation_edges.json object has source (citing canonical ID), target (cited canonical ID), relation ("cites"), evidence (anchors) and contexts (inline quotes/cues). Anchors have file, locator and optional excerpt. Ambiguous connections stay separate in facts.json.

## 2. Configure and inspect

config/defaults.json defines max_hops (3, clamped to 1–4), branch_similarity (0.02, low-signal tagging), parallel_similarity (0.22, lexical signal threshold), and render_lineage (true). Without changing the package, supply /app/work/trace_config.json with seeds, focus_terms, max_hops or render_lineage, or pass --config to the compiler.

Directional BFS preserves titled reachability within the hop limit, tags low-signal discoveries and defers terminal untitled stubs. Ranking combines distance, IDF relevance, structural similarity (max co-citation/coupling Jaccard plus 0.35 of the weaker signal, capped at one) and corroboration. The brief prefers pure directed shortest paths. Disconnected local PDFs remain eligible.

Read case.json, task.md, review_brief.md and all core and local PDF pages. Optional fitz, cairosvg, rsvg-convert or matplotlib render PNG and available PDF previews. An SVG is copied to output when a PNG exists or the task explicitly requests it.

## 3. Refine and audit

```sh
python -I -X utf8 /skills/weekly-skill/scripts/tracer_sdk.py apply --reviews /app/work/review.json
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```

The compiler publishes a contract-shaped draft. If a custom assertion cannot be satisfied, it publishes a best-effort checkpoint with an allowed partial status where possible, saves exact diagnostics to work/audit_report.json, and exits 0. Repair invalid fields before final submission.

Resource discovery scans input, environment and organizer roots. Logical names appear in facts; source_paths.json resolves them during review and audit. The Action Checklist in review_brief.md reports unmapped required paths, unreviewed PDF files and unreviewed core candidates. JSON quote verification uses the addressed record. Verified graph updates use a source file, locator and verbatim quote; normalized quote matches, identifiers, title tokens and compatibility checks ground each requested operation. Any rejected update leaves facts and result unchanged. The ablation summary counts incremental graph discoveries relative to the local case, including source-verified review contributions.

Write review.json with reviews by S1/C1, DOI or canonical ID, verified_updates, contract_overrides and uncertainty_notes. Apply distinct batches; the checklist refreshes after each accepted batch. Valid partial results are saved. Automatic success requires a resolved seed with a connected directed edge, a nonempty review, contract override, verified update or custom assembly, and no unmapped required paths. Unreviewed PDF/core items are warnings. Use contract_overrides or WorkspaceSDK.draft_result() and save_result() for bespoke structure; explicitly chosen partial status is retained. Invalid updates exit 1, preserve the previous result and persist audit diagnostics. The standalone auditor writes only work/audit_report.json.

## 4. Reproduce development checks

```sh
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

The regression suite includes strict nested contracts, unresolved-reference retention, DOI-less coupling, paths, identifier normalization and transactional rejection, contract completion, nested projection, publisher relations and per-support ablation. Development scores are measured on immutable retained public snapshots.
