# Field dictionary (v2)

JSON uses UTF-8. Canonical IDs are local stable work identifiers (doi: plus observed DOI, or work: plus deterministic hash), not registry claims. S1/C1 short IDs bind a single trace ranking; never reuse after config/input changes without checking. Missing identity metadata is null; unknown local status is "unknown". Each input contract can rename, constrain or omit fields; result.json is the projected contract, not a fixed universal schema. The edge sidecar retains full directed evidence.

## result.json

| Field | Type / meaning |
|---|---|
| case_id | string, supplied case identity |
| status | string, success or partial mapped to exact contract enum (success/complete/completed/ok/done or partial/incomplete/partial_success) |
| seeds | array of canonical work records with short_id S1... |
| candidates | ranked array of candidate records, short_id C1... |
| selected_candidates | candidate records with selection=include |
| nodes | array of all canonical work records, including stubs |
| edges | full citation_edges.json array |
| ambiguous_connections | non-directed edge array, never a directed path |
| paths | shortest mixed paths from seeds to reachable targets |
| traces | separate bounded directional search per seed; seed (ID), direction (backward/forward), layers (hop, seen, accepted/pruned IDs, accepted_ratio), stop_reason, scope |
| roles | canonical ID to array of local role labels |
| network_summary | nodes, directed_edges, ambiguous_edges, seed_count, candidate_count (integers), coverage text |
| identity_clusters | array: canonical_work_id, members (versions), merge_evidence, conflicts, warnings |
| sources | array of input file inventory records (file relative path, bytes count) |
| unresolved_seeds | array: requested identifier, matches (IDs), reason |
| local_import_state | explicit organizer-local records (id raw ID, canonical_work_id or null, record original data, source anchor) |
| screening | array: id, selection, score, reason |
| scope | mode=offline, focus_terms, max_hops, question |
| search_log | recorded operations and sources, observed_snapshot_requests (source and observed_request), traces; no invented external query executions |
| quality_checks | validation method, unresolved_seeds, ambiguous_edge_count |
| change_records | array: step, detail |
| change_log | array of text descriptions |
| uncertainty | array of offline coverage limits, fatal issues and advisory notes as text |
| fatal_issues | array of parsing/identity/evidence/contract or review failures (strings or source-located issue records) |
| advisory_notes | array of informational gaps (strings or source-located issue records) |

### Canonical work and candidate record
Fields inherited by seeds/candidates/nodes:
- id, canonical_work_id (same canonical ID); title, doi, year (integer), authors (array), venue, type, abstract, reference_text, citation_count (source count) may be null when unknown. DOI is normalized observed value.
- identifiers: map of observed external IDs (pmid, pmcid, arxiv, openalex); institutions: observed names; aliases: observed DOI/source/external IDs.
- sources: source anchors, defined below; warnings: notice/retraction/correction/supplement flags; conflicts: map of field to alternative observed values.
- versions: array of raw_id (local source record ID), doi, title, year, version (preprint/journal/conference/unspecified), sources; merge_evidence: array of members (raw IDs), rule and rule-specific values (value/title_similarity/author_overlap/year_delta/versions as applicable).

Candidate additions:
- short_id, rank (1-based), score (weighted local similarity/proximity), roles (array of labels); hop (smallest accepted same-direction traversal depth or null), direction (backward/forward/both/parallel), direct_citation (boolean).
- signals: per seed, seed ID, co_citation_count, co_citing_works (supporter IDs), coupling_count, shared_references (supporter IDs), co_citation_jaccard, coupling_jaccard, shared_author_surnames, shared_institutions, shared_terms, term_similarity.
- path: verified shortest mixed path or null. relevance_reason: structural explanation; selection: include/exclude/uncertain after finalize (review before).
- import_records: explicit local records; import_status: already_imported, explicit_not_imported, conflicting_local_records or unknown.
- agent_interpretation: optional reviewed reason; review_evidence: exact source anchors from node/path when reviewed.
- Seed additions: short_id S1...; all versions preserved.

