# Usage and methods

## Setup
Python 3.9+ standard library, no network or registration. Optional pdftotext (Poppler) or pypdf for PDF text; absence is reported. Run from any directory. Harbor installs at /skills/weekly-skill. On a local system use relative paths with init --case --task --input-root --work --output, then trace/finalize with --work. All input reads are read-only. Work and output are separate from input. Keep them outside the submitted Skill.

## Five mechanisms
- Direction-aware bounded BFS from each identified seed. Separate incoming/outgoing adjacency; hop-one preservation, later lexical pruning, per-layer cap, accepted ratio, max depth and local-boundary stop. Records visited layers and pruned IDs. No ambiguous edge used as citation.
- Identity merging: DOI, external IDs, raw source identifiers, explicit version relations and title/author/year rules. Preserve every original record and warning; avoid conflicting distinct works. See entity rules.
- Related discovery: co-citation = intersection of incoming citer sets; coupling = intersection of outgoing reference sets. Count and Jaccard for each seed, supporter IDs, shared surnames, institutions and title/abstract/focus terms. Rank with configured weights plus proximity. Author overlap and lexical matches alone are weak; review actual content.
- Roles: outgoing multi-hop/shared-cited = foundational candidate; intermediate mixed-path node with incoming/outgoing = bridge candidate; incoming direct = extension candidate; recent relative to seed date = frontier candidate, not global hotspot. Non-direct structural/term matches = parallel. No causal claim from topology.
- Explainability: breadth-first mixed citation paths, deterministic evidence-count tie-break locally; each hop references oriented edge and source locator. Metadata-only candidates have null path. Context only from extractable PDF.

## Workflow and outputs
1. init creates partial result, work runtime and inventory.
2. Set trace_config.json with seeds, focus_terms, hop/threshold overrides if needed. trace extracts actual JSON/XML/CSV/BibTeX/PDF, resolves, scores, saves graph and candidates then finalizes a provisional result.
3. Review graph, sources, task, seed identity, candidates and local import records. Use SKILL.md review schema; distinguish actual search/filter action from proposed queries. Local state is a supplied record, not evidence of real-world database/full-text availability.
4. finalize merges supported selections and explanatory text, writes result.json, citation_edges.json, citation_trace_report.md. validate_result.py replays sources and checks schema, known IDs/DOIs, edges, anchors and path orientation. Its validation.json is a mechanical check, not a scientific verdict.
5. To rerun: change config, trace, review and finalize; avoid carrying review IDs if they changed. No network, no benchmark score assertion.

## Limits and failure handling
Retained graph is incomplete by definition. Missing forward data, seed ambiguity, malformed/unknown schema, unavailable PDF parsing or source-owner ambiguity require partial status and explicit gaps. JSON parsers recognize explicit direction and IDs; unfamiliar layouts must be inspected against source. PDFs may be scanned, multi-column, wrap DOI or have author-year citations; extraction is conservative, source context is not guaranteed. No fabricated citation or status. No OCR bundled. A citation edge proves a recorded reference, not agreement with the cited work. Validate common JSON Schema constraints in stdlib; complex or unsupported assertions need explicit review. Timing targets are cooperative, not a hard process kill: save partial before work; reserve last 120 seconds for export and checks. Large graph comparison can cost more; keep layer caps and use the supplied local graph. Do not silently treat absence from an import list as new.
 
## Self-check
Run python scripts/self_test.py (from package root). Test creates and deletes a temporary wholly synthetic case: duplicate versions, same-title collision, two-hop reference, forward extension, common-citer/common-reference peer, notice, local import and ambiguous edge. Exercises init/trace/finalize/validator and rejects a tampered reversed edge. The synthetic data are illustrative only and do not estimate scoring or official performance.
