"""Validate the contract and independently replay source extraction and identity mapping."""
import argparse,json,time
from pathlib import Path
import sys
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from case_io import read,contract,validate,write,status_value
from graph_loader import Loader,doi
from entity_resolver import resolve
from citation_pipeline import settings

def check(result,case,graph,edges=None):
    errors=validate(result,contract(case));nodes=graph["nodes"]
    for k in contract(case).get("required",[]):
        if k not in result:errors.append("missing contract field: "+k)
    if "case_id" in result and result.get("case_id")!=case.get("case_id",case.get("id","unknown")):errors.append("case_id mismatch")
    allowed={(e["source"],e["target"],e["relation"]):e for e in graph["edges"]}
    known_doi={n["doi"] for n in nodes.values()}|{v["doi"] for n in nodes.values() for v in n["versions"]}
    known_anchors=[a for n in nodes.values() for a in n["sources"]]
    known_anchors += [a for e in graph["edges"] for a in e["evidence"]+e["contexts"]]
    known_anchors += [i["source"] for i in graph["imports"]+graph.get("requests",[])]
    by_locator={}
    for a in known_anchors:by_locator.setdefault((a["file"],a["locator"]),[]).append(a)
    def anchor_matches(a,choices):
        if not isinstance(a,dict):return False
        # Contract projection may remove excerpt or rename anchor fields. The
        # exact source locator remains mandatory; present excerpt must match.
        file=a.get("file",a.get("source_file"));loc=a.get("locator",a.get("source_locator",a.get("anchor")))
        return isinstance(file,str) and isinstance(loc,str) and any(x["file"]==file and x["locator"]==loc and ("excerpt" not in a or a["excerpt"]==x.get("excerpt")) for x in choices)
    def ident(v):
        return v.get("canonical_work_id",v.get("canonical_id",v.get("work_id",v.get("paper_id",v.get("id")))))

    def walk(v,p):
        if isinstance(v,list):
            for i,x in enumerate(v):walk(x,f"{p}[{i}]")
        if not isinstance(v,dict):return
        source=v.get("source",v.get("citing_work_id",v.get("citing_id",v.get("citing"))))
        target=v.get("target",v.get("cited_work_id",v.get("cited_id",v.get("cited"))))
        if isinstance(source,str) and isinstance(target,str):
            key=(source,target,v.get("relation","cites"))
            if key not in allowed:errors.append(p+": unsupported edge or reversed direction")
            else:
                for field in ("evidence","contexts"):
                    # If strict schema projects away evidence, the exact replayed
                    # sidecar remains mandatory. Explicit empty evidence is invalid.
                    if field=="evidence" and not v.get(field) and ("evidence" in v or edges is None):
                        errors.append(p+": missing edge evidence")
                    for a in v.get(field,[]):
                        if not anchor_matches(a,allowed[key][field]):errors.append(p+": unverified "+field)
            if "traversal" in v:
                pair=(v.get("from"),v.get("to"))
                expected=key[:2] if v["traversal"]=="forward_edge" else key[:2][::-1]
                if v["traversal"] not in ("forward_edge","reverse_edge") or key[2]!="cites" or pair!=expected:errors.append(p+": path direction mismatch")
        for dk in ("DOI","doi_url"):
            if isinstance(v.get(dk),str) and v[dk]:
                if doi(v[dk]) not in known_doi:errors.append(p+": unknown DOI")
        cid=v.get("canonical_work_id",v.get("canonical_id",v.get("work_id")))
        if cid and (not isinstance(cid,str) or cid not in nodes):errors.append(p+": invented canonical work")
        if not isinstance(cid,str):cid=None
        if isinstance(v.get("doi"),str) and v["doi"] and v["doi"] not in known_doi:errors.append(p+": unknown DOI")
        if cid in nodes:
            if isinstance(v.get("sources"),list) and v["sources"] and any(not anchor_matches(a,nodes[cid]["sources"]) for a in v["sources"]):errors.append(p+": source does not support this work")
            for field in ("doi","title","year","authors"):
                if field in v and v[field]!=nodes[cid][field]:errors.append(p+": unsupported "+field)
        if ("file" in v or "source_file" in v) and any(k in v for k in ("locator","source_locator","anchor")):
            file=v.get("file",v.get("source_file"));loc=v.get("locator",v.get("source_locator",v.get("anchor")))
            if not isinstance(file,str) or not isinstance(loc,str) or not anchor_matches(v,by_locator.get((file,loc),[])):
                errors.append(p+": unknown source anchor")
        if isinstance(v.get("hops"),list) and "seed" in v and "target" in v:
            if "length" in v and v["length"]!=len(v["hops"]):errors.append(p+": incorrect path length")
            cur=v["seed"]
            for h in v["hops"]:
                if h.get("from")!=cur:errors.append(p+": discontinuous path")
                cur=h.get("to")
            if cur!=v["target"]:errors.append(p+": wrong target")
        for k,x in v.items():
            if k not in ("record","observed_request"):walk(x,p+"."+k)
    walk(result,"$")
    if "local_import_state" in result and result["local_import_state"]!=graph["imports"]:errors.append("local import state differs from replay")
    if "search_log" in result and isinstance(result["search_log"],list):
        for item in result["search_log"]:
            if isinstance(item,dict) and "observed_snapshot_requests" in item and item["observed_snapshot_requests"]!=graph.get("requests",[]):errors.append("snapshot request log differs from replay")
    # Some strict contracts expose only DOI/title rather than canonical ID.
    # Resolve those projections to exactly one replayed work; never accept an
    # invented explicitly supplied identifier or metadata inconsistent with it.
    def verify_work(item,p):
        if not isinstance(item,dict):errors.append(p+": expected work object");return
        cid=ident(item)
        if cid is not None:
            if not isinstance(cid,str) or cid not in nodes:errors.append(p+": unknown canonical identity");return
            work=nodes[cid]
        else:
            di=doi(item.get("doi",item.get("DOI",item.get("doi_url",""))))
            title=item.get("title")
            matches=[n for n in nodes.values() if (di and di==n["doi"]) or (not di and title and title==n["title"])]
            if len(matches)!=1:errors.append(p+": missing or ambiguous canonical identity");return
            work=matches[0]
        for key,field in (("doi","doi"),("DOI","doi"),("title","title"),("year","year"),("publication_year","year"),("authors","authors"),("author_list","authors")):
            if key in item and item[key]!=work[field]:errors.append(p+": unsupported "+key)
        if "sources" in item and (not isinstance(item["sources"],list) or not item["sources"] or any(not anchor_matches(a,work["sources"]) for a in item["sources"])):
            errors.append(p+": unsupported or empty source evidence")
    for key in ("nodes","seeds","candidates","selected_candidates","candidate_papers","ranked_candidates","ranked_results","selected_papers","discovered_papers","related_papers","recommended_papers","literature","seed_papers","seed","seed_paper","seed_work","seed_identity"):
        items=result.get(key)
        if isinstance(items,list):
            for i,item in enumerate(items):verify_work(item,f"{key}[{i}]")
        elif isinstance(items,dict):verify_work(items,key)
    if edges is not None:
        walk(edges,"edges")
        if edges!=graph["edges"]:errors.append("edge table differs from replay")
    return {"valid":not errors,"errors":errors,"replayed_nodes":len(nodes),"replayed_edges":len(allowed),"scope":"structured fields and source replay; free-text scientific interpretation requires human/Agent review"}
