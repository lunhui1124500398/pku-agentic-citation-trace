# Citation Graph Tracer

A portable Harbor Skill for challenge-60a8202d (ARMI:2611.000149v1). It converts organizer-authorized offline literature materials to a source-anchored canonical citation graph, traces both directions, finds structural peers, ranks candidates and supports evidence-based semantic review.

- SKILL.md: Agent protocol and runtime contract
- scripts/: case/schema I/O, loaders, identity resolution, analysis, pipeline, validator, self-test
- config/: adjustable search and merge defaults
- references/: identity and edge/path definitions
- docs/: methods and limits
- examples/: synthetic invocation and illustrative output only

Quick local run (replace paths with actual input and separate work/output directories):
```sh
python scripts/citation_pipeline.py init --case input/case.json --task input/task.md --input-root input --work work --output run_output
python scripts/citation_pipeline.py trace --work work
python scripts/citation_pipeline.py finalize --work work
python scripts/validate_result.py --work work
python scripts/self_test.py
```
Review important candidates per SKILL.md before finalizing. No network, keys, author-machine paths or prepared official answers. Uses Python standard library; optional PDF text tools. Results are bounded by the supplied input, not a claim of exhaustive global search. GitHub link is recorded in GITHUB_URL.txt.
