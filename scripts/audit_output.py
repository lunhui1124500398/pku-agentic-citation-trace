"""Independent, read-only audit of the agent's exact contract output."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse
import json
import hashlib
import re
import time
from collections import defaultdict
from contract_tools import read, write, contract, validate_schema, completion_diagnostics, remaining_placeholders
from extract_fact_pack import DOI, doi, tokens, jaccard, fingerprint, normalize_quote
from verified_updates import source_path

CANONICAL = re.compile(r"\bwork:[a-zA-Z0-9_-]+")
TYPED_IDS = {
    "pmid": re.compile(r"(?:\bPMID\s*[:=]?\s*|pubmed\.ncbi\.nlm\.nih\.gov/)(\d+)\b",re.I),
    "pmcid": re.compile(r"\bPMC\d+\b",re.I),
    "arxiv": re.compile(r"(?:\barxiv\s*[:=]?\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7})\b",re.I),
}
SOURCE_KEYS=("citing","citing_id","citing_doi","citing_work_id","citing_paper_id","citingPaper","source","source_id","source_doi")
TARGET_KEYS=("cited","cited_id","cited_doi","cited_work_id","cited_paper_id","citedPaper","target","target_id","target_doi")

def first(obj,keys):
    return next((obj[k] for k in keys if k in obj),None)

def audit(result,case,facts,sidecar=None,evidence=None,size=0,report_exists=True,work_dir=None,input_root=None,synthesis_meta=None):
    errors=validate_schema(result,contract(case))
    warnings=[]
    def fail(path,message):errors.append({"path":path,"error":message})
    def warn(path,message):warnings.append({"path":path,"warning":message})
    meta=synthesis_meta
    if meta is None and evidence is not None:
        saved=read(Path(work_dir)/'applied_reviews.json',{}) if work_dir else {}
        old=read(Path(work_dir)/'synthesis_meta.json',{}) if work_dir else {}
        initial=read(Path(work_dir)/'initial_draft.json') if work_dir else None
        pending=remaining_placeholders(result,old)
        # A committed empty finalize removes the initial marker. Its absence
        # alone does not establish that a custom result was authored.
        custom=old.get('custom_saved',False) or (
            (initial is not None and result!=initial or not old)
            and not saved.get('reviews') and not saved.get('contract_overrides')
        )
        has_agent_input=bool(saved.get('reviews') or saved.get('contract_overrides') or facts.get('update_history') or custom)
        meta=completion_diagnostics(facts,evidence,saved.get('reviews'),bool(old.get('finalized') or custom),pending,custom,has_agent_input=has_agent_input)
    meta=meta or {'completion_ready':False,'unmapped_required_paths':[],'unreviewed_pdf_files':[],'unreviewed_core_ids':[]}
    for item in meta['unmapped_required_paths']:warn(item['path'],'Contract mapping pending: '+item['reason'])
    if meta['unreviewed_pdf_files']:warn('$','Unreviewed local PDFs: '+', '.join(x['file'] for x in meta['unreviewed_pdf_files']))
    if meta['unreviewed_core_ids']:warn('$','Unreviewed core candidates: '+', '.join(meta['unreviewed_core_ids']))
    pending_paths={item["path"] for item in meta["unmapped_required_paths"]}
    nodes=facts["nodes"]
    known={str(x).lower() for x in facts["known_ids"]}
    aliases=defaultdict(set)
    for cid,n in nodes.items():
        for value in [cid,n.get("doi"),*n["aliases"]]:
            if value:aliases[str(value).lower()].add(cid)
        for k,v in n["identifiers"].items():aliases[k+":"+v].add(cid)
        for version in n.get("versions",[]):
            for k,v in version.get("identifiers",{}).items():aliases[k+":"+v].add(cid)
    for n in (evidence or {}).get("seeds",[])+(evidence or {}).get("candidates",[]):
        aliases[n["short_id"].lower()].add(n["id"])
    def resolve(v):
        if isinstance(v,dict):v=first(v,("canonical_work_id","work_id","id","doi","DOI","paper_id"))
        if not isinstance(v,(str,int)):return None
        s=str(v).lower()
        matches=aliases.get(s) or aliases.get(doi(s),set())
        return next(iter(matches)) if len(matches)==1 else None
    allowed={(e["source"],e["target"]):e for e in facts["edges"]}
    ambiguous={(e["source"],e["target"]) for e in facts["ambiguous_edges"]}
    inventory={x["file"]:x for x in facts["inventory"]}
    for d in facts['pdf_digest']:
        if d.get('text_file'):inventory[d['text_file']]={'page_count':d['page_count']}
        if d['file'] in inventory:inventory[d['file']].setdefault('page_count',d['page_count'])
    full_text_hashes={d.get("normalized_text_sha256") for d in facts["pdf_digest"] if d.get("normalized_text_sha256")}
    anchors=defaultdict(list)
    for a in [a for n in nodes.values() for a in n["sources"]]+[a for e in facts["edges"]+facts["ambiguous_edges"] for a in e["evidence"]+e["contexts"]]:
        anchors[a["file"],a["locator"]].append(a)
    for state in facts["local_import_state"].values():
        for item in state["records"]:
            a=item["source"];anchors[a["file"],a["locator"]].append(a)
    for item in facts["observed_requests"]:
        a=item["source"];anchors[a["file"],a["locator"]].append(a)

    pdf_pages_cache={}
    pdf_text_map={d["file"]:d.get("text_file") for d in facts.get("pdf_digest",[]) if d.get("file") and d.get("text_file")}
    def page_text(file,page_num):
        if not work_dir or file not in pdf_text_map:return ""
        if file not in pdf_pages_cache:
            tf=Path(work_dir)/pdf_text_map[file]
            pages={}
            if tf.is_file():
                raw=tf.read_text(encoding="utf-8",errors="replace")
                for seg in re.finditer(r"\[page:(\d+)\]\s*\n(.*?)(?=\n\[page:\d+\]\s*\n|\Z)",raw,re.S):
                    pages[int(seg.group(1))]=seg.group(2)
            pdf_pages_cache[file]=pages
        return normalize_quote(' '.join(pdf_pages_cache[file].get(i,'') for i in range(page_num-1,page_num+2)))
    def check_id(value,path,key=""):
        if not isinstance(value,(str,int)):return
        text=str(value)
        if path in pending_paths and text.lower() in ('unknown','unresolved','unavailable','n/a','') and isinstance(result,dict) and result.get('status') in ('partial','incomplete','partial_success'):
            return
        if isinstance(value,str):
            for m in DOI.finditer(text):
                if doi(m.group()) not in known:fail(path,"Unobserved DOI: "+doi(m.group()))
            for m in CANONICAL.finditer(text):
                if m.group().lower() not in known:fail(path,"Unobserved canonical work ID: "+m.group())
            for kind,pattern in TYPED_IDS.items():
                for m in pattern.finditer(text):
                    v=re.sub(r"v\d+$","",m.group(1 if m.lastindex else 0).lower())
                    if kind+":"+v not in known:fail(path,"Unobserved "+kind+": "+v)
        k=key.lower().replace("_","")
        if k in ("doi","doiurl") and text and text.strip().lower() not in ("unknown","unavailable","n/a","none","null","not available","missing") and not doi(text):fail(path,"Invalid DOI value: "+text)
        if k in ("pmid","pmcid","arxiv","arxivid"):
            kind=k.replace("id","") if k=="arxivid" else k
            v=re.sub(r"v\d+$","",text.lower().split(":")[-1].strip())
            if v and kind+":"+v not in known:fail(path,"Unobserved "+kind+": "+v)
        if k in ("canonicalworkid","canonicalid","workid","paperid","shortid") and text and not resolve(value):fail(path,"Unobserved work identity: "+text)
    def normalized_locator(loc):
        if loc.startswith('$'):
            parts=re.findall(r'[^.\[\]$]+',loc)
            return '/'+ '/'.join(p.strip('"\'').replace('~','~0').replace('/','~1') for p in parts)
        return loc
    def check_anchor(obj,path,choices=None):
        file=first(obj,("file","source_file"))
        loc=first(obj,("locator","source_locator","anchor","page"))
        if file is None:return
        if isinstance(file,str) and file.startswith("/input/") and file[7:] in inventory:file=file[7:]
        if isinstance(file,str) and file.startswith('/app/work/') and file[10:] in inventory:file=file[10:]
        if not isinstance(file,str) or file not in inventory:
            fail(path,"Unknown source file: "+str(file));return
        if isinstance(loc,int):loc=f"page:{loc}"
        if loc is None:return
        if not isinstance(loc,str):fail(path,"Invalid source locator");return
        m=re.search(r"page:\s*(-?\d+)",loc)
        if m:
            page=int(m.group(1))
            if page<1 or page>inventory[file].get("page_count",float("inf")):fail(path,"PDF page out of range")
        loc=normalized_locator(loc)
        orig=next((d['file'] for d in facts['pdf_digest'] if d.get('text_file')==file),file)
        observed=anchors.get((orig,loc),[])
        if choices is not None:
            observed=[a for a in choices if a["file"]==orig and (normalized_locator(a['locator'])==loc or normalized_locator(a['locator']).startswith(loc.rstrip('/')+'/'))]
            if not observed:warn(path,"Anchor could not be pinpointed to this edge")
        elif not m and not observed and loc not in ("","/"):warn(path,"Unverified source locator")
        if "excerpt" in obj:
            ex=str(obj["excerpt"])
            norm_ex=normalize_quote(ex)
            in_anchor=any(ex==a.get("excerpt") or (norm_ex and norm_ex in normalize_quote(a.get("excerpt",""))) for a in observed)
            in_page=bool(m and norm_ex and norm_ex in page_text(orig,int(m.group(1))))
            if not in_anchor and not in_page:
                source=source_path(orig,work_dir,input_root)
                try:
                    raw=source.read_text(encoding='utf-8-sig') if not m and source.is_file() else ''
                    if loc.startswith('/') and raw and source.suffix=='.json':
                        obj=json.loads(raw)
                        for p in loc.strip('/').split('/') if loc!='/' else []:
                            p=p.replace('~1','/').replace('~0','~');obj=obj[int(p)] if isinstance(obj,list) else obj[p]
                        raw=json.dumps(obj,ensure_ascii=False)
                    in_anchor=bool(norm_ex and norm_ex in normalize_quote(raw))
                except (OSError,ValueError,KeyError,IndexError,TypeError):pass
                if not in_anchor:fail(path,"Unverified source excerpt; use a paraphrase without an excerpt field or an observed quote")
    def pair_for(obj):
        return resolve(first(obj,SOURCE_KEYS)),resolve(first(obj,TARGET_KEYS))

    def walk(value,path="$",key=""):
        if isinstance(value,list):
            for i,v in enumerate(value):walk(v,f"{path}[{i}]",key)
        elif isinstance(value,dict):
            s,t=first(value,SOURCE_KEYS),first(value,TARGET_KEYS)
            relation=str(value.get("relation",value.get("edge_type",""))).lower()
            if s is None and t is None and "traversal" not in value and "relation" in value:
                s,t=value.get("from"),value.get("to")
            multi='hops' in value or value.get('indirect') is True or any(isinstance(value.get(k),(int,float)) and value[k]>1 for k in ('path_length','hop','length'))
            if s is not None and t is not None and not multi:
                pair=resolve(s),resolve(t)
                if relation=='cited_by':pair=pair[::-1]
                if relation in ("undirected_or_ambiguous","ambiguous"):
                    if pair not in ambiguous and pair[::-1] not in ambiguous:fail(path,"Unobserved ambiguous connection")
                elif relation in ("cites","cited_by","citation","reference","references","directed","citing_to_cited") or any(k in value for k in SOURCE_KEYS[:5]+TARGET_KEYS[:5]) or key.lower() in ('edges','citation_edges','edge','citation_edge'):
                    pending_endpoint=any(path+'.'+k in pending_paths for k in SOURCE_KEYS+TARGET_KEYS+('from','to'))
                    if pair not in allowed:
                        if pending_endpoint and result.get('status') in ('partial','incomplete','partial_success'):warn(path,'Citation endpoints pending contract mapping')
                        else:fail(path,"Unobserved citation edge or reversed direction")
                    else:
                        for field in ("evidence","contexts"):
                            for i,a in enumerate(value.get(field,[]) if isinstance(value.get(field),list) else []):
                                if isinstance(a,dict):check_anchor(a,f"{path}.{field}[{i}]",allowed[pair][field])
            if isinstance(value.get("hops"),list) and all(isinstance(h,dict) for h in value['hops']):
                hops=value["hops"]
                current=resolve(first(value,("seed","source","start")))
                goal=resolve(first(value,("target","end","destination")))
                if not current or not goal:fail(path,"Path requires resolvable seed and target")
                if "length" in value and value["length"]!=len(hops):fail(path+".length","Path length mismatch")
                for i,h in enumerate(hops):
                    hp=f"{path}.hops[{i}]"; a=resolve(first(h,('from','start','source'))); b=resolve(first(h,('to','end','target')))
                    direction=str(first(h,('traversal','direction','orientation','relation')) or '').lower()
                    explicit=pair_for(h) if any(k in h for k in SOURCE_KEYS[:5]+TARGET_KEYS[:5]) or 'from' in h and 'source' in h else (None,None)
                    if not a and explicit[0]:a=current;b=explicit[1] if current==explicit[0] else explicit[0]
                    if direction in ('forward_edge','outgoing','cites','reference','citing_to_cited'):
                        pair=(a,b)
                    elif direction in ('reverse_edge','incoming','cited_by'):
                        pair=(b,a)
                    elif direction in ('backward','forward'):
                        pair=explicit if all(explicit) else (a,b) if (a,b) in allowed else (b,a)
                    else:
                        pair=explicit
                    if a!=current or not b:fail(hp,'Broken hop continuity')
                    if pair not in allowed or set(pair)!={a,b} or all(explicit) and pair!=explicit:fail(hp,'Invalid hop orientation or unobserved directed edge')
                    current=b
                if current!=goal:fail(path+".target","Path does not reach target")
            if "file" in value or "source_file" in value:check_anchor(value,path)
            cid=resolve(first(value,("canonical_work_id","work_id","canonical_id","id","doi","DOI","paper_id")))
            if cid:
                if isinstance(value.get('title'),str) and value['title'].strip().lower() not in ('unknown','n/a','unavailable'):
                    proposed=fingerprint(value['title']); observed=[fingerprint(x) for x in [nodes[cid].get('title'),*[v['title'] for v in nodes[cid]['versions']]] if x]
                    if observed and all(jaccard(tokens(proposed),tokens(x))<.35 and proposed not in x and x not in proposed for x in observed):fail(path+'.title','Title inconsistent with every observed version')
                state=first(value,("import_status","local_status","import_state","library_status"))
                if isinstance(state,str):
                    actual=facts["local_import_state"][cid]["status"]
                    if state.lower().replace(" ","_") in ("new","not_imported","newly_discovered","explicit_not_imported") and actual!="explicit_not_imported":
                        fail(path,"New/not-imported state unsupported by explicit local record")
            for k,v in value.items():
                check_id(k,path+"."+k)
                walk(v,path+"."+k,k)
        elif isinstance(value,(str,int)):
            check_id(value,path,key)
            if isinstance(value,str):
                if len(value)>12000 or re.search(r"\[page:\d+\]\s*\n",value) or (len(value)>80 and hashlib.sha256(" ".join(value.split()).encode("utf-8")).hexdigest() in full_text_hashes):fail(path,"Raw PDF text dump or oversized field")
                if re.search(r"scientific relevance requires review",value,re.I):warn(path,"Core paper still has boilerplate scientific analysis")
                for match in re.finditer(r"\b(?:searched (?:the )?(?:live|web|internet)|(?:complete|exhaustive|global) citation coverage|zero (?:global |total )?citations|no citations (?:exist|worldwide)|never (?:been )?cited)\b",value,re.I):
                    preceding=value[max(0,match.start()-100):match.start()]
                    if not re.search(r"\b(?:not|cannot|can't|no evidence|unknown|unverified|unsupported|avoid|doesn.t mean|don.t infer|neither)\b",preceding,re.I):
                        fail(path,"Unsupported global/live citation claim")
    if not isinstance(result,dict):fail("$","Result requires a JSON object")
    else:
        if "case_id" in result and result["case_id"]!=case.get("case_id",case.get("id","unknown")):fail("$.case_id","Case ID mismatch")
        if 'case_id' not in result and contract(case).get('additionalProperties') is not False:warn('$.case_id','Missing case_id in permissive result')
        if isinstance(result.get("status"),str) and result["status"].lower() not in ("success","complete","completed","ok","done","partial","incomplete","partial_success","failed","error","blocked"):
            warn("$.status","Check that status represents an honest completion state")
        if result.get('status') in ('success','complete','completed','ok','done') and evidence is not None:
            seeds={x['id'] for x in evidence['seeds']}
            if not seeds or evidence.get('unresolved_seeds') or not any(e['relation']=='cites' and (e['source'] in seeds or e['target'] in seeds) for e in facts['edges']):
                fail('$.status','Completion requires resolved seeds and seed-connected directed citation evidence')
            if meta['unmapped_required_paths']:fail('$.status','Completion has unresolved automatic contract placeholders')
        if result.get("status") in ("success","complete","completed") and (facts["warnings"] or facts.get("unresolved_seeds")) and not result.get("uncertainty"):
            warn("$.uncertainty","Extraction or seed uncertainty needs disclosure")
        walk(result)
        if facts["pdf_label_discrepancies"]:
            text=json.dumps(result,ensure_ascii=False).lower()
            if not re.search(r"discrepanc|mismatch|contradict|mislabel|wrong label|metadata conflict|label conflict|inconsisten|标签|冲突|不一致",text):
                fail("$","Disclose PDF versus metadata/label discrepancies")
    if size>500000:fail("$","result.json exceeds 500 KB")
    elif size>=340000:warn("$","result.json reaches the 340 KB automatic draft size target")
    if sidecar is not None:
        try:
            def edge_set(items):return {(resolve(e['source']),resolve(e['target']),e['relation']) for e in items}
            if edge_set(sidecar)!=edge_set(facts['edges']):fail('$.citation_edges','Sidecar differs from extracted directed edge table')
        except (TypeError,KeyError):fail('$.citation_edges','Invalid edge sidecar')
    if not report_exists:warn("$.report","report.md missing")
    return {**meta,"valid":not errors,"completion_ready":bool(meta["completion_ready"] and not errors),"errors":errors,"warnings":warnings,"audited_nodes":len(nodes),"audited_edges":len(allowed)}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--case",type=Path,default=Path("/input/case.json"))
    parser.add_argument("--work",type=Path,default=Path("/app/work"))
    parser.add_argument("--output",type=Path,default=Path("/app/output"))
    a=parser.parse_args()
    start=time.perf_counter()
    facts=read(a.work/"facts.json")
    case=read(a.case)
    path=a.output/"result.json"
    size=path.stat().st_size if path.is_file() else 0
    result=read(path) if size<=500000 else None
    if facts is None or case is None or result is None:
        report={"valid":False,"errors":[{"path":"$","error":"Missing/unreadable required JSON or result.json exceeds 500 KB"}],"warnings":[]}
    else:
        sidecar=read(a.output/"citation_edges.json")
        report=audit(result,case,facts,sidecar,read(a.work/"citation_evidence.json"),size,(a.output/"report.md").is_file(),work_dir=a.work,input_root=a.case.parent)
        if (a.output/"citation_edges.json").exists() and sidecar is None:
            report["valid"]=False;report["errors"].append({"path":"$.citation_edges","error":"Invalid edge sidecar JSON"})
    report["seconds"]=round(time.perf_counter()-start,6)
    write(a.work/"audit_report.json",report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(0 if report["valid"] else 1)
if __name__=="__main__":main()
