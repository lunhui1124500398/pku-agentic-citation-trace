"""Offline ablation on retained public metadata; no official evaluation claim."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import hashlib
import itertools
import json
import tempfile
import time
from contract_tools import read, write
from extract_fact_pack import extract, doi, fingerprint
from run_citation_engine import run

BASE=Path(__file__).resolve().parent.parent
SEED="10.1038/s41586-021-03819-2"
# Fixed paper-level labels from the two snapshots, independent of resolver output.
VERSIONS=[
    ("10.1101/2021.08.15.456425","10.1038/s41592-022-01488-1"),
    ("10.1101/2022.07.20.500902","10.1126/science.ade2574"),
    ("10.1101/2021.06.14.448402","10.1126/science.abj8754"),
]
CANON=dict(VERSIONS)
def canonical(d):return CANON.get(d,d)
def ratio(n,d):return round(n/d,6) if d else None
def main():
    corpus=BASE/"benchmark/public_dev_corpus"
    cross=read(corpus/"crossref_public_snapshot.json")
    epmc=read(corpus/"europepmc_public_snapshot.json")
    records=cross["message"]["items"]
    observed={doi(x["DOI"]):x for x in records}
    assert SEED in observed and all(x in observed for pair in VERSIONS for x in pair)
    # Independent gold extraction, strictly explicit observed DOI references.
    raw_edges={(doi(x["DOI"]),doi(r.get("DOI"))) for x in records for r in x.get("reference",[]) if doi(r.get("DOI"))}
    gold={(canonical(s),canonical(t)) for s,t in raw_edges if canonical(s)!=canonical(t)}
    backward={t for s,t in gold if s==SEED}
    forward={s for s,t in gold if t==SEED}
    parallel={s for s,t in gold if t in backward and s not in backward|forward|{SEED}}
    parallel|={t for s,t in gold if s in forward and t not in backward|forward|{SEED}}
    # Co-citation/coupling labels restricted to named corpus works (not bare stubs).
    named={canonical(x) for x in observed}
    parallel &= named
    relevant=backward|forward|parallel
    expected_pairs={frozenset(x) for x in VERSIONS}
    def metrics(ranked,edges,paths,pairs):
        found=set(ranked);tp=len(pairs&expected_pairs)
        precision=ratio(len(set(ranked[:5])&relevant),len(ranked[:5]))
        return {"backward_recall":ratio(len(found&backward),len(backward)),
                "forward_recall":ratio(len(found&forward),len(forward)),
                "parallel_coupled_discovery_recall":ratio(len(found&parallel),len(parallel)),
                "version_merge_f1":ratio(2*tp,len(pairs)+len(expected_pairs)),
                "edge_direction_accuracy":ratio(len(edges&gold),len(edges)),
                "path_explanation_coverage":ratio(len(found&paths),len(found)),
                "precision_at_5":precision,
                "counts":{"candidates":len(found),"directed_doi_edges":len(edges),"version_true_positives":tp,"version_predicted_pairs":len(pairs)}}
    # Same input records for both arms. Move observed seed-directed references into
    # a synthetic response wrapper to test incoming direction, not new edges.
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp);root=base/"input";root.mkdir();work=base/"work";out=base/"output";citing=[];seedrefs=observed[SEED]["reference"]
        for item in records:
            kept=[]
            for ref in item.get("reference",[]):
                if doi(ref.get("DOI"))==SEED:
                    citing.append({"citingPaper":{"DOI":item["DOI"]}})
                else:kept.append(ref)
            item["reference"]=kept
        write(root/"crossref.json",cross);write(root/"europepmc.json",epmc)
        write(root/"seed_response.json",{"DOI":SEED,"references":seedrefs,"citations":citing})
        assert {(doi(x["citingPaper"]["DOI"]),SEED) for x in citing}=={e for e in raw_edges if e[1]==SEED}
        # Baseline: exact normalized-title dedup, backward seed refs only; DOI
        # ordering is deterministic, no relevance signal or forward/coupled search.
        baseline_start=time.perf_counter()
        title_groups={}
        for d,item in observed.items():title_groups.setdefault(fingerprint(item["title"][0]),set()).add(d)
        baseline_pairs={frozenset(p) for g in title_groups.values() for p in itertools.combinations(sorted(g),2)}
        baseline_edges={(SEED,canonical(doi(r.get("DOI")))) for r in seedrefs if doi(r.get("DOI"))}
        baseline_rank=sorted({t for _,t in baseline_edges})
        # Baseline supplies its direct edge as a one-hop explanation.
        baseline=metrics(baseline_rank,baseline_edges,set(baseline_rank),baseline_pairs)
        baseline["runtime_seconds"]=round(time.perf_counter()-baseline_start,6)
        baseline["output_json_bytes"]=len(json.dumps({"ranked":baseline_rank,"edges":sorted(baseline_edges)}).encode("utf-8"))
        write(root/"case.json",{"case_id":"public-development","seed_doi":SEED,"output_contract":{"fields":["case_id","status"]}})
        start=time.perf_counter()
        graph=extract(root/"case.json",root/"task.md",root,work,out)
        result=run(work,out)
        checkpoint=read(out/'result.json')
        assert read(work/'audit_report.json')['valid'],read(work/'audit_report.json')['errors'][:5]
        expected_fields={'case_id','status','sources','uncertainty','change_records','seeds','network_summary','roles',
                         'local_import_state','pdf_label_discrepancies','tracking_ablation','scope','search_log','quality_checks',
                         'traces','backward_trace','forward_trace','screening','ambiguous_identity_pairs','unresolved_references',
                         'related_candidates','excluded_candidates','identity_clusters','edges','candidates','selected_candidates',
                         'paths','directed_paths','nodes'}
        assert checkpoint['status']=='partial' and len(checkpoint)==29 and set(checkpoint)==expected_fields,(expected_fields-set(checkpoint),list(checkpoint))
        assert checkpoint['sources'] and (out/'result.json').stat().st_size<340000
        assert len(json.dumps(checkpoint['local_import_state'],ensure_ascii=False,separators=(',',':')).encode('utf-8'))<6000
        assert all("path" in row and "sources" in row for row in checkpoint["candidates"])
        elapsed=time.perf_counter()-start
        assert not graph["warnings"],graph["warnings"]
        paths_by_id={p["target"]:p for p in result["paths"]}
        nodes=graph["nodes"]
        def ids(k):return {canonical(v["doi"]) for v in nodes[k]["versions"] if v["doi"]}
        ranked=[]
        paths=set()
        for n in result["candidates"]:
            for d in sorted(ids(n["id"])):
                if d not in ranked:ranked.append(d)
                if n["id"] in paths_by_id and all(h["evidence"] for h in paths_by_id[n["id"]]["hops"]):paths.add(d)
        edges={(s,t) for e in graph["edges"] if e["relation"]=="cites" for s in ids(e["source"]) for t in ids(e["target"]) if s!=t}
        pairs={frozenset(p) for n in nodes.values() for p in itertools.combinations(sorted({v["doi"] for v in n["versions"] if v["doi"] in observed}),2)}
        v3=metrics(ranked,edges,paths,pairs)
        assert all(v3[k]==1.0 for k in ('backward_recall','forward_recall','parallel_coupled_discovery_recall','version_merge_f1','edge_direction_accuracy','precision_at_5')),v3
        v3["runtime_seconds"]=round(elapsed,6)
        v3["output_json_bytes"]=(out/"result.json").stat().st_size
        v3["evidence_json_bytes"]=(work/"citation_evidence.json").stat().st_size
        v3["facts_json_bytes"]=(work/"facts.json").stat().st_size
        v3["edge_sidecar_bytes"]=(out/"citation_edges.json").stat().st_size
        report={"development_only":True,"official_evaluation_claim":False,"seed_doi":SEED,
                "dataset":{"crossref_works":len(records),"europepmc_records":len(epmc["resultList"]["result"]),
                           "explicit_doi_edges":len(raw_edges),"canonical_gold_edges":len(gold),
                           "forward_wrapper_edges":len(citing),"sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(corpus.glob("*.json"))}},
                "gold_counts":{"backward":len(backward),"forward":len(forward),"parallel_coupled_named":len(parallel),"version_pairs":len(VERSIONS)},
                "baseline":baseline,"skill_v6":v3,
                "notes":["Snapshot-relative structural relevance, not scientific relevance judgments.","Edge-direction accuracy is conditional on emitted explicit DOI edges; missed edges are reflected by recall.","Path coverage is among DOI-bearing discoveries; baseline direct hops are valid explanations."]}
        write(BASE/"benchmark/dev_benchmark_metrics.json",report)
        print(json.dumps(report,indent=2))
if __name__=="__main__":main()
