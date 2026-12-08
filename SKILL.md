---
name: citation-graph-tracer
description: "Offline citation tracing, version resolution, scientific review, incremental import reconciliation and exact-contract assembly. 离线引文追踪、版本消歧、科学审阅、增量导入核对与精确契约组装。"
---

# Citation graph tracer v6

Use retained local evidence. Arrows run citing -> cited. Missing evidence means unknown.

## 1. Compile a useful partial checkpoint

```sh
python -I -X utf8 /skills/weekly-skill/scripts/compile_workspace.py
```

The compiler saves /app/output/result.json, report.md and citation_edges.json, plus /app/work/review_brief.md, facts.json, citation_evidence.json and page-marked pdf_texts/*.txt. Inspect audit_report.json if an initial schema assertion cannot be satisfied.

## 2. Review inputs and the Action Checklist

Read /input/case.json (the **entire output_contract**), /input/task.md and /app/work/review_brief.md. Its checklist identifies unmapped required JSON paths, unreviewed local PDFs and unreviewed top core candidates.
Inspect targeted pages in pdf_texts/*.txt or original PDFs for **every local PDF and top core candidate**. Review actual methods, datasets, findings, scientific role, version/label conflicts and citation contexts. Include disconnected local works where relevant; explain unrelated or unreadable sources. Use facts.json and citation_evidence.json for exact metadata, paths, sources, versions and import state.

## 3. Supply scientific review and exact custom fields

Write /app/work/review.json. Key reviews by S1/C1, DOI or canonical ID; use stable IDs for later batches. Bind substantive reasons to source anchors. Structural screening is provisional. Identifier-only stubs are uncertain.

```json
{
  "verified_updates": {},
  "reviews": {"C1": {"selection": "include", "scientific_role": "method origin", "reason": "Specific source-supported scientific finding"}},
  "contract_overrides": {},
  "uncertainty_notes": [],
  "report_notes": ""
}
```

Populate **every custom required field** from the actual case contract. contract_overrides supports whole objects/arrays, dotted paths, JSON Pointers and {"from_result":"/path"} references. Explicitly disclose unavailable evidence. Legitimate zero counts and empty lists may be supplied with a reason.
Verified updates support set_seeds, add_nodes, add_verified_edges, merge_works, split_works and set_import_state. Supply file, exact locator and verbatim_quote for grounded additions, edges, merges and import states. For splits use existing member IDs.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/tracer_sdk.py apply --reviews /app/work/review.json
```

Apply distinct batches as needed, reading the refreshed review_brief.md and audit_report.json each time. Valid partial results are saved; audit failures preserve the previous result and detailed diagnostics. Resolve pending required paths until completion_ready is true, or document genuine limits. Review every remaining PDF/core candidate even if completion_ready is already true.
For bespoke nested tables write /app/work/build_result.py: import WorkspaceSDK from /skills/weekly-skill/scripts, call draft_result(), work(), path(), edges(), import_state(), construct the exact schema and submit with save_result(). Explicit partial status is preserved.

## 4. Confirm actual deliverables

Read /app/output/result.json (key fields) and /app/output/report.md. Check that synthetic contract placeholders are resolved and scientific reviews, selected candidates, paths, sources and limitations are present. Honest source-missing data may remain unknown.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```

Expect valid: true and exit 0. Address errors and inspect warnings; completion_ready reports semantic readiness separately from validity. Preserve the best valid partial if source evidence is insufficient. See references/ and docs/ for reusable schemas and methods.
