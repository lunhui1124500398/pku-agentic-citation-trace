"""Validate the contract and independently replay source extraction and identity mapping."""
import argparse,json,time
from pathlib import Path
import sys
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from case_io import read,contract,validate,write
from graph_loader import Loader
from entity_resolver import resolve
from citation_pipeline import settings

def check(result,case,graph,edges=None):
    errors=validate(result,contract(case));nodes=graph["nodes"]
    for k in contract(case).get("properties",{}):
        if k not in result:errors.append("missing contract field: "+k)
    if result.get("case_id")!=case.get("case_id",case.get("id","unknown")):errors.append("case_id mismatch")
    allowed={(e["source"],e["target"],e["relation"]):e for e in graph["edges"]}
    known_doi={n["doi"] for n in nodes.values()}|{v["doi"] for n in nodes.values() for v in n["versions"]}
    known_anchors={json.dumps(a,sort_keys=True) for n in nodes.values() for a in n["sources"]}
    known_anchors|={json.dumps(a,sort_keys=True) for e in graph["edges"] for a in e["evidence"]+e["contexts"]}
    def walk(v,p):
        if isinstance(v,list):
            for i,x in enumerate(v):walk(x,f"{p}[{i}]")
        if not isinstance(v,dict):return
        if "source" in v and "target" in v and "relation" in v:
            key=(v["source"],v["target"],v["relation"])
            if key not in allowed:errors.append(p+": unsupported edge or reversed direction")
            else:
                for field in ("evidence","contexts"):
                    if field=="evidence" and not v.get(field):errors.append(p+": missing edge evidence")
                    for a in v.get(field,[]):
                        if a not in allowed[key][field]:errors.append(p+": unverified "+field)
            if "traversal" in v and "from" in v and "to" in v:
                pair=(v["from"],v["to"])
                expected=key[:2] if v["traversal"]=="forward_edge" else key[:2][::-1]
                if pair!=expected:errors.append(p+": path direction mismatch")
        cid=v.get("canonical_work_id")
        if cid and cid not in nodes:errors.append(p+": invented canonical work")
        if isinstance(v.get("doi"),str) and v["doi"] and v["doi"] not in known_doi:errors.append(p+": unknown DOI")
        if cid in nodes:
            if isinstance(v.get("sources"),list) and v["sources"] and any(a not in nodes[cid]["sources"] for a in v["sources"]):errors.append(p+": source does not support this work")
            for field in ("doi","title","year","authors"):
                if field in v and v[field]!=nodes[cid][field]:errors.append(p+": unsupported "+field)
        if "file" in v and "locator" in v and json.dumps(v,sort_keys=True) not in known_anchors:
            # Import anchors are recorded even without a corresponding node.
            if v not in [i["source"] for i in graph["imports"]+graph.get("requests",[])]:errors.append(p+": unknown source anchor")
        if isinstance(v.get("hops"),list) and "seed" in v and "target" in v:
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
    # Standard candidate arrays must identify a replayed canonical work.
    for key in ("nodes","seeds","candidates","selected_candidates","candidate_papers","ranked_candidates","ranked_results","selected_papers"):
        items=result.get(key)
        if isinstance(items,list):
            for i,item in enumerate(items):
                if not isinstance(item,dict):continue
                ident=item.get("canonical_work_id",item.get("id"))
                if ident not in nodes:errors.append(f"{key}[{i}]: missing or unknown canonical identity")
                elif "sources" in item and not item["sources"]:errors.append(f"{key}[{i}]: empty source evidence")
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
    report=check(result,case,graph,read(out/"citation_edges.json"))
    if any("scan time bound" in str(x) for x in graph["issues"]):
        report["valid"]=False;report["errors"].append("source replay incomplete: time bound")
    write(out/"validation.json",report);print(json.dumps(report,ensure_ascii=False));raise SystemExit(0 if report["valid"] else 1)
if __name__=="__main__":main()
