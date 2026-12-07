# Limitations and error handling

- Offline snapshot coverage only: citing-work records may be missing even when counts are nonzero. A missing forward snapshot is unknown coverage, never proof of zero citations. Counts, retained graph and full bibliographies may disagree. No live availability, novelty or latest-paper claims.
- PDF extraction is optional and imperfect: plain Poppler text often preserves columns better than layout text; extraction order and page content still differ by tool. Scanned/encrypted/image-only files need OCR or author-supplied text outside this Skill; no OCR bundled. Literal Info title is not verified body content. Heuristic title, wrapped citations, headings, author-year parsing and DOI scan can miss entries. Page excerpts are extracted text, not reconstructed quotations.
- Homonyms: same title is insufficient when authors differ; first-surname collisions and incomplete author/year metadata may still prevent identification. Strong title/first-author/year thresholds intentionally miss substantially renamed preprints. Notice/retraction records remain separate from original works except exact identity; no inference of retraction from neighboring notice.
- Structural ranking/roles are local hypotheses; topical or author overlap alone is weak. No relevance or causal guarantee, no invented direction for generic adjacency, no inference of import state from absence.
- JSON Schema support covers common type, enum, const, refs/combinators, required, properties, arrays, basic string/numeric constraints. Complex keywords or semantic constraints require review; unknown required fields remain explicit missing. Schema-valid does not establish scientific correctness.
- Time targets are cooperative; a large corpus, extractor timeout or incomplete scan may limit replay. Init saves partial first. Keep work separate from input; rerun init if input changes.

| Situation | Handling | Status impact |
|---|---|---|
| No/ambiguous seed; requested seed unresolved | Inspect actual records and configure seed | Fatal; partial |
| Empty graph/candidate evidence | Explain local lack; no fabricated records | Fatal; partial |
| Parse error, ambiguous endpoint, scan bound | Record source warning; repair/replay where possible | Fatal; partial |
| Non-seed PDF heuristic, unresolved reference, no PDF text with adequate graph | Keep advisory, inspect actual PDF when possible | Advisory; no automatic downgrade |
| Unlabeled adjacency, absent forward response, missing local import state | Preserve ambiguity or unknown | Advisory |
| Optional unmapped property | Omit | None |
| Required unmapped property/schema error | Map verified field or honest gap | Fatal; partial |
| Review omitted exact anchors | Auto-bind node/hop anchors | None |
| Paraphrased evidence with known location | Replace with exact anchor and note | Advisory |
| Unknown candidate/DOI or invented structured evidence | Reject review record; no injected entity | Fatal; partial |
| Reversed/fabricated edge, fabricated DOI, replay/schema failure | Validator fails; fix or retain partial with failure reported | Fatal |
