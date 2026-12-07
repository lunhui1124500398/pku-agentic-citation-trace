"""Portable CLI; init saves partial before any expensive work."""
import argparse, json, sys, time
from pathlib import Path
import sys
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from case_io import read,write,adapt,validate,contract
from graph_loader import Loader
from entity_resolver import resolve
from graph_analyzer import seed_ids,analyze

BASE=Path(__file__).resolve().parent.parent
def settings(work):
    return {**read(BASE/"config/trace_defaults.json",{}),**read(work/"trace_config.json",{})}
def result_base(case):
    return {"case_id":case.get("case_id",case.get("id","unknown")),"status":"partial","sources":[],"uncertainty":["Offline local snapshot only; no claims of comprehensive coverage, global novelty, latest publication or live availability."],"change_records":[],"change_log":[]}

def init(args):
    work,out,root=map(Path,(args.work,args.output,args.input_root))
    case=read(args.case,{})
    work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    raw=result_base(case);raw["uncertainty"].append("Scan not yet completed.")
    write(out/"result.json",adapt(raw,case)[0])
    inventory=[{"file":p.relative_to(root).as_posix(),"bytes":p.stat().st_size} for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()]
    write(work/"runtime.json",{"input_root":str(root),"case":str(args.case),"task":str(args.task),"output":str(out),"started":time.time()})
    write(work/"inventory.json",inventory)
    raw["sources"]=inventory;raw["change_log"]=["Input inventory recorded; extraction pending."];raw["change_records"]=[{"step":"init","detail":"Input inventory recorded; extraction pending."}]
    write(out/"result.json",adapt(raw,case)[0])
    print(json.dumps({"status":"partial","files":len(inventory),"case_id":raw["case_id"]}))
def get_runtime(args):
    work=Path(args.work);r=read(work/"runtime.json")
    if not r:raise SystemExit("Run init first.")
    return work,Path(args.output or r["output"]),Path(r["input_root"]),read(r["case"],{}),r
def trace(args):
    work,out,root,case,r=get_runtime(args)
    c=settings(work)
    left=max(1,c["trace_budget_seconds"]-(time.time()-r["started"]))
    raw=Loader(root,time.monotonic()+left).load()
    write(work/"raw_graph.json",raw)
    graph=resolve(raw,c)
    write(work/"graph.json",graph)
    seeds,unresolved=seed_ids(graph,case,c)
    analysis=analyze(graph,seeds,c)
    analysis["unresolved_seeds"]=unresolved
    write(work/"traced_candidates.json",analysis)
    write(work/"network_summary.json",{**analysis["network_summary"],"traces":analysis["traces"],"roles":analysis["roles"],"issues":graph["issues"],"unresolved_seeds":unresolved})
    finalize(args)
def aliases_for(res):
    candidates=res.get("candidates",[])
    seeds=res.get("seeds",[])
    selected=res.get("selected_candidates",[])
    paths=res.get("paths",[])
    edges=res.get("edges",[])
    return {
      **{k:candidates for k in ("candidate_papers","candidate_works","related_papers","ranked_candidates","ranked_results","literature_candidates","search_results","results","papers","records","related_work","candidate_set","ranked_papers","retrieved_records","deduped_records","candidate_list","search_candidates")},
      **{k:selected for k in ("selected_papers","included_papers","core_papers","final_candidates","filtered_results","recommended_papers","screened_results")},
      **{k:seeds for k in ("seed_papers","seed_works","seed_records")},
      "seed":seeds[0] if len(seeds)==1 else seeds,"seed_ids":[n["id"] for n in seeds],
      "citation_edges":edges,"edge_table":edges,"citation_graph":{"nodes":res.get("nodes",[]),"edges":edges},
      "citation_paths":paths,"path_explanations":paths,"trace_paths":paths,
      "backward_trace":[t for t in res.get("traces",[]) if t["direction"]=="backward"],
      "forward_trace":[t for t in res.get("traces",[]) if t["direction"]=="forward"],
      "related_candidates":[n for n in candidates if "Parallel" in n["roles"]],
      "deduplication":res.get("identity_clusters",[]),"deduplication_records":res.get("identity_clusters",[]),
      "network_roles":res.get("roles",{}),"graph_summary":res.get("network_summary",{}),
      "limitations":res.get("uncertainty",[]),"omissions":res.get("uncertainty",[]),
      "source_evidence":res.get("sources",[]),"evidence":res.get("sources",[]),
      "query_log":res.get("search_log",[]),"search_strategy":res.get("scope",{}),"query_strategy":res.get("scope",{}),"search_scope":res.get("scope",{}),"search_queries":res.get("search_log",[]),"search_iterations":res.get("traces",[]),
      "screening_log":res.get("screening",[]),"iteration_log":res.get("traces",[]),
      "import_state":res.get("local_import_state",[]),"incremental_import":res.get("local_import_state",[]),
      "already_imported":[n for n in candidates if n["import_status"]=="already_imported"],
      "new_candidates":[n for n in candidates if n["import_status"]=="explicit_not_imported"],
      "import_unknown":[n for n in candidates if n["import_status"]=="unknown"],
      "quality_assessment":res.get("quality_checks",{}),"excluded_candidates":[n for n in candidates if n["selection"]=="exclude"],
      "changes":res.get("change_records",res.get("change_log",[])),"change_records":res.get("change_records",res.get("change_log",[])),"quality_checks":res.get("quality_checks",{})}
