# Minimal call

Copy minimal_input_case.json to the isolated /input/case.json. It contains an illustrative two-work graph.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/compile_workspace.py
```

Read case.json, task.md and review_brief.md, then inspect the Action Checklist and partial checkpoint. bespoke_analysis and count require semantic mapping; the initial checkpoint stays partial; minimal_output_result.json illustrates the expected shape. Write /app/work/review.json:

```json
{"verified_updates":{},"contract_overrides":{"bespoke_analysis":"The retained illustrative graph contains one directed reference; scientific content is unavailable.","count":1},"reviews":{"C1":{"reason":"The graph establishes an illustrative direct reference; method details are unavailable."}},"uncertainty_notes":["Synthetic example; scientific content unavailable."]}
```

```sh
python -I -X utf8 /skills/weekly-skill/scripts/tracer_sdk.py apply
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```

Inspect result.json and report.md. The audit should show valid: true and completion_ready: true after the explicit mapping and review. Further batches can be applied using distinct review files.
