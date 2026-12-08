# Minimal call

Copy minimal_input_case.json to the isolated /input/case.json. It contains an illustrative two-work graph.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/compile_workspace.py
```

Inspect the valid initial draft; minimal_output_result.json illustrates the expected shape. Write /app/work/reviews.json:

```json
{"reviews":{"C1":{"reason":"The graph establishes an illustrative direct reference; method details are unavailable."}},"uncertainty_notes":["Synthetic example; scientific content unavailable."]}
```

```sh
python -I -X utf8 /skills/weekly-skill/scripts/tracer_sdk.py apply
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```