def main():
    p=argparse.ArgumentParser();p.add_argument("--work",default="/app/work");p.add_argument("--output");p.add_argument("--input-root");p.add_argument("--case")
    args=p.parse_args();w=Path(args.work);r=read(w/"runtime.json",{})
    root=args.input_root or r.get("input_root","/input");case=read(args.case or r.get("case","/input/case.json"),{})
    out=Path(args.output or r.get("output","/app/output"));result=read(out/"result.json",{})
    remaining=max(1,890-(time.time()-r.get("started",time.time())))
    graph=resolve(Loader(root,time.monotonic()+remaining).load(),settings(w))
    sidecar=read(out/"citation_edges.json")
    report=check(result,case,graph,sidecar)
    if sidecar is None:
        report["valid"]=False;report["errors"].append("missing replay edge sidecar")
    if any("scan time bound" in str(x) for x in graph["issues"]):
        report["valid"]=False;report["errors"].append("source replay incomplete: time bound")
    if not report["valid"] and isinstance(result,dict) and "status" in result:
        result["status"]=status_value("partial",contract(case).get("properties",{}).get("status",{}))
        if isinstance(result.get("uncertainty"),list):result["uncertainty"].append("Replay validation failed; see validation.json.")
        if isinstance(result.get("fatal_issues"),list):result["fatal_issues"].append("Replay validation failed.")
        write(out/"result.json",result)
    write(out/"validation.json",report);print(json.dumps(report,ensure_ascii=False));raise SystemExit(0 if report["valid"] else 1)
if __name__=="__main__":main()
