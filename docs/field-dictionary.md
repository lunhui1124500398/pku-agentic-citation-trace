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
| citation_evidence.json: seeds / candidates | S1..Sn / C1..Cn, ranks, preferred anchored path (or null), structural roles and signals |
| traces | All reached nodes by hop, core and low-signal groups, expanded works and deferred terminal stubs |
| paths / directed_paths | Mixed / directional shortest routes, bounded by max_hops |
| citation_edges.json | Verified directed edge sidecar |
| initial_draft.json | Initial checkpoint; not a final agent result |
| audit_report.json | Validity, completion_ready, JSONPath errors, unmapped_required_paths, unreviewed_pdf_files and unreviewed_core_ids |
| synthesis_meta.json | Runtime provenance of synthesized required placeholders and completion readiness |
| selected_candidates | Rich selected candidate records; identifier-only stubs default uncertain |
| source_paths.json | Runtime-only logical file to actual source lookup |
| extraction_diagnostics | Empty extraction files, top-level keys and unresolved reference samples |
| update_history / change_records | Verified graph operations and review lifecycle |
| tracking_ablation | Case-internal structured, multihop, unstructured, version, parallel and verified-review gains |

Anchors: file, locator, optional verbatim excerpt. Traversal forward_edge means follows citing -> cited (backward discovery); reverse_edge means follows cited -> citing (forward discovery). Import states: already_imported, explicit_not_imported, conflicting_local_records, unknown.
