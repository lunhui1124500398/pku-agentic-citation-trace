"""Portable CLI; init saves partial before any expensive work."""
import argparse, json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from case_io import read,write,adapt,validate,contract
from graph_loader import Loader, doi, digest
from entity_resolver import resolve
from graph_analyzer import seed_ids,analyze

BASE=Path(__file__).resolve().parent.parent
def settings(work):
    return {**read(BASE/"config/trace_defaults.json",{}),**read(work/"trace_config.json",{})}
def result_base(case):
    return {"case_id":case.get("case_id",case.get("id","unknown")),"status":"partial","sources":[],"uncertainty":["Offline local snapshot only; no claims of comprehensive coverage, global novelty, latest publication or live availability."],"change_records":[],"change_log":[]}

def clipped(text,limit):
    return text.encode("utf-8")[:limit].decode("utf-8","ignore")
def brief(path,lines,limit):
    path.write_text(clipped("\n".join(lines)+"\n",limit),encoding="utf-8",newline="\n")
def scan(root,work,deadline):
    raw=Loader(root,deadline).load()
    pdfs=raw.pop("pdf_digest",[])
    directory=work/"pdf_texts";directory.mkdir(parents=True,exist_ok=True)
    for d in pdfs:
        name=digest(d["file"])+".txt"
        pages=d.pop("text")
        (directory/name).write_text("\n".join(f"--- page:{i} ---\n{page}" for i,page in enumerate(pages,1)),encoding="utf-8",newline="\n")
        d["text_file"]="pdf_texts/"+name
    write(work/"pdf_digest.json",pdfs);write(work/"raw_graph.json",raw)
    return raw
def task_text(r):
    try:return Path(r["task"]).read_text(encoding="utf-8-sig")
    except OSError:return ""
