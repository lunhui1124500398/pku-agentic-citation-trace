---
name: citation-graph-tracer
description: "Offline citation tracing, version resolution, scientific review, import reconciliation and verified contract assembly. 离线引文追踪、版本消歧、科学审阅、增量导入核对与契约合成。"
---

# Citation graph tracer v5

Evidence comes from retained local files. Arrows run citing -> cited. Missing evidence means unknown.

## 1. Compile the workspace

```sh
python -I -X utf8 /skills/weekly-skill/scripts/compile_workspace.py
```

The compiler publishes a complete contract-shaped checkpoint with status partial, report.md, citation_edges.json, /app/work/review_brief.md and page-marked pdf_texts/*.txt. With a renderer available it also produces citation_lineage.png, .pdf and .svg. Unsatisfied contract constraints are recorded in /app/work/audit_report.json.

## 2. Read the evidence

Read /input/case.json, /input/task.md and /app/work/review_brief.md. Inspect targeted pages for all core and local PDF works, including disconnected papers, unresolved references and extraction gaps. Use facts.json and citation_evidence.json for exact anchors, directed paths, versions and import states. Structural scientific roles are review hypotheses.

## 3. Write one review and apply

Write /app/work/review.json using S1/C1, DOI or canonical ID. Add scientific decisions supported by methods, results and citation contexts.

```json
{
  "verified_updates": {},
  "reviews": {"C1": {"selection": "include", "scientific_role": "method origin", "reason": "Specific source-supported finding"}},
  "contract_overrides": {},
  "uncertainty_notes": [],
  "report_notes": ""
}
```

Verified updates support set_seeds, add_nodes, add_verified_edges, merge_works, split_works and set_import_state. Supply file, locator (page:N for a PDF) and verbatim_quote for additions, edges, merges and import states. Use existing member IDs for splits. Quotes must occur in the actual source and ground the requested entities and relation.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/tracer_sdk.py apply
```

The SDK re-traces and audits the updated graph transactionally. Resolved seeds and directed edges promote the result to success, with change_records and tracking_ablation. Contract overrides support top-level keys, dotted paths, JSON Pointers and {"from_result": "/path"} references.

For custom Python shaping, import WorkspaceSDK from /skills/weekly-skill/scripts, call draft_result(), inspect work(), path(), edges() and import_state(), and submit through save_result().

## 4. Confirm

```sh
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```

Require valid: true and exit 0. Correct hard JSONPath errors and address warnings. Development metrics describe retained snapshots.
