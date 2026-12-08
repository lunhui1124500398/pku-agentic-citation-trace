"""Offline evidence extraction. All raw identifiers and edges descend from input anchors."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse, csv, hashlib, json, re, shutil, subprocess, time, tempfile
from contract_tools import read, write, contract, make_partial_skeleton, describe_contract
from pathlib import Path
import xml.etree.ElementTree as ET
import unicodedata
from html.parser import HTMLParser
from itertools import combinations

def fingerprint(s):
    return " ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",s or "").casefold()))
def tokens(s): return set(fingerprint(s).split())
def normalize_quote(s):
    s=unicodedata.normalize('NFKC',str(s)).replace('\u00ad','')
    s=s.translate(str.maketrans({'–':'-','—':'-','−':'-','‘':"'",'’':"'",'“':'"','”':'"'}))
    return ' '.join(re.sub(r'([A-Za-z])-\s+([a-z])',r'\1\2',s).casefold().split())
STOP={"the","of","a","an","in","and","for","to","with","on","by","from","using"}
def jaccard(a,b): return len(a&b)/len(a|b) if a|b else 0.

DOI=re.compile(r'10\.\d{4,9}/[^\s<>"\]\[{}]+',re.I)
def doi(value):
    m=DOI.search(str(value or ""))
    if not m:return ""
    value=m.group(0).rstrip(".,;:)").lower()
    for duplicate in re.finditer(r'10\.\d{4,9}/',value[1:]):
        index=duplicate.start()+1
        prefix=value[:index].rstrip('.,;:')
        if value[index:]==prefix or value[index:].startswith(prefix+'.'+prefix):
            return prefix
    return value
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
def bib_records(text):
    # Brace/quote-aware fields, including nested protected capitalization.
    def field(s,i):
        if i>=len(s):return '',i
        start=i; opening=s[i]
        if opening not in '{"':
            end=re.search(r'[,}]',s[i:]);j=i+end.start() if end else len(s);return s[i:j].strip(),j
        close='}' if opening=='{' else '"'; depth=1;i+=1
        while i<len(s) and depth:
            if s[i]=='\\':i+=2;continue
            if opening=='{' and s[i]=='{':depth+=1
            if s[i]==close:depth-=1
            i+=1
        return s[start+1:i-1].replace('{','').replace('}',''),i
    for m in re.finditer(r'@\w+\s*[{(]\s*([^,]+),',text):
        obj={'id':m.group(1).strip()}; i=m.end()
        while i<len(text):
            f=re.match(r'\s*,?\s*(\w+)\s*=\s*',text[i:])
            if not f:break
            key=f.group(1).lower(); value,i=field(text,i+f.end());obj[key]=value
        yield obj
def parse_unstructured_ref(text):
    text=" ".join(str(text or "").split())
    text=re.sub(r"^\s*(?:\[\d+\]|\d+[.)])\s*","",text)
    result={"doi":doi(text)}
    for key,pat in (("arxiv",r"arxiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)"),("pmid",r"PMID[:\s]+(\d+)"),("pmcid",r"\b(PMC\d+)\b")):
        m=re.search(pat,text,re.I)
        if m:result[key]=m.group(1)
    author=re.match(r"([A-Z][\w'-]+)(?:\s*,|\s+[A-Z]\b|\s+et al\.|\s*\()",text)
    if author:result["authors"]=[author.group(1)]
    # Publication years in parentheses or at the end outrank page numbers.
    year=re.search(r'\(\s*((?:19|20)\d{2})[a-z]?\s*\)',text)
    if not year:
        year=re.search(r'^.{0,100}?\b((?:19|20)\d{2})[a-z]?\s*[.,:]\s+(?=[A-Z])',text) if author else None
    if not year:
        year=re.search(r'(?<![\d\-\u2013\u2014])\b((?:19|20)\d{2})[a-z]?\s*[.)]?\s*$',text)
    if not year:year=re.search(r'\b((?:19|20)\d{2})\b',text)
    if year:result["year"]=int(year.group(1))
    tail=text
    if year and year.start()<100 and len(tokens(text[:year.start()]))<=10 and text[year.end():].strip(").,;: ") and re.search(r'\b(?:19|20)\d{2}[a-z]?\s*\)?[.,:;]',text):
        tail=text[year.end():].lstrip(").,;: ")
    elif author:
        tail=re.sub(r"^.*?\.[ ]+(?=[A-Z][a-z]{2,})","",text,count=1)
    tail=re.split(r"\.\s+(?=[A-Z]|https?://)|\s+10\.\d{4,9}/|\s+\d+\s*[,:(]",tail,maxsplit=1)[0].strip(" .,:;")
    if len(tokens(tail)-STOP)>=3 and (year or author):result.update(title=tail,title_from_reference=True)
    return result
def metadata(d):
    # Publisher and DataCite metadata aliases retain actual source anchors.
    d=dict(d)
    for target, aliases in {"title":("dc:title",),"doi":("prism:doi",),"authors":("creators","dc:creator"),"year":("prism:coverDate",),"venue":("prism:publicationName",),"abstract":("dc:description",)}.items():
        if not get(d,target):
            value=get(d,*aliases)
            if value:d[target]=value
    if not get(d,"title") and isinstance(d.get("titles"),list):
        d["title"]=next((x.get("title") for x in d["titles"] if isinstance(x,dict) and x.get("title")),"")
    if not get(d,"abstract") and isinstance(d.get("descriptions"),list):
        d["abstract"]=next((x.get("description") for x in d["descriptions"] if isinstance(x,dict) and x.get("description")),"")
    if not get(d,"type") and isinstance(d.get("types"),dict):d["type"]=get(d["types"],"resourceTypeGeneral","resourceType")
    ref=one(get(d,"unstructured","reference_text","raw_reference","citation_text"))
    parsed=parse_unstructured_ref(ref) if ref else {}
    d={**parsed,**{k:v for k,v in d.items() if v not in (None,"",[],{})}}
    if get(d,"article-title","articleTitle","article_title") and parsed.get("title"):
        d["title"]=get(d,"article-title","articleTitle","article_title");d["title_from_reference"]=False
    ext=d.get("externalIds",{}) or {}
    ids=d.get("ids",d.get("identifiers",{})) or {}
    if not isinstance(ext,dict): ext={}
    if not isinstance(ids,dict): ids={}
    di=doi(get(d,"DOI","doi","doi_url","paper_doi","work_doi","article_doi") or ext.get("DOI") or ids.get("doi") or get(d,"unstructured","reference_text"))
    title=one(get(d,"title","display_name","articleTitle","article_title","article-title","paper_title","name"))
    a=get(d,"author","authors","authorList","authorString","authorships")
    if isinstance(a,dict): a=a.get("author",[a])
    if isinstance(a,str) and " and " in a:a=[x.strip() for x in a.split(" and ")]
    if isinstance(a,str): a=[re.sub(r"^(.+?)\s+([A-Z][A-Z. -]*)$",r"\2 \1",x.strip()) for x in re.split(r";|,\s*(?=[A-Z])",a)]
    authors=[]; institutions=[]
    if isinstance(a,list):
        for x in a:
            if isinstance(x,dict):
                if isinstance(x.get("author"),dict): name=one(x["author"])
                else: name=one(get(x,"name","display_name","fullName","ce:indexed-name","$")) or " ".join(str(x.get(k,"")) for k in ("given","family")).strip() or " ".join(str(x.get(k,"")) for k in ("givenName","familyName")).strip()
                if not name: name=one(get(x,"lastName","surname"))
                aff=x.get("affiliation",x.get("institutions",[])) or []
                for inst in aff if isinstance(aff,list) else [aff]:
                    if one(inst): institutions.append(one(inst))
            else: name=one(x)
            if name: authors.append(name)
    y=get(d,"year","publication_year","pubYear","publicationYear","published_year","firstPublicationDate","publication_date","publicationDate")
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
    raw=one(get(d,"id","paperId","paper_id","work_id","workId","canonical_work_id","canonical_id","node_id","UID","identifier","articleId"))
    if raw and str(d.get("source","")).upper()=="MED": ident["pmid"]=raw.lower()
    if raw and str(d.get("source","")).upper()=="PMC": ident["pmcid"]=raw.lower()
    if re.fullmatch(r"W\d+",raw.split("/")[-1],re.I): ident["openalex"]=raw.split("/")[-1].lower()
    if raw and not di: di=doi(raw)
    if di.startswith('10.48550/arxiv.'):
        ident.setdefault('arxiv',re.sub(r'v\d+$','',di.split('10.48550/arxiv.',1)[1]))
    if raw and re.match(r'^arxiv:',raw,re.I):
        ident.setdefault('arxiv',re.sub(r'v\d+$','',raw.split(':',1)[1].lower()))
    if not raw and not title and not di and not ident and isinstance(d.get("articleId"),str):raw=d["articleId"]
    return {"doi":di,"title":title,"authors":authors,"institutions":sorted(set(institutions)),
            "year":int(ym.group()) if ym else None,"identifiers":ident,"raw_id":raw,
            "venue":one(get(d,"container-title","journalTitle","journal","venue")),
            "type":"preprint" if str(d.get("source","")).upper()=="PPR" else one(get(d,"type","publication_type","pubType","genre")),
            "title_from_reference":bool(d.get("title_from_reference")),
            "abstract":one(get(d,"abstract","abstractText","description"))[:2500],
            "reference_text":one(get(d,"unstructured","reference_text","raw_reference","citation_text"))[:500],
            "citation_count":next((d[k] for k in ("is-referenced-by-count","citedByCount","cited_by_count","citationCount") if k in d and d[k] is not None),None),
            "relations":d.get("relation",d.get("relations",{})), "related_identifiers":d.get("relatedIdentifiers",d.get("related_identifiers",[])),
            "flags": [k for k in ("is_retracted","retracted","isRetracted") if d.get(k) is True]}

def parse_extra(text, ext):
    if ext in ('.yaml','.yml'):
        def scalar(s):
            s=s.strip()
            try:return json.loads(s)
            except ValueError:
                if s.startswith('[') and s.endswith(']'):return [scalar(v) for v in s[1:-1].split(',') if v.strip()]
                return s.strip("'\"")
        rows=[(len(line)-len(line.lstrip()),line.strip()) for line in text.splitlines() if line.strip() and not line.lstrip().startswith(('#','---'))]
        def block(i,indent):
            seq=rows[i][1]=='-' or rows[i][1].startswith('- '); obj=[] if seq else {}
            while i<len(rows) and rows[i][0]==indent:
                value=rows[i][1]
                if seq and value!='-' and not value.startswith('- '):break
                i+=1
                if seq:
                    value=value[2:].strip()
                    if not value and i<len(rows) and rows[i][0]>indent:item,i=block(i,rows[i][0])
                    elif re.match(r'\w[\w -]*:\s',value):
                        key,val=value.split(':',1);item={key:scalar(val)}
                        if i<len(rows) and rows[i][0]>indent:
                            more,i=block(i,rows[i][0]);item.update(more if isinstance(more,dict) else {})
                    else:item=scalar(value)
                    obj.append(item)
                elif ':' in value:
                    key,val=value.split(':',1)
                    if not val.strip() and i<len(rows) and (rows[i][0]>indent or rows[i][0]==indent and rows[i][1].startswith('- ')):obj[key],i=block(i,rows[i][0])
                    else:obj[key]=scalar(val)
            return obj,i
        if rows:yield block(0,rows[0][0])[0]
    elif ext in ('.html','.htm'):
        class Parser(HTMLParser):
            def __init__(self):super().__init__();self.meta={};self.rows=[];self.row=None;self.cell=None
            def handle_starttag(self,tag,attrs):
                a=dict(attrs);name=a.get('name','').lower()
                if tag=='meta' and name.startswith('citation_'):
                    key={'publication_date':'year','date':'year','journal_title':'venue','author':'authors'}.get(name[9:],name[9:])
                    if key=='authors':self.meta.setdefault(key,[]).append(a.get('content',''))
                    else:self.meta[key]=a.get('content','')
                if tag=='tr':self.row=[]
                if tag in ('td','th') and self.row is not None:self.cell=[]
            def handle_data(self,data):
                if self.cell is not None:self.cell.append(data)
            def handle_endtag(self,tag):
                if tag in ('td','th') and self.cell is not None:self.row.append(' '.join(self.cell).strip());self.cell=None
                if tag=='tr' and self.row:self.rows.append(self.row);self.row=None
        p=Parser();p.feed(text)
        if p.meta:yield p.meta
        if p.rows:
            for row in p.rows[1:]:yield dict(zip([x.lower().replace(' ','_') for x in p.rows[0]],row))
    elif ext=='.nbib' or re.search(r'^PMID\s*-',text,re.M):
        for chunk in re.split(r'\n\s*\n',text):
            obj={};key=None
            for line in chunk.splitlines():
                m=re.match(r'([A-Z]{2,4})\s*-\s*(.*)',line)
                if m:
                    tag,val=m.groups();key={'PMID':'pmid','TI':'title','AB':'abstract','DP':'year','AID':'doi','FAU':'authors','AU':'authors'}.get(tag)
                    if key=='authors':obj.setdefault(key,[]).append(val)
                    elif key=='doi':
                        if doi(val):obj[key]=doi(val)
                    elif key:obj[key]=val
                elif key in ('title','abstract') and line.startswith(' '):obj[key]+=' '+line.strip()
            if obj:yield obj
    elif re.search(r'^@\w+\s*[{(]',text,re.M):yield from bib_records(text)
    elif re.search(r'^TY  -',text,re.M):
        for chunk in text.split('ER  -'):
            obj={}
            for tag,val in re.findall(r'^([A-Z0-9]{2})  - (.*)',chunk,re.M):
                key={'TI':'title','T1':'title','DO':'doi','PY':'year','ID':'id','AB':'abstract','AU':'authors'}.get(tag)
                if key=='authors':obj.setdefault(key,[]).append(val)
                elif key:obj[key]=val
            if obj:yield obj
    else:
        lines=text.splitlines()
        if lines and any(x in lines[0].lower() for x in ('title','doi','pmid')) and any(d in lines[0] for d in (',','\t')):
            yield from csv.DictReader(lines,delimiter='\t' if '\t' in lines[0] else ',')
        else:
            for line in lines:
                if DOI.search(line) or re.match(r'^\s*(?:\[\d+\]|\d+[.)])',line):yield {'unstructured':line}

class Loader:
    def __init__(self, root, deadline=None, work=None, output=None):
        self.root=Path(root); self.work=Path(work or root); self.discrepancies=[]; self.deadline=deadline or time.monotonic()+700
        self.output=Path(output).resolve() if output is not None else None
        self.nodes={}; self.edges=[]; self.issues=[]; self.files=[]; self.imports=[]; self.alias={}; self.pending=[]; self.requests=[]; self.advisory_notes=[]; self.pdf_digest=[]
        self.source_paths={};self.diagnostics={'empty_files':[],'unprocessed_keys':{},'unresolved_pdf_references':{}}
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
            m.update(id=n,sources=[a],namespace=a["file"],reference_mention=bool(m['reference_text'] or re.search(r'/(?:reference|references|referenceList|referenced_works|citations|citationList)/',a['locator'],re.I)),import_mention=any(k in obj for k in ('import_status','imported','already_imported','local_status','in_library','is_imported','library_status')),pdf_file=one(get(obj,"pdf_file","pdf_path","file_path","filename")),label=one(get(obj,"domain","topic","domain_label","label"))); self.nodes[n]=m
            for token in [m["raw_id"],m["doi"],*m["identifiers"].values()]:
                if token: self.alias.setdefault(str(token).lower(),[]).append(n)
        return n
    def edge(self,s,t,a,relation="cites",context=None):
        if not s or not t or s==t:return
        if any(self.nodes.get(k,{}).get('reference_text') for k in (s,t)):a={**a,'unstructured_reference':True}
        e={"source":s,"target":t,"relation":relation,"evidence":[a]}
        if context:e["context"]=context
        self.edges.append(e)
    def endpoint(self,x,a):
        if isinstance(x,dict):
            for key in ("citedPaper","citingPaper","citing","citing_id","cited","cited_id","paper","work"):
                if isinstance(x.get(key),(dict,str,int)):return self.endpoint(x[key],a)
            return self.node(x,a)
        if isinstance(x,(str,int)):
            key=str(x).lower()
            return self.node(str(x),a)
    def walk(self,d,file,p="",owner=None):
        if isinstance(d,list):
            for i,x in enumerate(d): self.walk(x,file,pointer(p,i),owner)
            return
        if not isinstance(d,dict):return
        a=self.anchor(file,p or "/")
        if "status" in d and "import_status" not in d:
            status=str(d['status']).lower().replace(' ','_')
            if status in ('imported','already_imported','not_imported','pending_import','explicit_not_imported') or re.search(r'import|library',file+'/'+p,re.I) and status in ('new','existing','unknown'):
                d={**d,'import_status':d['status']}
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
        if not owner and isinstance(d.get("coredata"),dict):
            owner=self.node(d["coredata"],self.anchor(file,pointer(p,"coredata")),False)
        # Explicit owner identifiers on response wrappers, not filename inference.
        if not owner:
            request=d.get("request")
            if isinstance(request,dict):self.requests.append({"source":self.anchor(file,pointer(p,"request")),"observed_request":{k:v for k,v in request.items() if isinstance(v,(str,int,float,bool)) and len(str(v))<=500}})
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
        def related_endpoint(item):
            if isinstance(item,dict):
                ident=get(item,"relatedIdentifier","related_identifier","id","DOI","doi")
                kind=str(get(item,"relatedIdentifierType","related_identifier_type","id-type")).lower()
                if ident and kind in ("pmid","pmcid","arxiv","openalex"):return {kind:ident}
                return ident or item
            return item
        def relation_target(kind,item,loc):
            key=re.sub(r"[^a-z]","",kind.lower())
            target=self.endpoint(related_endpoint(item),self.anchor(file,loc))
            if key in ("cites","references"):self.edge(owner,target,self.anchor(file,loc))
            elif key in ("iscitedby","isreferencedby"):self.edge(target,owner,self.anchor(file,loc))
        for k,v in d.items():
            sub=pointer(p,k)
            if owner and k in ("relation","relations") and isinstance(v,dict):
                for kind,items in v.items():
                    for i,item in enumerate(items if isinstance(items,list) else [items]):
                        loc=pointer(sub,kind)
                        relation_target(kind,item,pointer(loc,i) if isinstance(items,list) else loc)
                continue
            if owner and k in ("relatedIdentifiers","related_identifiers") and isinstance(v,list):
                for i,item in enumerate(v):
                    if isinstance(item,dict):relation_target(str(get(item,"relationType","relation_type")),item,pointer(sub,i))
                continue
            if owner and k=="bibrecord" and isinstance(v,dict):
                tail=v.get("tail",{}); bib=tail.get("bibliography",{}) if isinstance(tail,dict) else {}
                refs=bib.get("reference",[]) if isinstance(bib,dict) else []
                for i,ref in enumerate(refs if isinstance(refs,list) else [refs]):
                    if not isinstance(ref,dict):continue
                    info=ref.get("ref-info",{}) or {}
                    raw=one(get(ref,"ref-fulltext","refFulltext"))
                    title=info.get("ref-title",{}) if isinstance(info,dict) else {}
                    if isinstance(title,dict):title=get(title,"ref-titletext","title")
                    rec={"unstructured":raw,"title":one(title),"doi":doi(json.dumps(info,ensure_ascii=False)) or doi(raw)}
                    if isinstance(info,dict):
                        year=info.get('ref-publicationyear',{})
                        rec['year']=get(year,'@first','@year','year') if isinstance(year,dict) else year
                        authors=info.get('ref-authors',{})
                        authors=authors.get('author',[]) if isinstance(authors,dict) else authors
                        rec['authors']=[one(get(a,'ce:indexed-name','ce:surname','surname','name')) for a in (authors if isinstance(authors,list) else [authors]) if isinstance(a,dict)]
                    loc=pointer(pointer(pointer(sub,"tail"),"bibliography"),"reference")
                    ev=self.anchor(file,pointer(loc,i) if isinstance(refs,list) else loc)
                    self.edge(owner,self.node(rec,ev),ev)
                continue
            if k in ("nodes","works") and isinstance(v,dict):
                for ident,item in v.items():
                    if isinstance(item,dict):
                        obj=dict(item); obj.setdefault("id",ident)
                        self.node(obj,self.anchor(file,pointer(sub,ident)))
                        self.walk(obj,file,pointer(sub,ident))
                continue
            if k in ("adjacency","adjacency_list","reference_graph","citation_graph","references_by_id","outgoing","cites_map","cited_by_map","citations_map","incoming") and isinstance(v,dict) and not owner:
                if not v or all(isinstance(items,list) for items in v.values()) and not set(v)&{"nodes","edges","works","records","items","results","data"}:
                    direction=orientation(sub) if k=="adjacency" and not re.search(r"reference_graph|references_by_id|cited_by_map|citations_map|outgoing|incoming|cites_map",sub,re.I) else orientation(file+"/"+sub)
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
                if isinstance(v,dict):v=[v]
                if isinstance(v,list):
                    for i,x in enumerate(v):
                        loc=pointer(sub,i); ev=self.anchor(file,loc)
                        item_incoming=k in incoming
                        item_directed=k in outgoing|incoming
                        if isinstance(x,dict):
                            if any(key in x for key in ("citingPaper","citing","citing_id")):item_incoming=True;item_directed=True
                            elif any(key in x for key in ("citedPaper","cited","cited_id")):item_incoming=False;item_directed=True
                            for wrap in ("citedPaper","citingPaper","citing","citing_id","cited","cited_id","paper","work"):
                                if isinstance(x.get(wrap),(dict,str,int)): x=x[wrap];ev=self.anchor(file,pointer(loc,wrap));break
                        target=self.endpoint(x,ev)
                        rel="cites" if item_directed else "undirected_or_ambiguous"
                        self.edge(target,owner,ev,rel) if item_incoming else self.edge(owner,target,ev,rel)
                        if isinstance(x,dict):self.walk(x,file,ev["locator"])
                    continue
            if k in ("local_import_state","import_state","library_status","library_state","incremental_import") and isinstance(v,dict) and v and all(isinstance(item,(str,bool)) for item in v.values()):
                for ident,status in v.items():
                    ev=self.anchor(file,pointer(sub,ident))
                    record={"imported":status} if isinstance(status,bool) else {"import_status":status}
                    self.imports.append({"id":self.endpoint(ident,ev),"record":record,"source":ev})
                continue
            if k in ("already_imported","imported","imported_ids","already_imported_ids","imported_papers","existing_library","not_imported","not_imported_ids","new_candidate_ids","newly_discovered") and isinstance(v,list):
                for i,item in enumerate(v):
                    ev=self.anchor(file,pointer(sub,i))
                    record={"import_status":"not_imported" if k in ("not_imported","not_imported_ids","new_candidate_ids","newly_discovered") else "already_imported"}
                    ident=self.endpoint(item,ev)
                    self.imports.append({"id":ident,"record":record,"source":ev})
                continue
            if k in ("author","authors","authorList","authorships","creators","titles","descriptions","affiliation","institutions","relation","relations","relatedIdentifiers","related_identifiers","ids","externalIds","journal","container-title","abstract","abstractText","license","funder"):continue
            if isinstance(v,(list,dict)): self.walk(v,file,sub,owner if k in ("message","resultList","response","data","attributes") else None)
        '# Explicit import states only, independent of citation counts.'
        if any(k in d for k in ("import_status","imported","already_imported","in_library","local_status","is_imported","import_state","library_status")):
            self.imports.append({"id":n,"record":{k:d[k] for k in ("import_status","imported","already_imported","in_library","local_status","is_imported","import_state","library_status") if k in d},"source":a})
    def pdf(self,path,file):
        pages=[]; method=""
        def poppler(layout=False):
            if not shutil.which("pdftotext"):return []
            args=["pdftotext"]+(["-layout"] if layout else [])+[str(path),"-"]
            r=subprocess.run(args,capture_output=True,timeout=max(1,min(45,self.deadline-time.monotonic())))
            return r.stdout.decode("utf-8","replace").split("\f") if r.returncode==0 else []
        def pymupdf():
            import fitz
            def page_text(p):
                blocks=[b for b in p.get_text('blocks') if len(b)>6 and b[6]==0]
                mid=p.rect.width/2; left=[b for b in blocks if b[2]<=mid+10];right=[b for b in blocks if b[0]>=mid-10]
                if len(left)>=2 and len(right)>=2:
                    full=[b for b in blocks if b not in left and b not in right]; ordered=[]; remaining=left+right
                    for b in sorted(full,key=lambda b:b[1]):
                        band=[x for x in remaining if x[1]<b[1]];ordered+=sorted(band,key=lambda x:(x in right,x[1]));remaining=[x for x in remaining if x not in band];ordered.append(b)
                    ordered+=sorted(remaining,key=lambda x:(x in right,x[1]))
                    return '\n'.join(b[4] for b in ordered)
                return p.get_text(sort=True)
            with fitz.open(path) as doc:return [page_text(p) for p in doc]
        def pypdf():
            from pypdf import PdfReader
            return [p.extract_text() or "" for p in PdfReader(path).pages]
        def quality(ps):return sum(len(p.strip())-15*(p.count('\ufffd')+p.count('\x00'))-5*len(re.findall(r'\(cid:\d+\)',p))+100*len(re.findall(r'^\s*(?:References\b|Bibliography\b|\[\d+\]|\d+\.)',p,re.M|re.I)) for p in ps)
        choices=[]
        for technique,extract in (("pdftotext",poppler),("fitz",pymupdf),("pypdf",pypdf),("pdftotext-layout",lambda:poppler(True))):
            try:
                ps=extract()
                if ps:choices.append((quality(ps),technique,ps))
                if quality(ps)>=80 and sum(p.count('\ufffd') for p in ps)<max(1,quality(ps)*.002) and technique=='fitz':break
            except Exception:pass
        if choices:_,method,pages=max(choices,key=lambda x:x[0])
        if pages and not pages[-1].strip() and method.startswith('pdftotext'):pages.pop()
        if (not pages or any(len(p.strip())<80 for p in pages)) and shutil.which('pdftoppm') and shutil.which('tesseract'):
            if not pages:
                counts=re.findall(rb'/Count\s+(\d+)',path.read_bytes())
                pages=['']*min(max(map(int,counts),default=1),1000)
            deadline=min(self.deadline,time.monotonic()+20)
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    low=sorted([i for i,p in enumerate(pages) if len(p.strip())<80],key=lambda i:(i not in (0,len(pages)-1),-i))
                    for i in low:
                        remaining=deadline-time.monotonic()
                        if remaining<=0:break
                        prefix=Path(tmp)/f'p{i}'
                        subprocess.run(['pdftoppm','-png','-singlefile','-f',str(i+1),'-l',str(i+1),'-r','120',str(path),str(prefix)],capture_output=True,timeout=remaining,check=True)
                        remaining=deadline-time.monotonic()
                        if remaining<=0:break
                        ocr=subprocess.run(['tesseract',str(prefix.with_suffix('.png')),'stdout'],capture_output=True,timeout=remaining,check=True).stdout.decode('utf-8','replace')
                        if len(ocr.strip())>len(pages[i].strip()):
                            pages[i]=ocr
                            if '+ocr' not in method:method=(method or 'pdf')+'+ocr'
            except (OSError,subprocess.SubprocessError):pass
        if not any(p.strip() for p in pages):pages=[];method="pdf-info"
        elif any(len(p.strip())<80 for p in pages):self.advisory_notes.append({'file':file,'issue':'Low-text PDF pages require manual inspection'})
        info={}
        if not pages:
            # Literal Info dictionary strings only; no claim of extracted body.
            raw=path.read_bytes()
            for key in ("Title","Author","Subject","Keywords","CreationDate"):
                m=re.search(rb"/"+key.encode()+rb"\s*\(([^()]*)\)",raw)
                if m:info[key]=m.group(1).decode("utf-8","replace")
            self.advisory_notes.append({"file":file,"issue":"no extractable PDF body; Info metadata only"})
            counts=re.findall(rb"/Count\s+(\d+)",raw)
            if counts:
                for entry in self.files:
                    if entry["file"]==file:entry["page_count"]=max(map(int,counts))
        self.pdf_pages(file,pages,method,info)
        for item in self.files:
            if item["file"]==file and pages:item["page_count"]=len(pages)
            if item["file"]==file and "page_count" in item:self.pdf_digest[-1]["page_count"]=item["page_count"]

    def pdf_pages(self,file,pages,method="text-fixture",info=None):
        info=info or {}; first=pages[0] if pages else "\n".join(info.get(k,"") for k in ("Title","Author","Subject","Keywords"))
        def phrase(text):return " ".join(re.findall(r"[^\W_]+",text.casefold()))
        def content(text):return set(phrase(text).split())-{"the","of","a","an","in","and","for","to","with","on","by","from","using"}
        known=[n for n in self.nodes.values() if n['type']!='pdf_full' and not n['reference_mention']]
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
        title=info.get("Title","") if not pages else (matched[0]["title"] if len(hits)==1 else info.get("Title",""))
        if not title:
            lines=[x.strip() for x in top.splitlines() if len(x.strip())>8 and not DOI.search(x) and not re.search(r"https?://|copyright|journal|volume|received|published|^article$|@",x,re.I)]
            title=" ".join(lines[:1])[:300]
            if len(lines)>1 and not re.search(r"[,;]|\b(?:19|20)\d{2}\b|\bet al\b",lines[1]) and len(lines[1].split())>5:title+=" "+lines[1]
            if title:self.advisory_notes.append({"file":file,"issue":"heuristic first-page title; inspect PDF"})
        anchor=self.anchor(file,"page:1" if pages else "pdf:Info",top[:350])
        owner=None
        years=re.findall(r"\b(?:19|20)\d{2}\b",top)
        year=int(years[0]) if years else None
        if not year and re.match(r"D:(?:19|20)\d{2}",info.get("CreationDate","")):year=int(info["CreationDate"][2:6])
        matched_author=matched[0]["authors"] if len(hits)==1 else []
        author_lines=[x.strip() for x in top.splitlines() if x.strip() and x.strip() not in title and not DOI.search(x) and not re.search(r"copyright|published|received|journal|https?://|@|^\d",x,re.I)]
        pdf_authors=([x.strip() for x in re.split(r",|;| and ",author_lines[0]) if x.strip()] if author_lines else matched_author)
        if info.get("Author"):pdf_authors=[x.strip() for x in re.split(r";|,| and ",info["Author"]) if x.strip()]
        ids={}
        for key,pat in (("arxiv",r"arXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)"),("pmid",r"PMID[:\s]+(\d+)"),("pmcid",r"\b(PMC\d+)\b")):
            m=re.search(pat,top,re.I)
            if m:ids[key]=m.group(1).lower()
        if len(ds)==1:
            owner=self.node({"doi":ds[0],"id":file,"title":title,"authors":pdf_authors,"year":year,**ids},anchor)
        if not owner:
            owner=self.node({"id":file,"title":title,"authors":pdf_authors,"year":year,**ids},anchor)
            self.advisory_notes.append({"file":file,"issue":"PDF owner identity unconfirmed"})
        first_two=" ".join(pages[:2])
        abstract_match=re.search(r"\bAbstract\b\s*[:. -]*([\s\S]+?)(?=\b(?:Introduction|Keywords|Background|1\. Introduction)\b|$)",first_two,re.I)
        abstract=" ".join(abstract_match.group(1).split())[:2500] if abstract_match else ""
        if owner:
            node=self.nodes[owner]
            node["type"]="pdf_full"
            if abstract:node["abstract"]=abstract
            if pdf_authors and not node["authors"]:node["authors"]=pdf_authors
            if year and not node["year"]:node["year"]=year
            node["identifiers"].update(ids)
        # Paired filenames and explicit PDF paths are evidence of a metadata pairing.
        stem=Path(file).stem.casefold()
        for n in known:
            paired=any(Path(a["file"]).stem.casefold()==stem and a["file"]!=file for a in n["sources"]) or (n.get("pdf_file") and Path(n["pdf_file"]).name.casefold()==Path(file).name.casefold())
            if not paired:continue
            differences=[]
            if title and n["title"] and jaccard(tokens(title),tokens(n["title"]))<0.5:differences.append("title")
            if ds and n["doi"] and n["doi"] not in ds:differences.append("doi")
            if year and n["year"] and year!=n["year"]:differences.append("year")
            if abstract and n["abstract"] and jaccard(tokens(abstract),tokens(n["abstract"]))<0.05:differences.append("topic")
            if n.get("label") and abstract and not (tokens(n["label"]) & tokens(title+" "+abstract)):differences.append("domain_label_review")
            if differences:self.discrepancies.append({"file":file,"metadata_file":n["sources"][0]["file"],"fields":differences,"pdf_title":title,"metadata_title":n["title"],"pdf_year":year,"metadata_year":n["year"],"pdf_doi":ds[0] if len(ds)==1 else None,"metadata_doi":n["doi"]})
        years_in_name=set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',stem))
        if year and len(years_in_name)==1 and str(year) not in years_in_name:
            self.discrepancies.append({'file':file,'metadata_file':file,'fields':['filename_year'],'pdf_title':title,'metadata_title':stem,'pdf_year':year,'metadata_year':int(next(iter(years_in_name))),'pdf_doi':ds[0] if len(ds)==1 else None,'metadata_doi':''})
        heading=re.compile(r"^\s*(?:\d+\.?\s+)?(?:References(?: and Notes)?|Bibliography|Literature Cited|Works Cited)\b\s*[:.]?\s*(.*)$",re.I)
        stop=re.compile(r"^\s*(?:Appendix|Acknowledg(?:e)?ments|Author contributions|Supplementary information|Supporting information)\s*$",re.I)
        numbered=re.compile(r"^\s*(?:\[(\d+)\]|(\d+)[.)])\s*")
        authorstart=re.compile(r"^\s*([A-Z][^\W\d_'-]*(?:[-'][^\W\d_]+)*)\s*(?:,|\s*\((?:19|20)\d{2}|\s+(?:et al\.|[A-Z]\.?))")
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
        if not ref_lines and len(pages)>1:
            tail=[x for x in body if x[0]>=max(2,len(pages)-2)]
            starts=[i for i,x in enumerate(tail) if numbered.match(x[2]) or authorstart.match(x[2]) and yearpat.search(x[2])]
            if len(starts)>=3:
                numbers=[numbered.match(tail[i][2]) for i in starts]
                sequential=all(numbers) and all(int(b.group(1) or b.group(2))==int(a.group(1) or a.group(2))+1 for a,b in zip(numbers,numbers[1:]))
                structured=all(not n for n in numbers) and all(yearpat.search(tail[i][2]) for i in starts)
                if sequential or structured:ref_lines=tail[starts[0]:];body=[x for x in body if x not in ref_lines]
        joined=" ".join(x[2].strip() for x in body if x[2].strip())
        intro=re.search(r"\b(?:Introduction|Methods|Results)\b",joined,re.I)
        body_excerpt=" ".join(joined[intro.start() if intro else 0:].split())[:1200]
        previews={}
        for key,pattern in [('introduction',r'\bIntroduction\b'),('methods_data',r'\b(?:Materials and Methods|Methods|Data and Methods|Data)\b'),('results_discussion',r'\b(?:Results|Discussion)\b')]:
            match_section=re.search(pattern,joined,re.I)
            if match_section:previews[key]=' '.join(joined[match_section.start():].split())[:400]
        text_file="pdf_texts/"+digest(file)+".txt"
        target_file=self.work/text_file
        target_file.parent.mkdir(parents=True,exist_ok=True)
        marked_text="\n".join(f"[page:{i}]\n{page}" for i,page in enumerate(pages,1))[:250000]
        target_file.write_text(marked_text,encoding="utf-8",newline="\n")
        text_hash=hashlib.sha256(" ".join(re.sub(r"\[page:\d+\]", "", marked_text).split()).encode("utf-8")).hexdigest() if pages else None
        self.pdf_digest.append({"file":file,"owner":owner,"method":method,"title":title,"doi":ds[0] if len(ds)==1 else None,"year":year,"authors":pdf_authors,"abstract":abstract,"body_preview":body_excerpt if not previews else ' '.join(previews.values())[:1200],"page_count":len(pages),"text_file":text_file,"normalized_text_sha256":text_hash})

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
                        numeric=r'[0-9,;\s\u2013-]+'
                        groups=re.findall(r'\[('+numeric+r')\]|\(('+numeric+r')\)(?!\s*(?:%|mm\b|nm\b|s\b|K\b))',sentence)
                        groups=[a or b for a,b in groups]
                        groups+=re.findall(r'(?<=[A-Za-z])([0-9]+(?:[,;]\s*[0-9]+)+)(?![\w%-]|\.\d|\s*(?:%|mm\b|nm\b|s\b|K\b))',sentence)
                        groups+=[s.translate(str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹','0123456789')) for s in re.findall(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+(?:[,;]\s*[⁰¹²³⁴⁵⁶⁷⁸⁹]+)*',sentence)]
                        for group in groups:
                            for part in re.split(r"[,;]",group):
                                nums=[int(n) for n in re.findall(r"\d+",part)]
                                if not nums or not all(1<=n<=len(entries) for n in nums):continue
                                if len(nums)==1 and nums[0]==label or len(nums)==2 and nums[0]<=label<=nums[1]:found=True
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
            if len(ids)==1:target=self.node({"doi":ids[0],"unstructured":stripped,**explicit},ev)
            elif not ids and explicit:target=self.node({"unstructured":stripped,**explicit},ev)
            elif not ids:target=self.node({"unstructured":stripped},ev)
            if target:
                context=context_for(int(label.group(1) or label.group(2)) if label else None,surname,year)
                if context:
                    quote=context.get("excerpt","").lower()
                    context["cue"]=next((cue for cue,pat in (("method_or_dataset",r"\b(use|used|method|dataset|adopt)"),("extension_or_improvement",r"extend|improv|build on"),("critique_or_limitation",r"limit|critic|fail"),("comparison_or_background",r"compar|background|related")) if re.search(pat,quote)),"unclassified")
                self.edge(owner,target,ev,context=context)
            else:
                unresolved+=1
                samples=self.diagnostics['unresolved_pdf_references'].setdefault(file,[])
                if len(samples)<5:samples.append(excerpt[:250])
        if unresolved:self.advisory_notes.append({"file":file,"issue":f"{unresolved} unresolved PDF reference entries"})
    def load(self,extra=()):
        roots=resource_roots(self.root)
        paths=set(extra)|{p for root in roots if root.is_dir() for p in root.rglob('*') if not set(p.relative_to(root).parts)&{'work','output','scripts','.git','__pycache__'}}
        for path in sorted(paths,key=lambda p:(p.suffix.lower()==".pdf",str(p))):
            if time.monotonic()>self.deadline:
                self.issues.append({"issue":"scan time bound reached"});break
            if not path.is_file() or path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent!=self.root):continue
            if path.resolve().is_relative_to(self.work.resolve()) and self.work.resolve()!=self.root.resolve():continue
            if self.output is not None and self.output!=self.root.resolve() and path.resolve().is_relative_to(self.output):continue
            base=next((r for r in roots if path.resolve().is_relative_to(r)),self.root)
            if set(path.resolve().relative_to(base.resolve()).parts)&{'work','output','scripts','.git','__pycache__'}:continue
            file=path.resolve().relative_to(base.resolve()).as_posix()
            if base.resolve()!=self.root.resolve():file=base.name+'/'+file
            if file in self.source_paths and self.source_paths[file]!=str(path.resolve()):file=digest(str(base))+'/'+file
            self.source_paths[file]=str(path.resolve())
            self.files.append({"file":file,"bytes":path.stat().st_size})
            before=(len(self.nodes),len(self.edges)+len(self.pending),len(self.imports))
            try:
                ext=path.suffix.lower()
                if ext==".pdf":self.pdf(path,file)
                elif ext==".json":
                    data=json.loads(path.read_text(encoding="utf-8-sig"))
                    if path.name.lower()=="case.json":
                        # Case metadata is not a citation source; only explicit embedded materials.
                        for k in ("reference_graph","citation_graph","adjacency","references_by_id","cited_by_map","graph","sources","records","papers","local_import_state","import_state","works","documents","materials","artifacts","snapshots","library","library_state","imported_papers","existing_library","incremental_import"):
                            if k in data:self.walk({k:data[k]},file)
                    else:self.walk(data,file)
                    if isinstance(data,dict) and path.name!='case.json':
                        used={a['locator'].split('/')[1] for n in self.nodes.values() for a in n['sources'] if a['file']==file and a['locator'].startswith('/') and len(a['locator'].split('/'))>1}
                        missing=[k for k,v in data.items() if isinstance(v,(list,dict)) and k not in used and k not in ('request','metadata','message','resultList')]
                        if missing:self.diagnostics['unprocessed_keys'][file]=missing[:20]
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
                    root=ET.parse(path).getroot()
                    for element in root.iter():element.tag=element.tag.split("}")[-1]
                    articles=[root] if root.tag=="article" else root.findall(".//article")
                    handled=False
                    def xml_text(element):
                        return " ".join(" ".join(element.itertext()).split()) if element is not None else ""
                    for ai,article in enumerate(articles):
                        meta=article.find(".//article-meta")
                        if meta is None:continue
                        handled=True
                        record={"title":xml_text(meta.find(".//article-title")),"abstract":xml_text(meta.find("abstract")),
                                "year":xml_text(meta.find(".//pub-date/year")),"authors":[],"references":[]}
                        for aid in meta.findall("article-id"):
                            kind=aid.get("pub-id-type","").lower()
                            if kind in ("doi","pmid","pmcid","arxiv"):record[kind]=xml_text(aid)
                        for name in meta.findall(".//contrib/name"):
                            author=" ".join(xml_text(name.find(k)) for k in ("given-names","surname")).strip()
                            if author:record["authors"].append(author)
                        for ref in article.findall(".//ref-list/ref"):
                            item={"title":xml_text(ref.find(".//article-title")),"year":xml_text(ref.find(".//year")),
                                  "unstructured":xml_text(ref)}
                            for pubid in ref.findall(".//pub-id"):
                                kind=pubid.get("pub-id-type","").lower()
                                if kind in ("doi","pmid","pmcid","arxiv"):item[kind]=xml_text(pubid)
                            record["references"].append(item)
                        self.walk(record,file,f"xml:article:{ai+1}")
                    for ai,article in enumerate(root.findall('.//PubmedArticle') if root.tag!='PubmedArticle' else [root]):
                        handled=True; meta=article.find('.//Article')
                        if meta is None:continue
                        rec={'title':xml_text(meta.find('.//ArticleTitle')),'abstract':xml_text(meta.find('.//Abstract')),'year':xml_text(meta.find('.//PubDate/Year')),'pmid':xml_text(article.find('.//PMID')),'authors':[],'references':[]}
                        for author in meta.findall('.//Author'):
                            rec['authors'].append(' '.join(xml_text(author.find(k)) for k in ('ForeName','LastName')).strip())
                        for ident in article.findall('.//ArticleIdList/ArticleId'):
                            k=ident.get('IdType','').lower()
                            if k in ('doi','pmid','pmcid'):rec[k]=xml_text(ident)
                        for ref in article.findall('.//ReferenceList/Reference'):
                            item={'unstructured':xml_text(ref.find('Citation'))}
                            for ident in ref.findall('.//ArticleId'):
                                k=ident.get('IdType','').lower()
                                if k in ('doi','pmid','pmcid'):item[k]=xml_text(ident)
                            rec['references'].append(item)
                        self.walk(rec,file,f'xml:pubmed:{ai+1}')
                    if not handled:self.walk(conv(root),file,"xml:"+root.tag)
                elif ext==".ris":
                    obj={}
                    for line in path.read_text(encoding="utf-8-sig").splitlines():
                        m=re.match(r"([A-Z0-9]{2})  - (.*)",line)
                        if not m:continue
                        key,value=m.groups()
                        if key=="ER":
                            self.node(obj,self.anchor(file,"ris:"+str(len(self.nodes))))
                            obj={}
                        elif key in ("AU","A1"):obj.setdefault("authors",[]).append(value)
                        elif key in ("TI","T1","DO","PY","ID","AB"):obj[{"TI":"title","T1":"title","DO":"doi","PY":"year","ID":"id","AB":"abstract"}[key]]=value
                    if obj:self.node(obj,self.anchor(file,"ris:end"))
                elif ext==".md" and path.name!='task.md':
                    header=None
                    for i,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
                        if not line.strip().startswith("|"):header=None;continue
                        cells=[c.strip() for c in line.strip().strip("|").split("|")]
                        if all(re.fullmatch(r"[: -]+",c) for c in cells):continue
                        if header is None:header=[c.lower().replace(" ","_") for c in cells]
                        else:self.walk(dict(zip(header,cells)),file,f"line:{i}")
                elif ext in ('.yaml','.yml','.html','.htm','.nbib','.txt'):
                    for i,obj in enumerate(parse_extra(path.read_text(encoding='utf-8-sig'),ext),1):
                        if path.name=='resources.yaml':
                            def bibliographic(value):
                                if isinstance(value,list):return any(bibliographic(x) for x in value)
                                if not isinstance(value,dict):return False
                                return bool(set(value)&{'doi','DOI','pmid','pmcid','arxiv','import_status','imported','local_import_state','import_state','library_state','already_imported'} or 'title' in value and set(value)&{'authors','year','references'} or any(bibliographic(x) for x in value.values()))
                            if not bibliographic(obj):continue
                        self.walk(obj,file,f'record:{i}')
                elif ext==".bib":
                    for obj in bib_records(path.read_text(encoding='utf-8-sig')):self.node(obj,self.anchor(file,'bib:'+obj['id']))
            except Exception as e:self.issues.append({"file":file,"issue":"parse error: "+type(e).__name__+": "+str(e).replace(str(path),file)[:160]})
            if before==(len(self.nodes),len(self.edges)+len(self.pending),len(self.imports)) and path.name not in ('case.json','task.md','resources.yaml'):self.diagnostics['empty_files'].append(file)
        for s,t,a,r in self.pending:self.edge(self.endpoint(s,a),self.endpoint(t,a),a,r)
        return {"nodes":list(self.nodes.values()),"edges":self.edges,"files":self.files,"issues":self.issues,"warnings":self.issues,"advisory_notes":self.advisory_notes,"pdf_digest":self.pdf_digest,"imports":self.imports,"requests":self.requests}

def authors(n):
    return {surname(x) for x in (n.get("authors") or []) if surname(x)}
def surname(x):
    if "," in x:return fingerprint(x.split(",")[0])
    parts=fingerprint(x).split()
    return parts[-1] if parts else ""
def first_author(n):
    a=n.get("authors") or []
    if not a:return ""
    return surname(a[0])
def notice(n):
    text=(n.get("title","")+" "+n.get("type","")).lower()
    if re.search(r"\b(retraction|retracted|withdrawal|withdrawn)\b",text) or n.get("flags"):return "retraction_or_retracted"
    if re.search(r"\b(erratum|corrigendum|correction|expression of concern)\b",text):return "correction_or_concern"
    if re.search(r"\b(supplementary material|supplemental material|addendum)\b",text):return "supplement_or_addendum"
    return ""
def version(n):
    s=(n.get("type","")+" "+n.get("venue","")+" "+n.get("doi","")).lower()
    if "preprint" in s or "posted-content" in s or "arxiv" in s or "biorxiv" in s or "chemrxiv" in s or re.search(r"10\.(1101|21203|26434|20944|2139|31219|22541)/",s) or n.get("identifiers",{}).get("arxiv"):return "preprint"
    if "pdf_full" in s:return "pdf_full"
    if "proceeding" in s or "conference" in s:return "conference"
    if "journal" in s or re.search(r"\b(?:nature|science|pnas)\b",s):return "journal"
    if n.get('reference_mention'):return 'reference_stub'
    return "unspecified"
def relation_dois(n):
    result=set()
    rel=n.get("relations",{})
    if isinstance(rel,dict):
        for k,v in rel.items():
            if k.lower().replace("_","-") in ("is-preprint-of","has-preprint","is-version-of","has-version","is-identical-to","is-manuscript-of","is-new-version-of","is-previous-version-of"):
                for x in v if isinstance(v,list) else [v]:
                    d=doi(x.get("id","") if isinstance(x,dict) else x)
                    if d:result.add(d)
    for item in n.get("related_identifiers",[]) or []:
        if not isinstance(item,dict):continue
        kind=re.sub(r"[^a-z]","",str(get(item,"relationType","relation_type")).lower())
        if kind in ("isidenticalto","ispreprintof","haspreprint","isversionof","hasversion","isnewversionof","ispreviousversionof"):
            d=doi(get(item,"relatedIdentifier","related_identifier"))
            if d:result.add(d)
    return result
def sequel_conflict(a,b):
    def number(value):
        if value.isdigit():return int(value)
        roman={'i':1,'v':5,'x':10}
        return sum(-roman[ch] if i+1<len(value) and roman[ch]<roman[value[i+1]] else roman[ch] for i,ch in enumerate(value))
    def markers(n):
        text=n.get("title","").casefold()
        explicit={k:{number(v) for x,v in re.findall(r'\b(part|paper|edition|version|phase|release|stage)\s+([ivx]+|\d+)\b',text) if x==k}
                  for k in ('part','paper','edition','version','phase','release','stage')}
        explicit['version'].update(int(v) for v in re.findall(r'\bv(\d+)\b',text))
        for token,value in re.findall(r'\b([^\W\d_]+)\s+(\d+|[ivx]{2,})\b(?![-\u2010-\u2014]\w)',text):
            if token not in STOP and token not in explicit:explicit.setdefault(token,set()).add(number(value))
        return explicit
    x,y=markers(a),markers(b)
    return any(x[k] and y[k] and x[k].isdisjoint(y[k]) for k in x.keys()&y.keys())
def match(a,b,c):
    if notice(a)!=notice(b) and (notice(a) or notice(b)):
        # Same DOI may carry retraction flag; preserve that status via merging exact IDs.
        if not (a["doi"] and a["doi"]==b["doi"]):return None
    if a["doi"] and a["doi"]==b["doi"]:return {"rule":"exact DOI","value":a["doi"]}
    for k,v in a["identifiers"].items():
        if b["identifiers"].get(k)==v and v:return {"rule":"exact "+k,"value":v}
    if sequel_conflict(a,b):return None
    if a["raw_id"] and a["raw_id"]==b["raw_id"] and a["namespace"]==b["namespace"] and not (a["doi"] and b["doi"] and a["doi"]!=b["doi"]):
        if any(k in b['identifiers'] and b['identifiers'][k]!=v for k,v in a['identifiers'].items()):return None
        if a["title"] and b["title"] and jaccard(tokens(a["title"]),tokens(b["title"]))<0.8:return None
        if first_author(a) and first_author(b) and first_author(a)!=first_author(b):return None
        return {"rule":"same explicit source identifier","value":a["raw_id"]}
    if notice(a) or notice(b):return None
    if (b["doi"] and b["doi"] in relation_dois(a)) or (a["doi"] and a["doi"] in relation_dois(b)):
        return {"rule":"explicit version relation"}
    if a.get("title_from_reference") or b.get("title_from_reference"):
        if a.get("title_from_reference") and b.get("title_from_reference"):
            ac,bc=tokens(a['title'])-STOP,tokens(b['title'])-STOP
            similarity=jaccard(ac,bc)
            if (not a['doi'] or not b['doi'] or a['doi']==b['doi']) and first_author(a) and first_author(a)==first_author(b) and a['year'] and a['year']==b['year'] and len(ac&bc)>=4 and similarity>=.88:
                return {'rule':'shared parsed reference title-author-year','title_similarity':similarity}
        return None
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
        number_words={"1":"one","2":"two","3":"three","4":"four","5":"five","6":"six","7":"seven","8":"eight","9":"nine","10":"ten"}
        ac,bc=({number_words.get(t,t) for t in tokens(at)}-stop,{number_words.get(t,t) for t in tokens(bt)}-stop)
        compatible=at==bt or (main(a)==main(b) and len(main(a).split())>=4) or (len(ac&bc)>=4 and jaccard(ac,bc)>=0.85)
        if compatible and delta<=2 and (min(len(authors(a)),len(authors(b)))<2 or au>=0.60):return {"rule":"preprint-journal title-first-author-year","title_similarity":round(ts,4),"year_delta":delta,"versions":[va,vb]}
        return None
    if delta>1 or (at!=bt and ts<0.92) or au<0.80:return None
    if a["doi"] and b["doi"] and a["doi"]!=b["doi"]:return None
    if a["doi"]!=b["doi"] and at!=bt and au<0.8:return None
    return {"rule":"title-author-year compatible","title_similarity":round(ts,4),"author_overlap":round(au,4),"year_delta":delta,"versions":[va,vb]}
def resolve(raw,c):
    nodes={n["id"]:n for n in raw["nodes"]}
    parents={k:k for k in nodes}; groups={k:{k} for k in nodes}; evidence=[]; ambiguous_pairs=[]
    def find(x):
        while parents[x]!=x:x=parents[x]
        return x
    # Blocking exact IDs and title tokens; avoid all-pairs across large inputs.
    index={}
    for k,n in nodes.items():
        keys=["doi:"+n["doi"]] if n["doi"] else []
        keys+=["id:"+t+":"+v for t,v in n["identifiers"].items()]
        if n["raw_id"]:keys.append("raw:"+n["namespace"]+":"+n["raw_id"])
        keys+=["doi:"+v for v in relation_dois(n)]
        keys+=["title:"+t for t in tokens(n["title"]) if len(t)>3]
        if n.get('title_from_reference') and first_author(n) and n['year']:
            keys.append(f"reference:{first_author(n)}:{n['year']}")
        for x in set(keys):index.setdefault(x,[]).append(k)
    pairs=set()
    for ids in index.values():
        if len(ids)>500:continue
        pairs.update(tuple(sorted(p)) for p in combinations(ids,2))
    matches=[]
    for a,b in sorted(pairs):
        ev=match(nodes[a],nodes[b],c)
        if ev:matches.append((0 if ev["rule"].startswith("exact") else 1 if "explicit" in ev["rule"] else 2,a,b,ev))
        else:
            u,v=nodes[a],nodes[b]; sim=jaccard(tokens(u['title']),tokens(v['title']))
            if (0.72<=sim<0.85 and authors(u)&authors(v)) or (sim==1 and not (u['authors'] and v['authors'] and u['year'] and v['year'])):
                ambiguous_pairs.append({'left':a,'right':b,'signals':{'title_similarity':sim},'conflicts':[], 'decision':'unresolved'})
    for _,a,b,ev in sorted(matches,key=lambda x:x[:3]):
        x,y=find(a),find(b)
        if x==y:continue
        # Complete link for conflicting DOI records, preventing transitive title chain merges.
        incompatible=False
        for u in groups[x]:
            for v in groups[y]:
                nu,nv=nodes[u],nodes[v]
                if sequel_conflict(nu,nv) and not (nu['doi'] and nu['doi']==nv['doi']):incompatible=True
                if nu["doi"] and nv["doi"] and nu["doi"]!=nv["doi"] and not any(match(nodes[i],nodes[j],c) for i in groups[x] for j in groups[y] if nodes[i]["doi"]==nu["doi"] and nodes[j]["doi"]==nv["doi"]):incompatible=True
                if fingerprint(nu["title"]) and fingerprint(nu["title"])==fingerprint(nv["title"]) and first_author(nu) and first_author(nv) and first_author(nu)!=first_author(nv) and not (nu["doi"] and nu["doi"]==nv["doi"]):incompatible=True
                if notice(nu)!=notice(nv) and (notice(nu) or notice(nv)) and nu["doi"]!=nv["doi"]:incompatible=True
        if incompatible:continue
        parents[y]=x;groups[x]|=groups.pop(y)
        evidence.append({"members":[a,b],**ev})
    canon={}; clusters=[]; mapping={}
    for ids in sorted(groups.values(),key=lambda x:sorted(x)):
        members=[nodes[k] for k in sorted(ids)]
        ranked=sorted(members,key=lambda n:(bool(n['title'] and not n['title_from_reference']),{'journal':5,'conference':4,'pdf_full':3,'unspecified':3,'preprint':2}.get(version(n),0),bool(n["doi"]),bool(n["title"]),len(n["authors"]),bool(n["year"])),reverse=True)
        best=ranked[0]
        preferred_doi=next((r["doi"] for r in ranked if r["doi"]),"")
        cid="doi:"+preferred_doi if preferred_doi else "work:"+digest("|".join(sorted(ids)))
        if cid in canon:cid+=":"+digest("|".join(sorted(ids)))
        n={"id":cid,"canonical_work_id":cid}
        conflicts={}; n['field_sources']={}
        for field in ("title","doi","authors","year","venue","type","abstract","citation_count","reference_text"):
            vals=[]
            for r in (sorted(ranked,key=lambda x:not any(a["file"].lower().endswith(".pdf") for a in x["sources"])) if field=="abstract" else ranked):
                v=r[field]
                if v not in (None,"",[]) and v not in vals:vals.append(v)
            n[field]=(vals[0] if vals else None) if field in ('abstract','reference_text') else best[field] if best[field] not in (None,"",[]) else vals[0] if vals else best[field]
            if n[field] not in (None,'',[]):n['field_sources'][field]=next(r['sources'][0] for r in ranked if r[field]==n[field])
            if len(vals)>1:conflicts[field]=vals if field!="abstract" else [v[:250] for v in vals]
        n["identifiers"]={k:v for r in reversed(ranked) for k,v in r["identifiers"].items()}
        n["institutions"]=sorted({i for r in members for i in r["institutions"]})
        n['field_sources']['identifiers']={k:next(r['sources'][0] for r in ranked if r['identifiers'].get(k)==v) for k,v in n['identifiers'].items()}
        n['field_sources']['institutions']=[r['sources'][0] for r in ranked if r['institutions']]
        n["sources"]=list({(a["file"],a["locator"],a.get("excerpt")):a for r in members for a in r["sources"]}.values())
        n["aliases"]=sorted({v for r in members for v in [r["doi"],r["raw_id"],*r["identifiers"].values()] if v})
        n["warnings"]=sorted({notice(r) for r in members if notice(r)})
        n["conflicts"]=conflicts
        n["versions"]=[{"raw_id":r["id"],"raw_alias":r['raw_id'],"doi":r["doi"],"title":r["title"],"title_from_reference":r['title_from_reference'],"year":r["year"],"identifiers":r["identifiers"],"version":version(r),"sources":r["sources"]} for r in members]
        n["merge_evidence"]=[e for e in evidence if set(e["members"])<=ids]
        canon[cid]=n
        for k in ids:mapping[k]=cid
        clusters.append({"canonical_work_id":cid,"members":n["versions"],"merge_evidence":n["merge_evidence"],"conflicts":conflicts,"warnings":n["warnings"]})
    # Second pass: resolve reference mentions and local placeholders against all harvested works.
    unresolved=[]; remap={}
    rich={cid:n for cid,n in canon.items() if any((not nodes[r['raw_id']]['reference_mention'] or r['doi'] and not r['title_from_reference']) and not nodes[r['raw_id']]['import_mention'] and nodes[r['raw_id']]['title'] for r in n['versions'])}
    for cid,n in canon.items():
        members=[nodes[v['raw_id']] for v in n['versions']]
        if cid in rich or any(m['doi'] or m['identifiers'] for m in members):continue
        m=max(members,key=lambda item:(bool(item['title']),bool(first_author(item)),bool(item['year'])))
        title=tokens(m['title'])-STOP; hits=[]
        for k,w in rich.items():
            same_id=m['raw_id'] and m['raw_id'] in w['aliases']
            sim=jaccard(title,tokens(w['title'])-STOP)
            au=not first_author(m) or not first_author(w) or first_author(m)==first_author(w)
            yr=not m['year'] or not w['year'] or abs(m['year']-w['year'])<=1
            if same_id and (not m['title'] or sim>=0.85) and au and yr:
                local=any(nodes[v['raw_id']]['namespace']==m['namespace'] for v in w['versions']);hits.append((3 if local else 2,k))
            elif len(title)>=3 and au and yr and sim>=0.70:
                if sim==1 or len(title&(tokens(w['title'])-STOP))>=4 and m['year'] and w['year'] and first_author(m) and first_author(m)==first_author(w):hits.append((sim,k))
        hits.sort(reverse=True)
        if hits and hits[0][0]>=0.85 and (len(hits)==1 or hits[0][0]-hits[1][0]>=0.10):remap[cid]=hits[0][1]
        elif hits or m['reference_mention'] and (m['reference_text'] or m['title']):
            unresolved.append({**m['sources'][0],'raw_excerpt':m['reference_text'],'candidate_work_ids':[x[1] for x in hits]})
            if not any(r['title'] or r['doi'] or r['identifiers'] for r in members):remap[cid]=None
    for cid,new in remap.items():
        if new:
            canon[new]['sources']+= [a for a in canon[cid]['sources'] if a not in canon[new]['sources']]
            canon[new]['aliases']=sorted(set(canon[new]['aliases']+canon[cid]['aliases']))
            canon[new]['versions']+=canon[cid]['versions']
            canon[new]['merge_evidence']+=canon[cid]['merge_evidence']
            canon[new]['merge_evidence'].append({'rule':'reference or local identifier remap','members':[v['raw_id'] for v in canon[cid]['versions']], 'source':canon[cid]['sources'][0]})
            for field in ('title','doi','authors','year','venue','type','citation_count'):
                if canon[new][field] in (None,'',[]) and canon[cid][field] not in (None,'',[]):
                    canon[new][field]=canon[cid][field]
                    canon[new]['field_sources'][field]=canon[cid]['field_sources'][field]
        for k,v in list(mapping.items()):
            if v==cid:mapping[k]=new
        del canon[cid]
    clusters=[{"canonical_work_id":cid,"members":n["versions"],"merge_evidence":n["merge_evidence"],"conflicts":n["conflicts"],"warnings":n["warnings"]} for cid,n in canon.items()]
    # Attach explicit notice relations without folding the notice into the work.
    for cid,n in canon.items():
        if not n['warnings']:continue
        for target,w in canon.items():
            if cid==target:continue
            if any(w['doi'] and w['doi'] in str(nodes[v['raw_id']]['relations']).lower() for v in n['versions']) or (w['title'] and fingerprint(w['title']) in fingerprint(n['title']) and len(tokens(w['title']))>=3):
                w.setdefault('linked_notice',[]).append({'work_id':cid,'title':n['title'],'warnings':n['warnings']})
    edges={}
    for e in raw["edges"]:
        s,t=mapping[e["source"]],mapping[e["target"]]
        if not s or not t or s==t:continue
        r=e["relation"]
        if r!="cites":s,t=sorted((s,t))
        key=(s,t,r)
        obj=edges.setdefault(key,{"source":s,"target":t,"relation":r,"evidence":[],"contexts":[],"raw_pairs":[],"raw_support":[]})
        pair=[e['source'],e['target']]
        if r!='cites' and mapping[e['source']]!=s:pair.reverse()
        if pair not in obj['raw_pairs']:obj['raw_pairs'].append(pair)
        obj['raw_support'].append({'pair':pair,'evidence':e['evidence'],'contexts':[e['context']] if e.get('context') else []})
        for a in e["evidence"]:
            if a not in obj["evidence"]:obj["evidence"].append(a)
        if e.get("context") and e["context"] not in obj["contexts"]:obj["contexts"].append(e["context"])
    imports=[]
    for x in raw["imports"]:
        item=dict(x);item["canonical_work_id"]=mapping.get(x["id"]);imports.append(item)
    ambiguous_pairs=[{**p,'left':mapping[p['left']],'right':mapping[p['right']]} for p in ambiguous_pairs if mapping[p['left']] and mapping[p['right']] and mapping[p['left']]!=mapping[p['right']]]
    return {"nodes":canon,"edges":list(edges.values()),"identity_clusters":[x for x in clusters if x['canonical_work_id'] in canon],"ambiguous_identity_pairs":ambiguous_pairs,"unresolved_references":unresolved,"imports":imports,"issues":raw["issues"],"warnings":raw["issues"],"advisory_notes":raw.get("advisory_notes",[]),"files":raw["files"],"requests":raw.get("requests",[]),"mapping":mapping}

def import_status(items):
    values=set()
    for item in items:
        r=item["record"]
        for key in ("imported","already_imported","in_library","is_imported"):
            v=r.get(key)
            if v is True or str(v).lower()=="true":values.add("already_imported")
            elif v is False or str(v).lower()=="false":values.add("explicit_not_imported")
        for key in ("import_status","local_status","import_state","library_status"):
            v=str(r.get(key,"")).strip().lower().replace(" ","_").replace("-","_")
            if v in ("imported","already_imported","existing","in_library"):values.add("already_imported")
            elif v in ("new","newly_discovered","not_imported","pending_import","not_in_library","explicit_not_imported"):values.add("explicit_not_imported")
    return "conflicting_local_records" if len(values)>1 else next(iter(values),"unknown")

def resource_roots(root):
    return list(dict.fromkeys(p.resolve() for p in (root,Path.cwd()/'environment',Path('/app/environment'),Path('/environment'),Path('/organizer'))))

def declared_resources(root, case, task):
    """Only existing, non-symlink paths under the input or organizer roots."""
    roots=resource_roots(root)
    text=json.dumps(case,ensure_ascii=False)+"\n"+task
    for environment in [r/'resources.yaml' for r in roots]:
        if environment.is_file() and not environment.is_symlink():text+="\n"+environment.read_text(encoding="utf-8",errors="replace")
    files=set()
    for match in re.finditer(r'(?:/input/|/organizer/|/environment/|(?:\.\.?/)?)[^\s"<>|,;{}\[\]]+\.(?:pdf|json|jsonl|ndjson|csv|tsv|xml|bib|ris|md|txt|ya?ml|html?|nbib)\b',text,re.I):
        candidate=Path(match.group())
        candidates=[candidate] if candidate.is_absolute() else [root/candidate,Path.cwd()/candidate,Path('/app')/candidate,*(r/candidate for r in roots)]
        for path in candidates:
            resolved=path.resolve()
            if any(resolved.is_relative_to(r) for r in roots) and path.is_file() and not any(p.is_symlink() for p in (path,*path.parents)):
                files.add(resolved);break
    return files

def known_identifiers(nodes):
    values=set()
    for cid,n in nodes.items():
        values.add(cid)
        values.update(n["aliases"])
        for k,v in n["identifiers"].items():
            values.add(k+":"+v)
        for v in n["versions"]:
            if v["doi"]:values.update((v["doi"],"doi:"+v["doi"]))
            for kind,value in v.get("identifiers",{}).items():values.add(kind+":"+value)
    return sorted(values)

def bounded_markdown(path, lines):
    text="\n".join(lines)+"\n"
    data=text.encode("utf-8")
    if len(data)>8192:data=data[:8100].decode("utf-8","ignore").encode("utf-8")+b"\n[See JSON for complete details.]\n"
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data)

def extract(case_path, task_path, root, work, output):
    case=read(case_path,{})
    task=task_path.read_text(encoding="utf-8-sig") if task_path.is_file() else ""
    schema=contract(case)
    config=read(Path(__file__).resolve().parent.parent/"config/defaults.json",{})
    loader=Loader(root,work=work,output=output)
    raw=loader.load(declared_resources(root,case,task))
    graph=resolve(raw,config)
    pdf_files={d['file'] for d in loader.pdf_digest}
    for ref in graph['unresolved_references']:
        if ref['file'] in pdf_files:
            samples=loader.diagnostics['unresolved_pdf_references'].setdefault(ref['file'],[])
            excerpt=(ref.get('raw_excerpt') or ref.get('excerpt') or '')[:250]
            if excerpt and excerpt not in samples and len(samples)<5:samples.append(excerpt)
    nodes=graph["nodes"]
    state={k:{"status":"unknown","records":[]} for k in nodes}
    for record in graph["imports"]:
        cid=record["canonical_work_id"]
        if cid in state:state[cid]["records"].append(record)
    for v in state.values():v["status"]=import_status(v["records"])
    for item in loader.pdf_digest:
        item["owner"]=graph["mapping"].get(item["owner"])
    # Clusters reference their corresponding complete node; retain all merge and conflict evidence.
    clusters=[x for x in graph["identity_clusters"] if len(x["members"])>1 or x["conflicts"] or x["warnings"]]
    write(work/'source_paths.json',loader.source_paths)
    facts={"case_id":case.get("case_id",case.get("id","unknown")),"extraction_diagnostics":loader.diagnostics,
           "contract_summary":describe_contract(schema),"inventory":graph["files"],"nodes":nodes,
           "edges":[e for e in graph["edges"] if e["relation"]=="cites"],
           "ambiguous_edges":[e for e in graph["edges"] if e["relation"]!="cites"],
           "identity_clusters":clusters,"ambiguous_identity_pairs":graph['ambiguous_identity_pairs'],"unresolved_references":graph['unresolved_references'],"local_import_state":state,"pdf_digest":loader.pdf_digest,
           "pdf_label_discrepancies":loader.discrepancies,"observed_requests":graph["requests"],
           "warnings":graph["warnings"],"advisory_notes":graph["advisory_notes"],"known_ids":known_identifiers(nodes)}
    # Keep only seed-selection inputs, never embed entire case/task payloads.
    from run_citation_engine import seed_ids
    explicit,unresolved=seed_ids(facts,case,{},task)
    facts["detected_seeds"]=explicit
    facts["unresolved_seeds"]=unresolved
    write(work/"facts.json",facts)
    write(work/'case_contract.json',{'case_id':facts['case_id'],'output_contract':schema,**{k:case[k] for k in ('max_hops','focus_terms') if k in case}})
    lines=["# Fact pack","## Output contract",facts["contract_summary"]]
    if loader.discrepancies:
        lines[1:1]=["## \u26a0\ufe0f Label vs PDF Discrepancies"]+[f"- {x['file']} vs {x['metadata_file']}: {', '.join(x['fields'])}; PDF: {x['pdf_title']}; metadata: {x['metadata_title']}" for x in loader.discrepancies]
    lines+=["## Seed candidates",str(explicit),f"Unresolved: {unresolved}","## Local PDF content digest"]
    for x in loader.pdf_digest:
        lines.append(f"- {x['file']} | {x['title']} | {x['doi']} | {x['year']} | {x['page_count']} pages | {x['text_file']} | {x['abstract'][:320]}")
    lines += [f"## Graph: {len(nodes)} nodes, {len(facts['edges'])} directed, {len(facts['ambiguous_edges'])} ambiguous",
              f"Identity clusters: {len(clusters)}. Import absence = unknown."]
    for k,n in nodes.items():
        if n["title"]:lines.append(f"- {k} | {n['title'][:140]} | {n['year']} | {state[k]['status']} | versions={len(n['versions'])} | flags={n['warnings']}")
    bounded_markdown(work/"fact_pack.md",lines)
    return facts

def main():
    parser=argparse.ArgumentParser()
    for name,default in (("case","/input/case.json"),("task","/input/task.md"),("input-root","/input"),("work","/app/work"),("output","/app/output")):
        parser.add_argument("--"+name,default=default,type=Path)
    args=parser.parse_args()
    facts=extract(args.case,args.task,args.input_root,args.work,args.output)
    print(f"Extracted {len(facts['nodes'])} nodes, {len(facts['edges'])} directed edges, {len(facts['pdf_digest'])} PDFs.")
if __name__=="__main__":main()