def finalize(args):
    work,out,root,case,r=get_runtime(args)
    graph=read(work/"graph.json");a=read(work/"traced_candidates.json")
    if not graph or not a:
        print("No traced graph; initial partial retained.");return
    review=read(work/"agent_review.json",{})
    if not isinstance(review,dict):review={}
    candidates=a["candidates"]
    decisions=review.get("decisions",{})
    if isinstance(decisions,list):decisions={d.get("id"):d for d in decisions if isinstance(d,dict)}
    if not isinstance(decisions,dict):decisions={}
    screening=[]
    for n in candidates:
        d=decisions.get(n["id"],{})
        if not isinstance(d,dict):d={}
        choice=d.get("selection")
        if choice in ("include","exclude","uncertain"):
            n["selection"]=choice
            n["agent_interpretation"]=str(d.get("reason",""))[:1500]
            # Evidence supplied by review must equal a known source anchor.
            n["review_evidence"]=[s for s in d.get("evidence",[]) if s in n["sources"] or any(s in h["evidence"] or s in h["contexts"] for h in (n.get("path") or {}).get("hops",[]))]
        elif n["warnings"]:n["selection"]="uncertain"
        elif n["hop"] is not None or any(s["co_citation_count"] or s["coupling_count"] for s in n["signals"]):n["selection"]="include"
        else:n["selection"]="uncertain"
        screening.append({"id":n["id"],"selection":n["selection"],"score":n["score"],"reason":n.get("agent_interpretation",n["relevance_reason"])})
    selected=[n for n in candidates if n["selection"]=="include"]
    result=result_base(case)
    result.update(a)
    result.update({"nodes":list(graph["nodes"].values()),"edges":graph["edges"],"identity_clusters":graph["identity_clusters"],"sources":graph["files"],"local_import_state":graph["imports"],"selected_candidates":selected,"screening":screening,
        "scope":{"mode":"offline","focus_terms":settings(work).get("focus_terms",[]),"max_hops":settings(work)["max_hops"],"question":case.get("research_question",case.get("question","Read task.md"))},
        "search_log":[{"operation":"local material scan","sources":graph["files"],"observed_snapshot_requests":graph.get("requests",[])},{"operation":"resolve then traverse both directions","traces":a["traces"]}],
        "quality_checks":{"method":"independent replay with validate_result.py","unresolved_seeds":a["unresolved_seeds"],"ambiguous_edge_count":a["network_summary"]["ambiguous_edges"]},
        "change_log":["Inventory saved","Source records extracted and canonicalized","Directional traces and local structural signals computed","Review applied to known IDs only" if decisions else "Automatic provisional selection; no semantic review supplied"],
        "change_records":[{"step":"init","detail":"Inventory saved"},{"step":"extract","detail":"Source records extracted and canonicalized"},{"step":"trace","detail":"Directional traces and local structural signals computed"},{"step":"review","detail":"Review applied to known IDs only" if decisions else "Automatic provisional selection; no semantic review supplied"}]})
    result["uncertainty"] += [str(x) for x in graph["issues"]]
    if not a["seeds"]:result["uncertainty"].append("No unambiguous seed identified; set trace_config.json seeds from actual sources and rerun trace.")
    if a["unresolved_seeds"]:result["uncertainty"].append("One or more requested seeds not resolved.")
    if not decisions:result["uncertainty"].append("Automatic structural selection is provisional; method relevance not established by full text.")
    if not candidates:result["uncertainty"].append("No candidates from available records; not evidence of absence globally.")
    if time.time()-r["started"]>settings(work)["finalize_budget_seconds"]:
        result["uncertainty"].append("Finalize time target exceeded; prioritize saving verified partial data.")
    complete_ok=bool(a["seeds"] and not a["unresolved_seeds"] and decisions and not any(any(term in str(x) for term in ("parse error","unavailable","ambiguous or missing","scan time bound","no extractable PDF text","ambiguous endpoint")) for x in graph["issues"]))
    status_enum=contract(case).get("properties",{}).get("status",{}).get("enum")
    success_word="complete" if isinstance(status_enum,list) and "complete" in status_enum and "success" not in status_enum else "success"
    result["status"]=success_word if complete_ok else "partial"
    # Only source-backed data may enter main payload; review contract_fields for explanatory text, not new entities.
    extras=review.get("contract_fields",{})
    if isinstance(extras,dict):
        for k,v in extras.items():
            if k in result:continue
            if isinstance(v,str):result[k]=v
            elif isinstance(v,dict) and isinstance(v.get("from_result"),str):
                # Structured mappings must select existing computed results,
                # never accept arbitrary injected objects or edge records.
                available={**aliases_for(result),**result}
                try:
                    current=available
                    for part in v["from_result"].strip("/").split("/"):
                        key=part.replace("~1","/").replace("~0","~")
                        current=current[int(key)] if isinstance(current,list) else current[key]
                    result[k]=current
                except (IndexError,KeyError,ValueError,TypeError):pass
    adapted,missing=adapt(result,case,aliases_for(result))
    if missing:
        result["uncertainty"].append("Contract fields require semantic mapping: "+", ".join(sorted(missing)))
        result["status"]="partial"
        adapted,_=adapt(result,case,aliases_for(result))
    errors=validate(adapted,contract(case))
    if errors:
        result["status"]="partial";result["uncertainty"].append("Contract schema mismatch: "+"; ".join(errors[:20]))
        adapted,_=adapt(result,case,aliases_for(result))
    write(out/"result.json",adapted)
    write(out/"citation_edges.json",graph["edges"])
    report=["# Citation trace (offline)","",f"Status: {result['status']}","",f"Seeds: {len(a['seeds'])}; candidates: {len(candidates)}; selected: {len(selected)}","",
            "## Seeds"]+[f"- {n['title'] or n['id']} ({n['id']})" for n in a["seeds"]]
    report+=["","## Ranked candidates"]
    for n in candidates:
        report += [f"- {n['rank']}. {n['title'] or n['id']} | {n['selection']} | score {n['score']} | {', '.join(n['roles'])}",
          "  - "+str(n.get("agent_interpretation",n["relevance_reason"])),
          "  - Sources: "+", ".join(s["file"]+"#"+s["locator"] for s in n["sources"][:4])]
        if n.get("path"):
            for h in n["path"]["hops"]:
                report.append("  - "+h["source"]+" cites "+h["target"]+" ("+", ".join(e["file"]+"#"+e["locator"] for e in h["evidence"])+")")
    report+=["","## Stop reasons"]+[f"- {x['seed']} {x['direction']}: {x['stop_reason']}" for x in a["traces"]]+["","## Limits"]+["- "+x for x in result["uncertainty"]]
    (out/"citation_trace_report.md").write_text("\n".join(report)+"\n",encoding="utf-8")
    print(json.dumps({"status":result["status"],"candidates":len(candidates),"seeds":len(a["seeds"]),"schema_errors":errors,"unmapped_contract_fields":missing},ensure_ascii=False))
def main():
    p=argparse.ArgumentParser();p.add_argument("command",choices=["init","trace","finalize"])
    p.add_argument("--case",default="/input/case.json");p.add_argument("--task",default="/input/task.md");p.add_argument("--input-root",default="/input");p.add_argument("--work",default="/app/work");p.add_argument("--output")
    args=p.parse_args()
    if args.command=="init" and not args.output:args.output="/app/output"
    globals()[args.command](args)
if __name__=="__main__":main()
