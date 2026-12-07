"""Conservative entity resolution; never merge notices with the work they modify."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import re, unicodedata
from itertools import combinations
from graph_loader import digest, doi

def fingerprint(s):
    return " ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",s or "").casefold()))
def tokens(s): return set(fingerprint(s).split())
def jaccard(a,b): return len(a&b)/len(a|b) if a|b else 0.
def authors(n):
    return {fingerprint(x).split()[-1] for x in (n.get("authors") or []) if fingerprint(x)}
def first_author(n):
    a=n.get("authors") or []
    if not a:return ""
    return fingerprint(a[0]).split()[-1] if fingerprint(a[0]) else ""
def notice(n):
    text=(n.get("title","")+" "+n.get("type","")).lower()
    if re.search(r"\b(retraction|retracted|withdrawal|withdrawn)\b",text) or n.get("flags"):return "retraction_or_retracted"
    if re.search(r"\b(erratum|corrigendum|correction|expression of concern)\b",text):return "correction_or_concern"
    if re.search(r"\b(supplementary material|supplemental material|addendum)\b",text):return "supplement_or_addendum"
    return ""
def version(n):
    s=(n.get("type","")+" "+n.get("venue","")+" "+n.get("doi","")).lower()
    if "preprint" in s or "posted-content" in s or "arxiv" in s or "biorxiv" in s or "chemrxiv" in s or "10.1101/" in s or n.get("identifiers",{}).get("arxiv"):return "preprint"
    if "proceeding" in s or "conference" in s:return "conference"
    if "journal" in s or re.search(r"\b(?:nature|science|pnas)\b",s):return "journal"
    return "unspecified"
def relation_dois(n):
    result=set()
    rel=n.get("relations",{})
    if isinstance(rel,dict):
        for k,v in rel.items():
            if k.lower().replace("_","-") in ("is-preprint-of","has-preprint","is-version-of","has-version","is-identical-to","is-manuscript-of"):
                for x in v if isinstance(v,list) else [v]:
                    d=doi(x.get("id","") if isinstance(x,dict) else x)
                    if d:result.add(d)
    return result
def match(a,b,c):
    if notice(a)!=notice(b) and (notice(a) or notice(b)):
        # Same DOI may carry retraction flag; preserve that status via merging exact IDs.
        if not (a["doi"] and a["doi"]==b["doi"]):return None
    if a["doi"] and a["doi"]==b["doi"]:return {"rule":"exact DOI","value":a["doi"]}
    for k,v in a["identifiers"].items():
        if b["identifiers"].get(k)==v and v:return {"rule":"exact "+k,"value":v}
    if a["raw_id"] and a["raw_id"]==b["raw_id"] and not (a["doi"] and b["doi"] and a["doi"]!=b["doi"]):
        if a["title"] and b["title"] and jaccard(tokens(a["title"]),tokens(b["title"]))<0.8:return None
        if first_author(a) and first_author(b) and first_author(a)!=first_author(b):return None
        return {"rule":"same explicit source identifier","value":a["raw_id"]}
    if notice(a) or notice(b):return None
    if (b["doi"] and b["doi"] in relation_dois(a)) or (a["doi"] and a["doi"] in relation_dois(b)):
        return {"rule":"explicit version relation"}
    at,bt=fingerprint(a["title"]),fingerprint(b["title"])
    if len(at.split())<3 or len(bt.split())<3:return None
    ts=jaccard(tokens(at),tokens(bt)); au=jaccard(authors(a),authors(b))
    if not a["year"] or not b["year"]:return None
    va,vb=version(a),version(b)
    delta=abs(a["year"]-b["year"])
    if not first_author(a) or first_author(a)!=first_author(b):return None
    if "preprint" in (va,vb) and va!=vb:
        main=lambda n:fingerprint(re.split(r"[:;]|\s[-\u2013\u2014]\s",n["title"],maxsplit=1)[0])
        stop={"of","the","a","an","with","in","and","for","to","by","on","using"}
        ac,bc=tokens(at)-stop,tokens(bt)-stop
        compatible=at==bt or (main(a)==main(b) and len(main(a).split())>=4) or (len(ac&bc)>=4 and jaccard(ac,bc)>=0.85)
        if compatible and delta<=2:return {"rule":"preprint-journal title-first-author-year","title_similarity":round(ts,4),"year_delta":delta,"versions":[va,vb]}
        return None
    if delta>2 or ts<c["title_similarity"] or au<c["author_overlap"]:return None
    if a["doi"] and b["doi"] and a["doi"]!=b["doi"]:return None
    if a["doi"]!=b["doi"] and at!=bt and au<0.8:return None
    return {"rule":"title-author-year compatible","title_similarity":round(ts,4),"author_overlap":round(au,4),"year_delta":delta,"versions":[va,vb]}
def resolve(raw,c):
    nodes={n["id"]:n for n in raw["nodes"]}
    parents={k:k for k in nodes}; groups={k:{k} for k in nodes}; evidence=[]
    def find(x):
        while parents[x]!=x:x=parents[x]
        return x
    # Blocking exact IDs and title tokens; avoid all-pairs across large inputs.
    index={}
    for k,n in nodes.items():
        keys=["doi:"+n["doi"]] if n["doi"] else []
        keys+=["id:"+t+":"+v for t,v in n["identifiers"].items()]
        if n["raw_id"]:keys.append("raw:"+n["raw_id"])
        keys+=["doi:"+v for v in relation_dois(n)]
        keys+=["title:"+t for t in tokens(n["title"]) if len(t)>3]
        for x in set(keys):index.setdefault(x,[]).append(k)
    pairs=set()
    for ids in index.values():
        if len(ids)>500:continue
        pairs.update(tuple(sorted(p)) for p in combinations(ids,2))
    matches=[]
    for a,b in sorted(pairs):
        ev=match(nodes[a],nodes[b],c)
        if ev:matches.append((0 if ev["rule"].startswith("exact") else 1 if "explicit" in ev["rule"] else 2,a,b,ev))
    for _,a,b,ev in sorted(matches,key=lambda x:x[:3]):
        x,y=find(a),find(b)
        if x==y:continue
        # Complete link for conflicting DOI records, preventing transitive title chain merges.
        incompatible=False
        for u in groups[x]:
            for v in groups[y]:
                nu,nv=nodes[u],nodes[v]
                if nu["doi"] and nv["doi"] and nu["doi"]!=nv["doi"] and not any(match(nodes[i],nodes[j],c) for i in groups[x] for j in groups[y] if nodes[i]["doi"]==nu["doi"] and nodes[j]["doi"]==nv["doi"]):incompatible=True
                if fingerprint(nu["title"]) and fingerprint(nu["title"])==fingerprint(nv["title"]) and first_author(nu) and first_author(nv) and first_author(nu)!=first_author(nv) and not (nu["doi"] and nu["doi"]==nv["doi"]):incompatible=True
                if notice(nu)!=notice(nv) and (notice(nu) or notice(nv)) and nu["doi"]!=nv["doi"]:incompatible=True
        if incompatible:continue
        parents[y]=x;groups[x]|=groups.pop(y)
        evidence.append({"members":[a,b],**ev})
    canon={}; clusters=[]; mapping={}
    for ids in sorted(groups.values(),key=lambda x:sorted(x)):
        members=[nodes[k] for k in sorted(ids)]
        ranked=sorted(members,key=lambda n:(version(n)=="journal",bool(n["doi"]),bool(n["title"]),len(n["authors"]),bool(n["year"])),reverse=True)
        best=ranked[0]
        cid="doi:"+best["doi"] if best["doi"] else "work:"+digest("|".join(sorted(ids)))
        if cid in canon:cid+=":"+digest("|".join(sorted(ids)))
        n={"id":cid,"canonical_work_id":cid}
        conflicts={}
        for field in ("title","doi","authors","year","venue","type","abstract","citation_count","reference_text"):
            vals=[]
            for r in ranked:
                v=r[field]
                if v not in (None,"",[]) and v not in vals:vals.append(v)
            n[field]=vals[0] if vals else None
            if len(vals)>1:conflicts[field]=vals
        n["identifiers"]={k:v for r in reversed(ranked) for k,v in r["identifiers"].items()}
        n["institutions"]=sorted({i for r in members for i in r["institutions"]})
        n["sources"]=[s for r in members for s in r["sources"]]
        n["aliases"]=sorted({v for r in members for v in [r["doi"],r["raw_id"],*r["identifiers"].values()] if v})
        n["warnings"]=sorted({notice(r) for r in members if notice(r)})
        n["conflicts"]=conflicts
        n["versions"]=[{"raw_id":r["id"],"doi":r["doi"],"title":r["title"],"year":r["year"],"version":version(r),"sources":r["sources"]} for r in members]
        n["merge_evidence"]=[e for e in evidence if set(e["members"])<=ids]
        canon[cid]=n
        for k in ids:mapping[k]=cid
        clusters.append({"canonical_work_id":cid,"members":n["versions"],"merge_evidence":n["merge_evidence"],"conflicts":conflicts,"warnings":n["warnings"]})
    edges={}
    for e in raw["edges"]:
        s,t=mapping[e["source"]],mapping[e["target"]]
        if s==t:continue
        r=e["relation"]
        if r!="cites":s,t=sorted((s,t))
        key=(s,t,r)
        obj=edges.setdefault(key,{"source":s,"target":t,"relation":r,"evidence":[],"contexts":[]})
        for a in e["evidence"]:
            if a not in obj["evidence"]:obj["evidence"].append(a)
        if e.get("context") and e["context"] not in obj["contexts"]:obj["contexts"].append(e["context"])
    imports=[]
    for x in raw["imports"]:
        item=dict(x);item["canonical_work_id"]=mapping.get(x["id"]);imports.append(item)
    return {"nodes":canon,"edges":list(edges.values()),"identity_clusters":clusters,"imports":imports,"issues":raw["issues"],"warnings":raw["issues"],"advisory_notes":raw.get("advisory_notes",[]),"files":raw["files"],"requests":raw.get("requests",[])}
