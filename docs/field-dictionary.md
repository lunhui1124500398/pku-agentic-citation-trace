# Field dictionary

| Field | Meaning |
|---|---|
| facts.json: nodes | Canonical metadata, sources, aliases, versions, conflicts, field_sources |
| inventory | Local input names, sizes and available page counts |
| edges / ambiguous_edges | Verified citing -> cited connections / unresolved orientation |
| identity_clusters / ambiguous_identity_pairs | Merge evidence / unresolved identity decisions |
| unresolved_references | Raw excerpts, anchors and candidate identities |
| local_import_state | Explicit source records; absence is unknown |
| pdf_digest | Metadata, short abstract/body preview and separate text_file |
| pdf_label_discrepancies | PDF versus paired metadata alerts |
| citation_evidence.json: seeds / candidates | S1..Sn / C1..Cn, ranks, structural roles and signals |
| traces | All reached nodes by hop, core and low-signal groups |
| paths / directed_paths | Mixed / directional shortest routes, bounded by max_hops |
| citation_edges.json | Verified directed edge sidecar |
| initial_draft.json | Initial checkpoint; not a final agent result |
| audit_report.json | Validity, JSONPath errors and warnings |

Anchors: file, locator, optional verbatim excerpt. Traversal forward_edge means follows citing -> cited (backward discovery); reverse_edge means follows cited -> citing (forward discovery). Import states: already_imported, explicit_not_imported, conflicting_local_records, unknown.
