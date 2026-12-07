# Usage and methods (v2)

## Workflow
Run the five commands in README.md (init, trace, finalize, validate, self-test). The initial partial result is saved before scanning. Init extracts source records and PDFs once into work/raw_graph.json, work/pdf_digest.json and work/pdf_texts/; work/corpus_brief.md gives compact inventory and seed suggestions. Re-run init when input changes. Trace reuses that scan; configuration changes cause fresh identity resolution/traversal. work/agent_brief.md summarizes the first 25 ranked candidates, version conflicts, path/context and import state. Keep work/output outside input.

### Extraction
JSON, JSONL, CSV/TSV, XML and BibTeX are source-located. Explicit outgoing references and incoming citing lists preserve citing -> cited orientation; citations needs sibling reference fields, a citing wrapper or directional parent/file context. Directed adjacency maps use their reference/incoming context; generic adjacency remains ambiguous. PDF fallback order: plain pdftotext, fitz, pypdf, layout pdftotext, literal Info metadata. Plain extraction avoids many interleaved column layouts. Reference headings, DOI/external IDs, numbered and author-year styles are recognized. Unique known title or surname/year/title-token matching may support a reference. Inline numbered or author-year contexts preserve actual excerpt and page. PDF digest separates extractable body and heuristic metadata.

### Identity and seed
Exact DOI/external ID, compatible source identifiers, explicit version relations and conservative normalized title/author/year matching. For preprint vs published records, require same first surname, <=2 years difference and exact/main title or >=0.85 content-token Jaccard (>=4 shared tokens). Retain distinct-author homonyms and different journal DOIs. Preserve warnings, conflicting metadata, version sources and merge evidence. Seed identifiers are read from nested case fields or actual task DOI/title mentions; config overrides when necessary.

### Graph and ranking
Separate bounded breadth-first searches: backward follows outgoing references, forward follows incoming citers. Preserve hop one, prune later using title/abstract terms, layer cap and accepted ratio; stop at local graph boundary, max hops or low yield. Shared incoming citers = co-citation; shared outgoing references = coupling. Counts, Jaccard, supporter IDs, lexical overlap, authors/institutions and hop proximity determine scores. Role labels (foundational, bridge, direct extension, frontier, parallel) describe local topology, not scientific causation. Mixed BFS yields shortest path with actual orientation and source anchors at each hop; paths can be null for metadata-only related candidates. Ambiguity never participates in directed traversal.

### Review and export
Use short_id, canonical_work_id or observed DOI in agent_review.json, with include/exclude/uncertain and actual source-based reason. Omitted evidence binds verified node/path anchors; paraphrased same-location evidence is replaced with exact anchors and advisory. Unsupported identifiers/structured evidence are rejected. Optional contract fields need not be populated; required unmapped fields or schema errors are fatal. A review may map explanatory strings or select structured computed output via from_result. Contract status is normalized to an allowed success/partial synonym. Missing seed, empty graph or parse/schema/replay failure prevents complete status. Advisory notes (coverage and PDF heuristics) do not alone downgrade.

Validation independently re-extracts input, resolves graph, checks contract and known identities/DOIs/directed edges/anchors/path continuity. It does not certify free-text scientific interpretations. See field dictionary and limitations. A replay failure must be addressed or reported partial. Use no network.

## Regression and development benchmark
self_test.py uses only synthetic fixtures, including a generated PDF, direction wrappers/maps, author-year and numbered contexts, identity homonyms, contract and review, and negative tampering tests. The public development benchmark is a separate offline ablation; see benchmark.md.
