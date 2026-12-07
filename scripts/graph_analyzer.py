"""Direction-aware BFS, local structural signals and explainable paths."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from collections import defaultdict, deque
from graph_loader import DOI, doi
from entity_resolver import tokens, jaccard, authors, fingerprint

def seed_ids(graph,case,config,task=""):
    keys=("seed","seeds","seed_paper","seed_papers","seed_work","seed_identity","seed_ids","seed_dois","seed_doi","target_paper")
    def find(obj):
        if isinstance(obj,dict):
            for key in keys:
                if obj.get(key):return obj[key]
            for key,val in obj.items():
                if key not in ("output_contract","sources","records","papers","reference_graph"):
                    found=find(val)
                    if found:return found
        elif isinstance(obj,list):
            values=[find(x) for x in obj];values=[v for v in values if v]
            if values:return [x for v in values for x in (v if isinstance(v,list) else [v])]
        return None
    q=config.get("seeds") or config.get("seed_ids") or find(case)
    if not q and task:
        import re
        seed_lines=[line for line in task.splitlines() if re.search(r"\b(?:seed|target paper|starting paper|anchor paper)\b|\u79cd\u5b50|\u76ee\u6807\u8bba\u6587",line,re.I)]
        mentioned={doi(m.group()) for m in DOI.finditer("\n".join(seed_lines))}
        q=sorted(mentioned or {doi(m.group()) for m in DOI.finditer(task)})
        if not q:
            flat=" "+fingerprint(task)+" "
            q=sorted({title for n in graph["nodes"].values() for title in [n.get("title"),*[v["title"] for v in n["versions"]]] if title and len(fingerprint(title).split())>=4 and " "+fingerprint(title)+" " in flat})
    if not isinstance(q,list):q=[q] if q else []
    seeds=[]; unresolved=[]
    for v in q:
        def fields(o):
            if not isinstance(o,dict):return [str(o).strip().lower()], []
            ids=[];titles=[]
            for k,x in o.items():
                if k.lower() in ("doi","id","paperid","canonical_work_id","pmid","pmcid","arxiv","openalex","work_id") and isinstance(x,(str,int)):ids.append(str(x).strip().lower())
                elif k=="title" and isinstance(x,str):titles.append(x)
                elif isinstance(x,dict):
                    sub,ts=fields(x);ids+=sub;titles+=ts
            return ids,titles
        vals,titles=fields(v)
        hits=[]
        for k,n in graph["nodes"].items():
            keys=[k,n.get("doi") or "",*n["aliases"]]
            if any((doi(x) and doi(x) in n["aliases"]) or x in [s.lower() for s in keys] for x in vals):hits.append(k)
        # A stable ID takes precedence over a homonymous title; only fall back
        # to title when no explicit identifier resolved.
        if not hits:
            terms=titles if isinstance(v,dict) else vals
            hits=[k for k,n in graph["nodes"].items() if any(fingerprint(x)==fingerprint(title) for x in terms for title in [n.get("title"),*[v["title"] for v in n["versions"]]] if title)]
        if len(hits)==1:
            if hits[0] not in seeds:seeds.append(hits[0])
        else:unresolved.append({"requested":v,"matches":hits,"reason":"ambiguous" if hits else "not found"})
    return seeds,unresolved

def import_status(items):
    """Classify explicit organizer-local state only; absence is unknown."""
    values=set()
    for item in items:
        r=item["record"]
        for key in ("imported","already_imported","in_library","is_imported"):
            if r.get(key) is True:values.add("already_imported")
            elif r.get(key) is False:values.add("explicit_not_imported")
        for key in ("import_status","local_status","import_state","library_status"):
            v=str(r.get(key,"")).strip().lower().replace(" ","_").replace("-","_")
            if v in ("imported","already_imported","existing","in_library"):values.add("already_imported")
            elif v in ("new","newly_discovered","not_imported","pending_import","not_in_library"):values.add("explicit_not_imported")
    return "conflicting_local_records" if len(values)>1 else next(iter(values),"unknown")

def analyze(graph,seeds,c):
    nodes=graph["nodes"]; out=defaultdict(set); inc=defaultdict(set); adj=defaultdict(list); ed={}
    for e in graph["edges"]:
        a,b=e["source"],e["target"]
        if e["relation"]!="cites":continue
        out[a].add(b);inc[b].add(a);ed[a,b]=e
        adj[a].append((b,e,"forward_edge"));adj[b].append((a,e,"reverse_edge"))
    terms=tokens(c.get("focus_terms","") if isinstance(c.get("focus_terms",""),str) else " ".join(c["focus_terms"]))
    def text(n):return tokens((n.get("title") or "")+" "+(n.get("abstract") or ""))
    def sim(k,s):return jaccard(text(nodes[k]),terms or text(nodes[s]))
    traces=[]; depth={}; direct=set(); roles=defaultdict(set); directions=defaultdict(set)
    for s in seeds:
        direct|=out[s]|inc[s]
        for direction,adjset in (("backward",out),("forward",inc)):
            visited={s};front={s};layers=[];reason="max_hops"
            for hop in range(1,int(c["max_hops"])+1):
                all_new={n for k in front for n in adjset[k]}-visited
                ordered=sorted(all_new,key=lambda k:(-sim(k,s),k))
                accepted=[k for k in ordered if hop==1 or sim(k,s)>=c["branch_similarity"] or not nodes[k].get("title")]
                accepted=accepted[:c["max_nodes_per_layer"]]
                layers.append({"hop":hop,"seen":len(all_new),"accepted":accepted,"pruned":[k for k in ordered if k not in accepted],"accepted_ratio":len(accepted)/len(all_new) if all_new else 0})
                for k in accepted:
                    depth[k]=min(depth.get(k,999),hop)
                    directions[k].add(direction)
                    if direction=="backward":roles[k].add("Foundational" if hop>1 or len(inc[k])>=2 else "Reference")
                    else:roles[k].add("Direct extension candidate" if hop==1 else "Frontier candidate")
                if not all_new:reason="local_graph_boundary";break
                if not accepted or len(accepted)/len(all_new)<c["min_new_ratio"]:reason="low_relevant_yield";break
                visited.update(accepted);front=set(accepted)
            traces.append({"seed":s,"direction":direction,"layers":layers,"stop_reason":reason,"scope":"retained offline graph only"})
    # Mixed path BFS; shortest, tie-break more corroborated edges then lexical IDs.
    paths={}
    for s in seeds:
        q=deque([s]); prev={s:None}
        while q:
            k=q.popleft()
            for n,e,orient in sorted(adj[k],key=lambda x:(-len(x[1]["evidence"]),x[0])):
                if n in prev:continue
                prev[n]=(k,e,orient);q.append(n)
        for target in prev:
            if target==s:continue
            p=[];k=target
            while prev[k]:
                a,e,o=prev[k]
                p.append({"from":a,"to":k,"traversal":o,"source":e["source"],"target":e["target"],"relation":"cites","evidence":e["evidence"],"contexts":e["contexts"]});k=a
            p.reverse()
            if target not in paths or len(p)<len(paths[target]["hops"]):paths[target]={"seed":s,"target":target,"hops":p,"length":len(p)}
    bridge_ids={h["to"] for p in paths.values() for h in p["hops"][:-1]}
    candidates=[]
    imported=defaultdict(list)
    for imp in graph["imports"]:
        if imp["canonical_work_id"]:imported[imp["canonical_work_id"]].append(imp)
    for k,n in nodes.items():
        if k in seeds:continue
        signals=[]
        for s in seeds:
            co=inc[s]&inc[k];bc=out[s]&out[k]
            au=authors(n)&authors(nodes[s])
            inst=set(n["institutions"])&set(nodes[s]["institutions"])
            shared=text(n)&(terms or text(nodes[s]))
            signals.append({"seed":s,"co_citation_count":len(co),"co_citing_works":sorted(co),"coupling_count":len(bc),"shared_references":sorted(bc),"co_citation_jaccard":jaccard(inc[s],inc[k]),"coupling_jaccard":jaccard(out[s],out[k]),"shared_author_surnames":sorted(au),"shared_institutions":sorted(inst),"shared_terms":sorted(shared)[:40],"term_similarity":sim(k,s)})
        best=max(signals,key=lambda x:x["co_citation_count"]+x["coupling_count"]+x["term_similarity"],default={})
        if not best:continue
        score=c["co_citation_weight"]*best["co_citation_jaccard"]+c["coupling_weight"]*best["coupling_jaccard"]+c["term_weight"]*best["term_similarity"]+0.08*bool(best["shared_author_surnames"])+0.05*bool(best["shared_institutions"])
        if k in depth:score+=0.5/depth[k]
        if k not in depth and not (best["co_citation_count"] or best["coupling_count"] or best["term_similarity"]>=c["parallel_similarity"] or best["shared_author_surnames"] or best["shared_institutions"]):continue
        if k not in direct and (best["co_citation_count"] or best["coupling_count"] or best["term_similarity"]>=c["parallel_similarity"]):roles[k].add("Parallel")
        if inc[k] and out[k] and k in bridge_ids:roles[k].add("Bridge")
        seedyears=[nodes[s]["year"] for s in seeds if nodes[s]["year"]]
        if k in direct and any(k in inc[s] for s in seeds) and n["year"] and seedyears and n["year"]>=min(seedyears):roles[k].add("Recent frontier candidate")
        if not roles[k]:roles[k].add("Related candidate")
        candidates.append({**n,"score":round(score,5),"signals":signals,"roles":sorted(roles[k]),"hop":depth.get(k),"path":paths.get(k),"direction":"both" if len(directions[k])==2 else next(iter(directions[k]),"parallel"),"direct_citation":k in direct,"import_records":imported[k],"import_status":import_status(imported[k]),"relevance_reason":"Local structural/metadata signals; scientific relevance requires review","selection":"review","warnings":n["warnings"]})
    candidates.sort(key=lambda x:(bool(x["warnings"]),-x["score"],x["id"]))
    for i,n in enumerate(candidates,1):n["rank"]=i;n["short_id"]=f"C{i}"
    return {"seeds":[{**nodes[s],"short_id":f"S{i}"} for i,s in enumerate(seeds,1)],"ambiguous_connections":[e for e in graph["edges"] if e["relation"]!="cites"],"candidates":candidates,"traces":traces,"paths":list(paths.values()),"roles":{k:sorted(v) for k,v in roles.items()},"network_summary":{"nodes":len(nodes),"directed_edges":sum(e["relation"]=="cites" for e in graph["edges"]),"ambiguous_edges":sum(e["relation"]!="cites" for e in graph["edges"]),"seed_count":len(seeds),"candidate_count":len(candidates),"coverage":"local retained graph only; absence is not proof of no citations"}}