### Contract aliases
Top and nested projections recognize normalized names. Singular seed_paper/seed_work/seed_identity may receive one seed object; plural seed_papers/seed_works map to seeds. Candidate aliases: candidate_papers, discovered_papers, related_papers, recommended_papers, ranked_candidates, literature. Edge aliases: citation_edges, citation_links, reference_edges, graph_edges. Path aliases: evidence_paths, citation_paths, provenance_paths. Cluster aliases: clusters, dedup_clusters, merged_works, version_clusters. Roles aliases: network_roles, node_roles; graph_summary = network_summary. Local state aliases: incremental_state, import_state, import_summary. Change aliases: changes, delta_records. Source aliases: evidence_sources, provenance; limits aliases: limitations, warnings, gaps (record-level warnings take precedence). Additional older aliases include selected_papers, backward_trace, forward_trace, citation_graph, query_log, search_strategy, screening_log, iteration_log.
Nested examples: publication_year=year, author_list=authors, work_id/canonical_id=canonical_work_id, paper_id=id, citing_id/citing_work_id=source, cited_id/cited_work_id=target, source_file=file, anchor/source_locator=locator. Unknown optional fields may be omitted; unknown required fields are fatal unless mapped via verified existing results. Never use invented defaults.

## citation_edges.json

Array of edge objects:
```json
{"source":"canonical citing ID","target":"canonical cited ID","relation":"cites","evidence":[{"file":"relative file","locator":"/actual/JSON/pointer"}],"contexts":[]}
```
relation is cites or undirected_or_ambiguous; ambiguous endpoint ordering is canonical sorting only. evidence is nonempty; contexts contains optional actual PDF inline snippets. Anchor: file (input-relative), locator (JSON Pointer or page:N[:line:N], row:N, line:N, bib:key, xml:element, pdf:Info), excerpt (optional observed text, <=400 chars).
Path: seed, target IDs; length integer; hops array with from/to traversal IDs, traversal=forward_edge or reverse_edge, and full source/target/relation/evidence/contexts. A forward search traverses reverse_edge without reversing actual citation orientation. Co-citation and coupling similarly use real directed edges in mixed paths.

## trace_config.json
Optional object overriding config/trace_defaults.json:
| Field | Default / meaning |
|---|---|
| seeds / seed_ids | optional list of observed identifiers or exact titles; overrides case/task |
| focus_terms | optional array of actual topical terms (or string) |
| max_hops | 3, directional search depth |
| branch_similarity | 0.02, lexical cutoff after hop one |
| min_new_ratio | 0.1, accepted/new ratio stop |
| max_nodes_per_layer | 100, cap per layer |
| parallel_similarity | 0.22, lexical parallel threshold |
| title_similarity | 0.9, ordinary title Jaccard |
| author_overlap | 0.67, ordinary surname Jaccard |
| co_citation_weight | 0.35 |
| coupling_weight | 0.35 |
| term_weight | 0.3 |
| trace_budget_seconds | 720 |
| finalize_budget_seconds | 780 |

## agent_review.json
Object with decisions (map keyed by short_id/canonical ID/DOI, or list of decision objects) and optional contract_fields; bare map/list also accepted.
```json
{"decisions":[{"short_id":"C1","selection":"include","reason":"Observed source-supported explanation"}],"contract_fields":{"required_explanation":"Actual interpretation","required_array":{"from_result":"/selected_candidates"}}}
```
Each decision: selector short_id, id, canonical_work_id or doi (supplied selectors must agree); selection include/exclude/uncertain; reason nonempty string; evidence optional array of anchors. Omitted evidence auto-binds; paraphrased known-location evidence is replaced with exact anchors. Unknown IDs, DOIs, invented edges or unknown locations are rejected. contract_fields maps only unmapped keys to explanatory text or a JSON pointer into existing computed results. No arbitrary structured injection.

## validation.json
Object: valid (boolean), errors (array of strings), replayed_nodes and replayed_edges (integer counts), scope (mechanical verification boundary). Exit status 0 iff valid; 1 on validation failure. Replays source records and resolution; checks schema, known identities/DOIs, directed edges, anchors and path orientation/continuity. Free-text scientific interpretation needs Agent/human review.

## Intermediate artifacts
inventory.json: file/bytes; runtime.json: invocation paths and start time; raw_graph.json: extracted nodes/edges, warnings/advisory_notes, imports, requests, files; graph.json: canonical graph/resolution; traced_candidates.json: graph analysis; network_summary.json: summary, traces, roles, issues, unresolved_seeds. pdf_digest.json: file, method, title, doi, abstract, body_excerpt, pages, text_file; pdf_texts/ contains page-separated extracted text. corpus_brief.md <=6 KB; agent_brief.md <=8 KB, compact first 25 candidates.
