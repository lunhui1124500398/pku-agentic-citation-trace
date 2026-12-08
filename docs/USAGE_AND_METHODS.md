# Usage and methods

## Extract

```sh
python -I -X utf8 /skills/weekly-skill/scripts/extract_fact_pack.py --case /input/case.json --task /input/task.md --input-root /input --work /app/work --output /app/output
```

The extractor inventories local resources and writes an honest initial partial result if none exists. It handles retained citation snapshots, explicit directed edges, node/reference maps, structured metadata and PDFs. Citation edges always run from citing work to cited work. Unlabeled adjacency and ambiguous citation lists stay separate. The PDF reader tries plain pdftotext, fitz, pypdf, layout pdftotext, limited two-page OCR and PDF Info. Full text is page marked and capped at 80,000 characters in separate files. Abstracts are attached to resolved PDF nodes. Reference entries are matched using explicit identifiers, normalized titles or compatible author/year/title terms. Short inline contexts and page anchors support interpretation.

Identity clusters retain exact identifier matches, compatible preprint/published variants, observed versions and source evidence. Same-title different-author papers and correction/retraction notices are treated conservatively. A paired metadata/PDF discrepancy is a review alert. Local import state is inferred solely from explicit records.

## Compute

```sh
python -I -X utf8 /skills/weekly-skill/scripts/run_citation_engine.py --work /app/work --output /app/output
```

Set explicit seeds or focus terms in trace_config.json when needed. Directional BFS follows outgoing references for backward discovery and incoming citations for forward discovery, recording accepted/pruned layers and stop reasons. A separate mixed BFS records the shortest observed path for each reachable work, with the direction of traversal and the underlying citation orientation. Co-citation intersects incoming citer sets; coupling intersects outgoing reference sets. Jaccard divides the intersection by the union. Supporter identities are retained. Shared author/institution and lexical title/abstract similarity supply supplementary signals. Structural roles are hypotheses for agent review.

## Synthesize

Read the actual case and task, then produce build_result.py as in SKILL.md. Import only the needed deterministic structures and shape them to each exact nested schema. Review each core PDF or paper, including disconnected works. Record source-supported scientific roles, relevance, genuine uncertainty, and explicit local import evidence. Render any additional target artifact requested by the case. Keep generated full text apart from JSON.

## Audit

```sh
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py --case /input/case.json --work /app/work --output /app/output
```

Reads the fact pack and exact result; checks schema, observed identifiers, directed edges, hop consistency, source/page locators and overclaims. The audit writes only audit_report.json in work and emits diagnostics and an exit code. Repair the agent builder and rerun.
