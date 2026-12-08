# Minimal call

Use minimal_input_case.json as the local case.json in an isolated input directory. The IDs and scientific descriptions are illustrative.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/extract_fact_pack.py --case /input/case.json --input-root /input
python -I -X utf8 /skills/weekly-skill/scripts/run_citation_engine.py
```

Read both Markdown briefs and the exact schema. In /app/work/build_result.py, load facts.json and citation_evidence.json, copy the observed candidate and edge identities, and write the exact case fields plus a source-supported scientific interpretation. The minimal_output_result.json illustrates the shape.

```python
import json
from pathlib import Path
w, o = Path("/app/work"), Path("/app/output")
f = json.loads((w / "facts.json").read_text(encoding="utf-8"))
t = json.loads((w / "citation_evidence.json").read_text(encoding="utf-8"))
c = t["candidates"][0]
result = {
    "case_id": f["case_id"], "status": "partial",
    "candidates": [{"work_id": c["id"], "title": c["title"],
                    "reason": "The graph establishes an illustrative direct reference; method details are unavailable."}],
    "edges": f["edges"],
    "uncertainty": ["Synthetic example; scientific content unavailable."]
}
(o / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
(o / "report.md").write_text("Illustrative direct citation. Scientific content unavailable.\n", encoding="utf-8")
```

```sh
python -I -X utf8 /app/work/build_result.py
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```
