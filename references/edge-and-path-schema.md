# Edge and path schema

Direction is always citing -> cited. Backward discovery follows the arrow (forward_edge traversal); forward discovery reverses traversal (reverse_edge). Ambiguous connections stay separate and are excluded from directed metrics.

```json
{"source":"canonical citing ID","target":"canonical cited ID","relation":"cites","evidence":[{"file":"actual-input.json","locator":"/message/items/0/reference/1"}],"contexts":[]}
```

An anchor contains the logical source file and its JSON Pointer, XML record locator, CSV row, BibTeX key or PDF page and optional extracted line. An optional excerpt reproduces retained text. JSON review quotes are checked against their addressed record. Parent record locators can support an edge with an audit warning when the precise edge locator is unavailable.

A path contains seed, target, length, direction and hops. Each hop contains from/to (traversal), source/target (citation orientation), traversal, relation, evidence and contexts. Co-citation uses seed <- common citer -> peer; coupling uses seed -> shared reference <- peer. Related works may have null citation paths when only non-citation associations support them.

Candidate records retain ID, title, DOI, authors, year, rank, score, direction, hop, path, signals, roles, selection, reason, import status and sources. Identifier-only stubs remain in the graph and screening, with uncertain selection. The selected list contains reviewed or provisional relevant titled works. In permissive contracts compact representative sources and paths are retained; complete graph facts, all raw supports and detailed paths reside in facts.json, citation_evidence.json and citation_edges.json.

Map contract-specific names to actual observations. selected_papers maps to selected_candidates. Required unmapped paths have tracked placeholders in partial checkpoints; omit unrecognized optional fields. Override bespoke fields using case-specific structures. Validity checks structure and evidence; completion_ready additionally requires a review, contract override, verified update or custom assembly, a connected resolved seed, and no unmapped required paths.
