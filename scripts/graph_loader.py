"""Offline evidence extraction. All raw identifiers and edges descend from input anchors."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv, hashlib, json, re, shutil, subprocess, time
from pathlib import Path
import xml.etree.ElementTree as ET

DOI=re.compile(r'10\.\d{4,9}/[^\s<>"\]\[{}]+',re.I)
def doi(value):
    m=DOI.search(str(value or ""))
    return m.group(0).rstrip(".,;:)").lower() if m else ""
def one(x):
    if isinstance(x,list): return one(x[0]) if x else ""
    if isinstance(x,dict): return str(x.get("name",x.get("display_name",x.get("value",""))))
    return str(x or "")
def get(d,*keys):
    for k in keys:
        if d.get(k) not in (None,"",[],{}): return d[k]
    return ""
def pointer(p,k):
    return p+"/"+str(k).replace("~","~0").replace("/","~1")
def digest(s): return hashlib.sha256(s.encode()).hexdigest()[:18]
def metadata(d):
    ext=d.get("externalIds",{}) or {}
    ids=d.get("ids",{}) or {}
    if not isinstance(ext,dict): ext={}
    if not isinstance(ids,dict): ids={}
    di=doi(get(d,"DOI","doi","doi_url") or ext.get("DOI") or ids.get("doi") or get(d,"unstructured","reference_text"))
    title=one(get(d,"title","display_name","articleTitle","article_title","article-title","name"))
    a=get(d,"author","authors","authorList","authorString","authorships")
    if isinstance(a,dict): a=a.get("author",[])
    if isinstance(a,str): a=[re.sub(r"^(.+?)\s+([A-Z][A-Z. -]*)$",r"\2 \1",x.strip()) for x in re.split(r";|,\s*(?=[A-Z])",a)]
    authors=[]; institutions=[]
    if isinstance(a,list):
        for x in a:
            if isinstance(x,dict):
                if isinstance(x.get("author"),dict): name=one(x["author"])
                else: name=one(get(x,"name","display_name","fullName")) or " ".join(str(x.get(k,"")) for k in ("given","family")).strip()
                if not name: name=one(get(x,"lastName","surname"))
                for inst in x.get("affiliation",x.get("institutions",[])) or []:
                    if one(inst): institutions.append(one(inst))
            else: name=one(x)
            if name: authors.append(name)
    y=get(d,"year","publication_year","pubYear","publicationYear","published_year","firstPublicationDate","publication_date")
    if not y:
        for k in ("published","published-print","published-online","issued","created"):
            v=d.get(k)
            if isinstance(v,dict) and v.get("date-parts"):
                y=v["date-parts"][0][0]; break
    ym=re.search(r"\b(?:19|20)\d{2}\b",str(y))
    ident={}
    for key, aliases in {"pmid":("pmid","PMID"),"pmcid":("pmcid","PMCID"),"arxiv":("arxiv","arxiv_id","arXiv","ArXiv"),"openalex":("openalex","openalex_id")}.items():
        val=get(d,*aliases) or get(ext,*aliases) or get(ids,*aliases)
        if val:
            ident[key]=str(val).lower().split("/")[-1]
            if key=="arxiv":ident[key]=re.sub(r"(?:arxiv:|v\d+$)","",ident[key])
    raw=one(get(d,"id","paperId","work_id","node_id","UID","identifier"))
    if raw and str(d.get("source","")).upper()=="MED": ident["pmid"]=raw.lower()
    if raw and str(d.get("source","")).upper()=="PMC": ident["pmcid"]=raw.lower()
    if re.fullmatch(r"W\d+",raw.split("/")[-1],re.I): ident["openalex"]=raw.split("/")[-1].lower()
    if raw and not di: di=doi(raw)
    return {"doi":di,"title":title,"authors":authors,"institutions":sorted(set(institutions)),
            "year":int(ym.group()) if ym else None,"identifiers":ident,"raw_id":raw,
            "venue":one(get(d,"container-title","journalTitle","journal","venue")),
            "type":one(get(d,"type","publication_type","pubType","genre")),
            "abstract":one(get(d,"abstract","abstractText","description")),
            "reference_text":one(get(d,"unstructured","reference_text","raw_reference","citation_text")),
            "citation_count":next((d[k] for k in ("is-referenced-by-count","citedByCount","cited_by_count","citationCount") if k in d and d[k] is not None),None),
            "relations":d.get("relation",d.get("relations",{})),
            "flags": [k for k in ("is_retracted","retracted","isRetracted") if d.get(k) is True]}
class Loader:
    def __init__(self, root, deadline=None):
        self.root=Path(root); self.deadline=deadline or time.monotonic()+700
        self.nodes={}; self.edges=[]; self.issues=[]; self.files=[]; self.imports=[]; self.alias={}; self.pending=[]; self.requests=[]; self.advisory_notes=[]; self.pdf_digest=[]
    def anchor(self,file,loc,excerpt=None):
        a={"file":file,"locator":loc}
        if excerpt: a["excerpt"]=excerpt[:400]
        return a
    def node(self,obj,a,allow_stub=True):
        if isinstance(obj,str):
            # Endpoint strings are raw graph IDs, not inferred titles.
            obj={"id":obj,"doi":doi(obj)}
        if not isinstance(obj,dict): return None
        m=metadata(obj)
        if allow_stub and not (m["doi"] or m["title"] or m["raw_id"] or m["identifiers"]) and any(k in obj for k in ("unstructured","reference_text","raw_reference","author","year","journal-title","volume","first-page","key")):
            m["raw_id"]="reference:"+digest(a["file"]+"#"+a["locator"])
        if not (m["doi"] or m["title"] or m["raw_id"] or m["identifiers"]): return None
        if not allow_stub and not (m["doi"] or m["title"] or m["identifiers"]): return None
        n="raw:"+digest(a["file"]+"#"+a["locator"]+"|"+str(m))
        if n not in self.nodes:
            m.update(id=n,sources=[a]); self.nodes[n]=m
            for token in [m["raw_id"],m["doi"],*m["identifiers"].values()]:
                if token: self.alias.setdefault(str(token).lower(),[]).append(n)
        return n
    def edge(self,s,t,a,relation="cites",context=None):
        if not s or not t or s==t:return
        e={"source":s,"target":t,"relation":relation,"evidence":[a]}
        if context:e["context"]=context
        self.edges.append(e)
    def endpoint(self,x,a):
        if isinstance(x,dict):
            for key in ("citedPaper","citingPaper","citing","citing_id","paper","work"):
                if isinstance(x.get(key),(dict,str,int)):return self.endpoint(x[key],a)
            return self.node(x,a)
        if isinstance(x,(str,int)):
            key=str(x).lower()
            found=self.alias.get(key) or self.alias.get(doi(key))
            if found:
                same=[n for n in found if self.nodes[n]["sources"][0]["file"]==a["file"]]
                choices=same or found
                ds={self.nodes[n]["doi"] for n in choices if self.nodes[n]["doi"]}
                if len(ds)>1 and not doi(key):
                    self.issues.append({"file":a["file"],"issue":"ambiguous endpoint identifier: "+key})
                    return None
                return choices[0]
            return self.node(str(x),a)
    def walk(self,d,file,p="",owner=None):
        if isinstance(d,list):
            for i,x in enumerate(d): self.walk(x,file,pointer(p,i),owner)
            return
        if not isinstance(d,dict):return
        a=self.anchor(file,p or "/")
        # explicit citation edge records; direction is never inferred from an unlabeled pair
        s=get(d,"citing","citing_id","citing_doi","citing_work","citing_paper","from","source","source_id","source_doi")
        t=get(d,"cited","cited_id","cited_doi","cited_work","cited_paper","to","target","target_id","target_doi")
        if s and t and not isinstance(s,list) and not isinstance(t,list):
            rel=str(get(d,"relation","relationship","type","direction","edge_type")).lower().replace("-","_")
            explicit=any(k in d for k in ("citing","citing_id","citing_doi","citing_work","citing_paper")) and any(k in d for k in ("cited","cited_id","cited_doi","cited_work","cited_paper"))
            directed=explicit or rel in ("cites","citation","reference","references","citing_to_cited","citing->cited","directed") or d.get("directed") is True
            reverse=rel in ("cited_by","is_cited_by","citedby","cited_to_citing")
            self.pending.append((t if reverse else s,s if reverse else t,a,"cites" if (directed or reverse) and d.get("directed") is not False else "undirected_or_ambiguous"))
        m=metadata(d)
        n=None
        if m["doi"] or (m["title"] and ("name" not in d or any(k in d for k in ("title","year","authors","id","doi","DOI","display_name")))) or m["identifiers"] or (m["raw_id"] and any(k in d for k in ("reference","references","cited_by","citedBy","citations","citing_works","citing_papers","incoming_citations","incoming","outgoing","referenceList","citationList","referenced_works","authors","year","import_status","imported","already_imported","in_library","local_status","is_imported","import_state","library_status"))):
            n=self.node(d,a)
        owner=n or owner
        # Explicit owner identifiers on response wrappers, not filename inference.
        if not owner:
            request=d.get("request")
            if isinstance(request,dict):self.requests.append({"source":self.anchor(file,pointer(p,"request")),"observed_request":request})
            if isinstance(request,dict) and any(k in d for k in ("referenceList","citationList","references","cited_by","citing_works","citations")):
                rm=metadata(request)
                if rm["doi"] or rm["identifiers"] or rm["raw_id"]:
                    owner=self.node(request,self.anchor(file,pointer(p,"request")))
            q=get(d,"seed_doi","seed_id","work_doi","paper_id","article_id","query_doi","seed","paper","work","reference_of","cited_by_of","target_doi","target_id")
            if q and not owner: owner=self.endpoint(q,self.anchor(file,pointer(p,next(k for k in ("seed_doi","seed_id","work_doi","paper_id","article_id","query_doi","seed","paper","work","reference_of","cited_by_of","target_doi","target_id") if d.get(k)==q))))
        outgoing={"reference","references","referenced_works","referenceList","reference_list","outgoing","cited_works","outgoing_references","reference_ids","references_dois"}
        incoming={"cited_by","citedBy","citedby","citing_works","citationList","citing_papers","incoming","cited_by_results","cited_by_ids","citing_articles","incoming_citations"}
        ambiguous={"citations","related","related_works","related_papers"}
        def orientation(label):
            label=label.lower().replace("-","_")
            for part in reversed(label.split("/")):
                if re.search(r"cited_?by|citing|incoming|(?:^|_)citations(?:_map)?(?:$|[_.])|(?:^|_)citation(?:list|_list|_results|_response)(?:$|[_.])",part):return "incoming"
                if re.search(r"reference_graph|references_by_id|outgoing|cites_map|(?:^|_)references?(?:$|[_.])",part):return "outgoing"
            return ""
        def citation_direction(v):
            items=v if isinstance(v,list) else next((v[k] for k in ("citations","citation","items","results","data") if isinstance(v,dict) and isinstance(v.get(k),list)),[v])
            return ("references" in d or "reference" in d or "referenced_works" in d
                    or orientation(file+"/"+p)=="incoming"
                    or any(isinstance(x,dict) and any(k in x for k in ("citingPaper","citing","citing_id")) for x in items))
        if citation_direction(d.get("citations")):
            incoming.add("citations");ambiguous.discard("citations")
        # A bare ID -> endpoint-list map may occur at root or under a graph wrapper.
        reserved=outgoing|incoming|ambiguous|{"nodes","edges","works","records","items","results","data"}
        if d and not owner and (orientation(file+"/"+p) or re.search(r"(?:adjacency|citation_graph|reference_graph)",file+"/"+p,re.I)) and all(isinstance(v,list) for v in d.values()) and not set(d)&reserved and not set(d)&{"result","reference","citation"}:
            direction=orientation(file+"/"+p)
            for ident,items in d.items():
                for i,item in enumerate(items):
                    ev=self.anchor(file,pointer(pointer(p,ident),i))
                    self.pending.append((item,ident,ev,"cites") if direction=="incoming" else (ident,item,ev,"cites" if direction=="outgoing" else "undirected_or_ambiguous"))
            return
        for k,v in d.items():
            sub=pointer(p,k)
            if k in ("nodes","works") and isinstance(v,dict):
                for ident,item in v.items():
                    if isinstance(item,dict):
                        obj=dict(item); obj.setdefault("id",ident)
                        self.node(obj,self.anchor(file,pointer(sub,ident)))
                        self.walk(obj,file,pointer(sub,ident))
                continue
            if k in ("adjacency","adjacency_list","reference_graph","citation_graph","references_by_id","outgoing","cites_map","cited_by_map","citations_map","incoming") and isinstance(v,dict) and not owner:
                if not v or all(isinstance(items,list) for items in v.values()) and not set(v)&{"nodes","edges","works","records","items","results","data"}:
                    direction=orientation(file+"/"+sub)
                    for ident,items in v.items():
                        for i,item in enumerate(items):
                            ev=self.anchor(file,pointer(pointer(sub,ident),i))
                            self.pending.append((item,ident,ev,"cites") if direction=="incoming" else (ident,item,ev,"cites" if direction=="outgoing" else "undirected_or_ambiguous"))
                else:self.walk(v,file,sub)
                continue
            if not owner and k in outgoing|incoming|ambiguous and isinstance(v,dict):
                # Mapping owner ID -> list of endpoints. Explicit field supplies orientation.
                for ident,items in v.items():
                    if isinstance(items,list) and ident not in ("reference","references","citation","citations","results","items","data"):
                        for j,item in enumerate(items):
                            ev=self.anchor(file,pointer(pointer(sub,ident),j))
                            rel="undirected_or_ambiguous" if k in ambiguous else "cites"
                            self.pending.append((item,ident,ev,rel) if k in incoming else (ident,item,ev,rel))
                continue
            if owner and k in outgoing|incoming|ambiguous:
                if isinstance(v,dict):
                    for wrap in ("reference","references","citation","citations","results","items","data"):
                        if isinstance(v.get(wrap),list): v=v[wrap]; sub=pointer(sub,wrap);break
                        if isinstance(v.get(wrap),dict):
                            obj=v[wrap];ev=self.anchor(file,pointer(sub,wrap));target=self.endpoint(obj,ev)
                            rel="undirected_or_ambiguous" if k in ambiguous else "cites"
                            self.edge(target,owner,ev,rel) if k in incoming else self.edge(owner,target,ev,rel)
                            self.walk(obj,file,ev["locator"]);v=[];break
                if isinstance(v,list):
                    for i,x in enumerate(v):
                        loc=pointer(sub,i); ev=self.anchor(file,loc)
                        if isinstance(x,dict):
                            for wrap in ("citedPaper","citingPaper","citing","citing_id","paper","work"):
                                if isinstance(x.get(wrap),(dict,str,int)): x=x[wrap];ev=self.anchor(file,pointer(loc,wrap));break
                        target=self.endpoint(x,ev)
                        rel="cites" if k in outgoing|incoming else "undirected_or_ambiguous"
                        self.edge(target,owner,ev,rel) if k in incoming else self.edge(owner,target,ev,rel)
                        if isinstance(x,dict):self.walk(x,file,ev["locator"])
                    continue
            if k in ("already_imported","imported_ids","already_imported_ids","not_imported_ids","new_candidate_ids") and isinstance(v,list):
                for i,item in enumerate(v):
                    ev=self.anchor(file,pointer(sub,i))
                    record={"import_status":"not_imported" if k in ("not_imported_ids","new_candidate_ids") else "already_imported"}
                    ident=self.endpoint(item,ev)
                    self.imports.append({"id":ident,"record":record,"source":ev})
                continue
            if k in ("author","authors","authorList","authorships","affiliation","institutions","relation","relations","ids","externalIds","journal","container-title","abstract","abstractText","license","funder"):continue
            if isinstance(v,(list,dict)): self.walk(v,file,sub,owner if k in ("message","resultList","response","data") else None)
        '# Explicit import states only, independent of citation counts.'
        if any(k in d for k in ("import_status","imported","already_imported","in_library","local_status","is_imported","import_state","library_status")):
            self.imports.append({"id":n,"record":d,"source":a})
    def pdf(self,path,file):
        pages=[]; method=""
        def poppler(layout=False):
            if not shutil.which("pdftotext"):return []
            args=["pdftotext"]+(["-layout"] if layout else [])+[str(path),"-"]
            r=subprocess.run(args,capture_output=True,timeout=max(1,min(45,self.deadline-time.monotonic())))
            return r.stdout.decode("utf-8","replace").split("\f") if r.returncode==0 else []
        def pymupdf():
            import fitz
            with fitz.open(path) as doc:return [p.get_text() for p in doc]
        def pypdf():
            from pypdf import PdfReader
            return [p.extract_text() or "" for p in PdfReader(path).pages]
        for method,extract in (("pdftotext",poppler),("fitz",pymupdf),("pypdf",pypdf),("pdftotext-layout",lambda:poppler(True))):
            try:
                pages=extract()
                if any(p.strip() for p in pages):break
            except Exception:pass
        else:
            pages=[];method="pdf-info"
        while pages and not pages[-1].strip():pages.pop()
        info={}
        if not pages:
            # Literal Info dictionary strings only; no claim of extracted body.
            raw=path.read_bytes()
            for key in ("Title","Author","Subject"):
                m=re.search(rb"/"+key.encode()+rb"\s*\(([^()]*)\)",raw)
                if m:info[key]=m.group(1).decode("utf-8","replace")
            self.advisory_notes.append({"file":file,"issue":"no extractable PDF body; Info metadata only"})
        self.pdf_pages(file,pages,method,info)

    def pdf_pages(self,file,pages,method="text-fixture",info=None):
        info=info or {}; first=pages[0] if pages else info.get("Title","")
        def phrase(text):return " ".join(re.findall(r"[^\W_]+",text.casefold()))
        def content(text):return set(phrase(text).split())-{"the","of","a","an","in","and","for","to","with","on","by","from","using"}
        known=list(self.nodes.values())
        def title_hits(text):
            flat=" "+phrase(text)+" ";hits={}
            for n in known:
                t=phrase(n["title"])
                if len(t.split())>=3 and " "+t+" " in flat:hits.setdefault(t,[]).append(n)
            return hits
        def unique(matches):
            # Same DOI records count as one; avoid homonym matches.
            groups={}
            for n in matches:
                key=n["doi"] or next(iter(n["identifiers"].values()),None) or n["raw_id"] or n["id"]
                groups.setdefault(key,[]).append(n)
            return next(iter(groups.values()))[0]["id"] if len(groups)==1 else None
        top=re.split(r"\bAbstract\b|\bIntroduction\b",first,flags=re.I)[0]
        ds=sorted(set(doi(x.group()) for x in DOI.finditer(top)))
        hits=title_hits(top);matched=[n for ns in hits.values() for n in ns]
        title_dois={n["doi"] for n in matched if n["doi"]}
        title=matched[0]["title"] if len(hits)==1 else info.get("Title","")
        if not title:
            lines=[x.strip() for x in top.splitlines() if len(x.strip())>8 and not DOI.search(x) and not re.search(r"https?://|copyright|journal|volume|received|published|^article$|@",x,re.I)]
            title=" ".join(lines[:2])[:300]
            if title:self.advisory_notes.append({"file":file,"issue":"heuristic first-page title; inspect PDF"})
        anchor=self.anchor(file,"page:1" if pages else "pdf:Info",top[:350])
        owner=None
        if len(ds)==1 and (not title_dois or ds[0] in title_dois):
            owner=self.node({"doi":ds[0],"id":file,"title":title},anchor)
        elif len(hits)==1:
            owner=unique(matched)
            if owner:self.nodes[owner]["sources"].append(anchor)
        if not owner:
            owner=self.node({"id":file,"title":title},anchor)
            self.advisory_notes.append({"file":file,"issue":"PDF owner identity unconfirmed"})
        first_two=" ".join(pages[:2])
        abstract_match=re.search(r"\bAbstract\b\s*[:. -]*([\s\S]+?)(?=\b(?:Introduction|Keywords|Background|1\. Introduction)\b|$)",first_two,re.I)
        abstract=" ".join(abstract_match.group(1).split())[:2500] if abstract_match else ""
        heading=re.compile(r"^\s*(?:\d+\.?\s+)?(?:References(?: and Notes)?|Bibliography|Literature Cited|Works Cited)\b\s*[:.]?\s*(.*)$",re.I)
        stop=re.compile(r"^\s*(?:Appendix|Acknowledg(?:e)?ments|Author contributions|Supplementary information|Supporting information)\s*$",re.I)
        numbered=re.compile(r"^\s*(?:\[(\d+)\]|(\d+)[.)])\s*")
        authorstart=re.compile(r"^\s*([A-Z][^\W\d_'-]*(?:[-'][^\W\d_]+)*)\s*(?:,|\s+(?:et al\.|[A-Z]\.?))")
        yearpat=re.compile(r"\b((?:19|20)\d{2})[a-z]?\b")
        ref_lines=[];body=[];in_refs=False
        for pi,page in enumerate(pages,1):
            for li,line in enumerate(page.splitlines(),1):
                m=heading.match(line)
                if m and (not m.group(1) or numbered.match(m.group(1)) or authorstart.match(m.group(1))):
                    in_refs=True
                    if m.group(1):ref_lines.append((pi,li,m.group(1)))
                    continue
                if in_refs and stop.match(line):in_refs=False;continue
                (ref_lines if in_refs else body).append((pi,li,line))
        joined=" ".join(x[2].strip() for x in body if x[2].strip())
        intro=re.search(r"\b(?:Introduction|Methods|Results)\b",joined,re.I)
        body_excerpt=" ".join(joined[intro.start() if intro else 0:].split())[:2500]
        self.pdf_digest.append({"file":file,"method":method,"title":title,"doi":ds[0] if len(ds)==1 else None,"abstract":abstract,"body_excerpt":body_excerpt,"pages":len(pages),"text":pages})
        if not ref_lines and pages:self.advisory_notes.append({"file":file,"issue":"reference heading not found"})
        entries=[];current=[]
        for pi,li,line in ref_lines:
            if (numbered.match(line) or (authorstart.match(line) and (yearpat.search(line) or re.match(r"^\s*[^,]+,\s*[A-Z]\.",line)) and not numbered.match(current[0][2] if current else "")) or (DOI.search(line) and any(DOI.search(x[2]) for x in current) and not numbered.match(current[0][2] if current else ""))) and current:
                entries.append(current);current=[]
            if line.strip():current.append((pi,li,line))
        if current:entries.append(current)
        def context_for(label,surname,year):
            for pi in sorted({x[0] for x in body}):
                text=" ".join(x[2].strip() for x in body if x[0]==pi)
                for sentence in re.split(r"(?<!al\.)(?<!e\.g\.)(?<!i\.e\.)(?<=[.!?])\s+(?=[A-Z(])",text):
                    found=False
                    if label:
                        for group in re.findall(r"\[([0-9,;\s\u2013-]+)\]",sentence):
                            for part in re.split(r"[,;]",group):
                                nums=re.findall(r"\d+",part)
                                if len(nums)==1 and int(nums[0])==label or len(nums)==2 and int(nums[0])<=label<=int(nums[1]):found=True
                    if surname and year and re.search(r"\b"+re.escape(surname)+r"\b[^();]{0,70}(?:\(\s*)?"+year+r"[a-z]?\b",sentence,re.I):found=True
                    if found:return self.anchor(file,f"page:{pi}",sentence.strip())
        unresolved=0
        for entry in entries:
            pi,li,line=entry[0];excerpt=" ".join(" ".join(x[2].split()) for x in entry)
            ev=self.anchor(file,f"page:{pi}:line:{li}",excerpt)
            label=numbered.match(line); stripped=excerpt[label.end():] if label else excerpt
            am=authorstart.match(stripped);ym=yearpat.search(stripped)
            surname=am.group(1) if am else "";year=ym.group(1) if ym else ""
            target=None; ids=sorted({doi(m.group()) for m in DOI.finditer(excerpt)})
            explicit={}
            for key,pat in (("arxiv",r"arXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)"),("pmid",r"PMID[:\s]+(\d+)"),("pmcid",r"\b(PMC\d+)\b")):
                m=re.search(pat,excerpt,re.I)
                if m:explicit[key]=m.group(1).lower()
            if len(ids)==1:target=self.node({"doi":ids[0],**explicit},ev)
            elif not ids and explicit:target=self.node(explicit,ev)
            elif not ids:
                hits=title_hits(excerpt)
                if len(hits)==1:
                    matches=next(iter(hits.values()))
                    if surname:matches=[n for n in matches if not n["authors"] or surname.casefold() in phrase(n["authors"][0]).split()]
                    target=unique(matches)
                if not target and surname and year:
                    matches=[n for n in known if n["year"]==int(year) and n["authors"] and surname.casefold() in phrase(n["authors"][0]).split() and len(content(n["title"])&content(stripped))>=3]
                    target=unique(matches)
            if target:
                context=context_for(int(label.group(1) or label.group(2)) if label else None,surname,year)
                self.edge(owner,target,ev,context=context)
            else:unresolved+=1
        if unresolved:self.advisory_notes.append({"file":file,"issue":f"{unresolved} unresolved PDF reference entries"})
    def load(self):
        for path in sorted(self.root.rglob("*"),key=lambda p:(p.suffix.lower()==".pdf",str(p))):
            if time.monotonic()>self.deadline:
                self.issues.append({"issue":"scan time bound reached"});break
            if not path.is_file() or path.is_symlink():continue
            file=path.relative_to(self.root).as_posix()
            self.files.append({"file":file,"bytes":path.stat().st_size})
            try:
                ext=path.suffix.lower()
                if ext==".pdf":self.pdf(path,file)
                elif ext==".json":
                    data=json.loads(path.read_text(encoding="utf-8-sig"))
                    if path.name.lower()=="case.json":
                        # Case metadata is not a citation source; only explicit embedded materials.
                        for k in ("reference_graph","citation_graph","adjacency","references_by_id","cited_by_map","graph","sources","records","papers","local_import_state","import_state"):
                            if k in data:self.walk(data[k],file,pointer("",k))
                    else:self.walk(data,file)
                elif ext in (".jsonl",".ndjson"):
                    for i,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
                        if line.strip():self.walk(json.loads(line),file,f"line:{i}")
                elif ext in (".csv",".tsv"):
                    with path.open(encoding="utf-8-sig",newline="") as f:
                        for i,row in enumerate(csv.DictReader(f,delimiter="\t" if ext==".tsv" else ","),2):self.walk(row,file,f"row:{i}")
                elif ext==".xml":
                    def conv(e):
                        out=dict(e.attrib)
                        for c in e:
                            k=c.tag.split("}")[-1]; v=conv(c)
                            if k in out:out[k]=out[k]+[v] if isinstance(out[k],list) else [out[k],v]
                            else:out[k]=v
                        return out if out else (e.text or "").strip()
                    root=ET.parse(path).getroot();self.walk(conv(root),file,"xml:"+root.tag.split("}")[-1])
                elif ext==".bib":
                    for m in re.finditer(r"@\w+\s*\{([^,]+),(.*?)(?=\n@|\Z)",path.read_text(encoding="utf-8-sig"),re.S):
                        obj={"id":m.group(1)}
                        for k,v in re.findall(r'(\w+)\s*=\s*[{"]([^}"]+)',m.group(2)):obj[k.lower()]=v
                        self.node(obj,self.anchor(file,"bib:"+m.group(1)))
            except Exception as e:self.issues.append({"file":file,"issue":"parse error: "+type(e).__name__+": "+str(e)[:160]})
        for s,t,a,r in self.pending:self.edge(self.endpoint(s,a),self.endpoint(t,a),a,r)
        return {"nodes":list(self.nodes.values()),"edges":self.edges,"files":self.files,"issues":self.issues,"warnings":self.issues,"advisory_notes":self.advisory_notes,"pdf_digest":self.pdf_digest,"imports":self.imports,"requests":self.requests}
