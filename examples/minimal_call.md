# 示例调用 — example_only: true
示意输出（非正式评测结果）。Create a separate input directory, copy minimal_input_case.json to input/case.json, and create input/task.md containing "Trace the synthetic illustrative seed." From the skill root:
```sh
python scripts/citation_pipeline.py init --case input/case.json --task input/task.md --input-root input --work work --output run_output
python scripts/citation_pipeline.py trace --work work
python scripts/citation_pipeline.py finalize --work work
python scripts/validate_result.py --work work
```
Actual canonical IDs are generated from input records. The accompanying minimal_output_result.json is abbreviated illustrative output, not an evaluation result or a literal validator fixture.