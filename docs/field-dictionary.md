# Field dictionary

| File / field | Meaning |
|---|---|
| facts.json / case_id, contract_summary | Case identifier and compact contract checklist |
| inventory | Input file names, size and available PDF page count |
| nodes | Canonical identity-keyed metadata, source anchors, aliases, abstracts, institutions, version members, conflicts and warnings |
| edges | Observed citing -> cited connections with evidence and contexts |
| ambiguous_edges | Unresolved orientation; excluded from directed traversal |
| identity_clusters | Multi-member resolution evidence and conflicts |
| local_import_state | Per-work explicit state and source records; unknown when absent |
| pdf_digest | Actual extracted metadata, bounded abstract/body preview, page count, separate text_file |
| pdf_label_discrepancies | Paired PDF/metadata mismatch alerts |
| observed_requests | Retained request observations |
| warnings, advisory_notes | Extraction failures, missing content or unconfirmed bindings |
| known_ids | Observed identifiers and canonical aliases |
| citation_evidence.json / seeds | S1, S2 etc. and canonical IDs |
| candidates | C1..Cn, rank, score, direction, hop, role hypotheses, similarity/supporters, warnings and import state |
| traces | Directional BFS layers, seen/accepted/pruned, ratios and stop reason |
| paths | Shortest mixed routes; each hop has from/to/traversal plus real source/target/evidence/contexts |
| ambiguous_connections | Undirected or unresolved connections from facts |
| citation_edges.json | Verified directed edge table sidecar |
| audit_report.json | valid, errors with JSONPaths, warnings, counts and elapsed seconds |

An anchor includes file, locator and optional short excerpt. A forward_edge hop follows citing -> cited; a reverse_edge hop traverses cited -> citing while preserving the underlying edge. Import states are already_imported, explicit_not_imported, conflicting_local_records and unknown. The final result is authored directly according to output_contract; its fields can differ completely from these internal evidence records.