def corpus_brief(work,case,graph,seeds,unresolved,inventory):
    title_lines=["# Corpus brief","Required contract fields: "+", ".join(contract(case).get("required",[])),
           "Detected seeds: "+("; ".join((graph["nodes"][k]["title"] or k)+" ("+k+")" for k in seeds) or "none"),
           "Unresolved: "+str(unresolved)]
    lines=[clipped("\n".join(title_lines),800),"## Files (full listing: inventory.json)"]
    listing="\n".join(f"- {x['file']} ({x['bytes']} bytes)" for x in inventory)
    lines.append(clipped(listing,1100))
    lines += ["## PDF content digest (full details: pdf_digest.json; actual extraction, heuristic titles flagged separately)"]
    pdfs=read(work/"pdf_digest.json",[])
    per=max(180,(5900-len("\n".join(lines).encode("utf-8")))//max(1,len(pdfs)))
    for d in pdfs:
        header=f"- {clipped(d['file'],65)} | {d['method']} | {clipped(d['title'],75)} | DOI {d['doi']} | {d['text_file']}"
        preview=max(20,(per-len(header.encode("utf-8"))-23)//2)
        lines.append(f"{header}\nAbstract: {clipped(d['abstract'],preview)}\nBody: {clipped(d['body_excerpt'],preview)}")
    if not pdfs:lines.append("No PDF supplied.")
    brief(work/"corpus_brief.md",lines,6000)
def agent_brief(work,a,graph):
    lines=["# Agent brief","Review actual paper content (pdf_digest.json, pdf_texts/), not domain labels.","## Seeds"]
    pdf_methods={x["file"]:x["method"] for x in read(work/"pdf_digest.json",[])}
    for n in a["seeds"]:
        pdfs=[x["file"]+" ("+pdf_methods.get(x["file"],"metadata")+")" for x in n["sources"] if x["file"].lower().endswith(".pdf")]
        lines.append(f"- {n['short_id']} {n['title']} | {n['doi']} | versions: {', '.join(sorted({v['doi'] for v in n['versions'] if v['doi']}))} | PDF: {', '.join(sorted(set(pdfs))) or 'not linked'}")
    lines += ["## Ranked candidates","ID | title | hop/direction | roles | co/coupling | path | context | flags/conflicts | import","---|---|---|---|---|---|---|---|---"]
    labels={n["id"]:n["short_id"] for n in a["seeds"]+a["candidates"]}
    def lab(k):return labels.get(k,k[:40])
    for n in a["candidates"][:25]:
        hops=(n.get("path") or {}).get("hops",[])
        path=" ".join(lab(h["from"])+(" -> " if h["traversal"]=="forward_edge" else " <- ")+lab(h["to"]) for h in hops)
        contexts=[x for h in hops for x in h["contexts"]]
        ctx=(contexts[0]["locator"]+" "+contexts[0].get("excerpt","")[:65]) if contexts else "-"
        co=max((x["co_citation_count"] for x in n["signals"]),default=0);bc=max((x["coupling_count"] for x in n["signals"]),default=0)
        cells=[n["short_id"],clipped(n["title"] or n["id"],60),f"{n['hop']}/{n['direction']}",clipped(",".join(n["roles"]),35),f"{co}/{bc}",clipped(path,45),clipped(ctx,45),clipped(",".join(n["warnings"]+list(n["conflicts"])) or "-",28),n["import_status"]]
        lines.append(" | ".join(x.replace("|","/").replace("\n"," ") for x in cells))
    merged=[x for x in graph["identity_clusters"] if x["merge_evidence"]]
    conflicts=[x for x in graph["identity_clusters"] if x["conflicts"]]
    lines+=["## Identity and ambiguity",f"Merged clusters: {len(merged)}; conflicts: {len(conflicts)}; ambiguous connections: {len(a['ambiguous_connections'])}. See graph.json / traced_candidates.json for full evidence."]
    for x in conflicts[:3]:lines.append(f"- {lab(x['canonical_work_id'])}: {', '.join(x['conflicts'])}")
    for e in a["ambiguous_connections"][:3]:lines.append(f"- {lab(e['source'])} -- {lab(e['target'])} (direction unknown)")
    template=["## Review template (edit reason and selection; anchors auto-bind)","```json",json.dumps({"decisions":{n["short_id"]:{"selection":"uncertain","reason":"Review actual content"} for n in a["candidates"][:3]}},ensure_ascii=False),"```"]
    lines=clipped("\n".join(lines),8000-len("\n".join(template).encode("utf-8"))-3).splitlines()
    brief(work/"agent_brief.md",lines+template,8000)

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
    extracted=scan(root,work,time.monotonic()+settings(work)["trace_budget_seconds"])
    graph=resolve(extracted,settings(work))
    seeds,unresolved=seed_ids(graph,case,settings(work),task_text({"task":args.task}))
    corpus_brief(work,case,graph,seeds,unresolved,inventory)
    print(json.dumps({"status":"partial","files":len(inventory),"case_id":raw["case_id"]}))
def get_runtime(args):
    work=Path(args.work);r=read(work/"runtime.json")
    if not r:raise SystemExit("Run init first.")
    return work,Path(args.output or r["output"]),Path(r["input_root"]),read(r["case"],{}),r
def trace(args):
    work,out,root,case,r=get_runtime(args)
    c=settings(work)
    left=max(1,c["trace_budget_seconds"]-(time.time()-r["started"]))
    raw=read(work/"raw_graph.json") or scan(root,work,time.monotonic()+left)
    graph=resolve(raw,c)
    write(work/"graph.json",graph)
    seeds,unresolved=seed_ids(graph,case,c,task_text(r))
    analysis=analyze(graph,seeds,c)
    analysis["unresolved_seeds"]=unresolved
    write(work/"traced_candidates.json",analysis)
    write(work/"network_summary.json",{**analysis["network_summary"],"traces":analysis["traces"],"roles":analysis["roles"],"issues":graph["issues"],"unresolved_seeds":unresolved})
    agent_brief(work,analysis,graph)
    finalize(args)
def aliases_for(res):
    candidates=res.get("candidates",[])
    seeds=res.get("seeds",[])
    selected=res.get("selected_candidates",[])
    paths=res.get("paths",[])
    edges=res.get("edges",[])
    return {
      **{k:candidates for k in ("candidate_papers","recommended_papers","candidate_works","related_papers","ranked_candidates","ranked_results","literature_candidates","search_results","results","papers","records","related_work","candidate_set","ranked_papers","retrieved_records","deduped_records","candidate_list","search_candidates")},
      **{k:selected for k in ("selected_papers","included_papers","core_papers","final_candidates","filtered_results","screened_results")},
      **{k:seeds for k in ("seed_papers","seed_works","seed_records")},
      **{k:seeds[0] if len(seeds)==1 else seeds for k in ("seed","seed_paper","seed_work","seed_identity")},"seed_ids":[n["id"] for n in seeds],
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
    candidates=a["candidates"];fatal=[];advisory=list(graph.get("advisory_notes",[]))
    indexes={}
    for n in candidates:
        for key in [n["id"],n["short_id"],n["doi"],*[v["doi"] for v in n["versions"]]]:
            if key:indexes.setdefault(key,set()).add(n["id"])
    supplied=review.get("decisions",{k:v for k,v in review.items() if k!="contract_fields"}) if isinstance(review,dict) else review
    if isinstance(supplied,list):supplied=[(None,d) for d in supplied]
    elif isinstance(supplied,dict):supplied=list(supplied.items())
    else:supplied=[];fatal.append("Invalid review decisions")
    decisions={}
    known_dois={v["doi"] for n in graph["nodes"].values() for v in n["versions"] if v["doi"]}
    from graph_loader import DOI
    for key,d in supplied:
        if not isinstance(d,dict):fatal.append("Invalid review decision");continue
        refs=[x for x in (key,d.get("id"),d.get("short_id"),d.get("canonical_work_id"),d.get("doi")) if x]
        hits=[indexes.get(str(x),indexes.get(doi(x),set())) for x in refs]
        if not hits or any(len(h)!=1 for h in hits) or len(set.union(*hits))!=1:
            fatal.append("Review rejected: unknown/conflicting candidate identifier");continue
        ident=next(iter(hits[0]))
        if d.get("selection") not in ("include","exclude","uncertain") or not str(d.get("reason","")).strip():
            advisory.append("Review ignored: invalid selection or empty reason");continue
        if any(doi(m.group()) not in known_dois for m in DOI.finditer(str(d.get("reason","")))):
            fatal.append("Review rejected: invented DOI in reason");continue
        decisions[ident]=d
    if not isinstance(review,dict):review={}
    screening=[]
    for n in candidates:
        d=decisions.get(n["id"],{})
        if not isinstance(d,dict):d={}
        choice=d.get("selection")
        if choice in ("include","exclude","uncertain"):
            n["selection"]=choice
            n["agent_interpretation"]=str(d.get("reason",""))[:1500]
            anchors=list(n["sources"])
            for h in (n.get("path") or {}).get("hops",[]):anchors+=h["evidence"]+h["contexts"]
            explicit=d.get("evidence")
            if explicit and (not isinstance(explicit,list) or any(x not in anchors for x in explicit)):
                # A paraphrased anchor is never emitted; reject invented edge/DOI payloads.
                if any(not isinstance(x,dict) or any(k in x for k in ("doi","source","target","relation","canonical_work_id")) or not any(x.get("file")==a.get("file") and x.get("locator")==a.get("locator") for a in anchors) for x in (explicit if isinstance(explicit,list) else [explicit])):
                    fatal.append("Review rejected: unsupported structured evidence")
                    n["selection"]="uncertain"
                advisory.append(f"{n['short_id']}: review evidence replaced by verified anchors")
                explicit=None
            n["review_evidence"]=explicit or anchors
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
    fatal.extend(graph.get("warnings",graph["issues"]))
    if not a["seeds"]:fatal.append("No unambiguous seed identified")
    if a["unresolved_seeds"]:fatal.append("One or more requested seeds not resolved")
    if not any(e["relation"]=="cites" for e in graph["edges"]) or not candidates:
        fatal.append("Empty directed retained graph or candidate set")
    elif not any(n.get("path") for n in candidates):
        fatal.append("No verified citation path from a requested seed")
    for seed in a["seeds"]:
        if not any(e["relation"]=="cites" and e["target"]==seed["id"] for e in graph["edges"]):
            advisory.append(f"{seed['short_id']}: no retained incoming citation link; forward coverage unknown")
        if not any(e["relation"]=="cites" and e["source"]==seed["id"] for e in graph["edges"]):
            advisory.append(f"{seed['short_id']}: no retained outgoing reference link; backward coverage unknown")
    if not decisions:advisory.append("Automatic structural selection is provisional; semantic review not supplied.")
    if time.time()-r["started"]>settings(work)["finalize_budget_seconds"]:advisory.append("Finalize time target exceeded.")
    result["fatal_issues"]=fatal;result["advisory_notes"]=advisory
    result["uncertainty"] += [str(x) for x in fatal+advisory]
    result["status"]="partial" if fatal else "success"
    # Only source-backed data may enter main payload; review contract_fields for explanatory text, not new entities.
    extras=review.get("contract_fields",{})
    if isinstance(extras,dict):
        for k,v in extras.items():
            if k in result:continue
            if isinstance(v,str):
                if any(doi(m.group()) not in known_dois for m in DOI.finditer(v)):
                    fatal.append("Review rejected: unknown DOI in contract text");continue
                result[k]=v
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
    if fatal:result["status"]="partial"
    for issue in fatal:
        if str(issue) not in result["uncertainty"]:result["uncertainty"].append(str(issue))
    adapted,missing=adapt(result,case,aliases_for(result))
    if missing:
        msg="Contract fields require semantic mapping: "+", ".join(sorted(missing));fatal.append(msg);result["uncertainty"].append(msg)
        result["status"]="partial"
        adapted,_=adapt(result,case,aliases_for(result))
    errors=validate(adapted,contract(case))
    if errors:
        result["status"]="partial";msg="Contract schema mismatch: "+"; ".join(errors[:20]);fatal.append(msg);result["uncertainty"].append(msg)
        adapted,_=adapt(result,case,aliases_for(result))
    write(out/"result.json",adapted)
    write(out/"citation_edges.json",graph["edges"])
    report=["# Citation trace (offline)","",f"Status: {adapted.get('status',result['status'])}","",f"Seeds: {len(a['seeds'])}; candidates: {len(candidates)}; selected: {len(selected)}","",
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
    print(json.dumps({"status":adapted.get("status",result["status"]),"candidates":len(candidates),"seeds":len(a["seeds"]),"schema_errors":errors,"unmapped_contract_fields":missing},ensure_ascii=False))
def main():
    p=argparse.ArgumentParser();p.add_argument("command",choices=["init","trace","finalize"])
    p.add_argument("--case",default="/input/case.json");p.add_argument("--task",default="/input/task.md");p.add_argument("--input-root",default="/input");p.add_argument("--work",default="/app/work");p.add_argument("--output")
    args=p.parse_args()
    if args.command=="init" and not args.output:args.output="/app/output"
    globals()[args.command](args)
if __name__=="__main__":main()
