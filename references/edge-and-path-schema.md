# Edge and path schema / contract mapping

**Direction:** source = citing, target = cited. Backward traversal follows source -> target; forward traversal moves target -> source while retaining citation direction. An unknown relation is undirected_or_ambiguous and is excluded from directed metrics.

Edge: {"source":"canonical work ID","target":"canonical work ID","relation":"cites","evidence":[{"file":"relative actual input filename","locator":"/JSON/pointer/or/page:2:line:7","excerpt":"optional observed short fragment"}],"contexts":[]}

Locators are JSON Pointer (root /), XML element projection path, CSV row (header row 1), BibTeX key, PDF page and extracted line. Context (optional) is a real numbered or author-year citation fragment with page locator; never reconstruct a quote from memory. Multiple evidence records support a merged edge.

Path: {"seed":"ID","target":"ID","length":2,"hops":[...]}. Each hop includes from/to (traversal), source/target (actual direction), traversal=forward_edge or reverse_edge, relation, evidence, contexts. For co-citation, seed <- citing -> peer; for coupling seed -> cited <- peer. The shortest mixed path can differ from the supporter path; shared reference/common citer IDs in signals explain those metrics. Metadata-only relations can have no citation path: null, not an invented edge.

Contract mapping (use actual names in case.json): seeds/seed_papers; candidates/candidate_papers/ranked_results; selected_candidates/selected_papers; edges/citation_edges; citation_graph; paths/citation_paths; forward_trace/backward_trace; network_summary/network_roles; identity_clusters/deduplication; scope/search_strategy; search_log/query_log; screening/screening_log; traces/iteration_log; local_import_state/incremental_import; uncertainty/limitations; change_log/changes; quality_checks. Core candidate record includes title, DOI (or null), authors/year, sources, signals, roles, path, rank, selection, import_records and warnings.

Unrecognized optional fields are omitted. For required fields: read the schema and map from verified existing output, or populate an honest unknown/null/empty array where permitted and document why; mark partial. A schema-compatible placeholder is not a completed scientific task. If schema is strict, preserve evidence via contract fields and the sidecar edge table/report. Validator replays original inputs; unsupported schema keywords and free-text interpretation must be reviewed manually.
