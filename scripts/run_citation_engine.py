"""Direction-aware BFS, local structural signals and explainable paths."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from collections import defaultdict, deque
import argparse, json, re, math, shutil, subprocess, html
from extract_fact_pack import DOI, doi, tokens, jaccard, authors, fingerprint, bounded_markdown
from contract_tools import read, write

SEED_KEYS=("seed","seeds","seed_paper","seed_papers","seed_work","seed_works","seed_identity","seed_ids","seed_dois","seed_doi","target_paper","starting_paper","focal_paper","anchor_paper","query")
GRAPH_FIELDS={"output_contract","sources","records","papers","reference_graph","citation_graph","works","documents","materials","artifacts","snapshots","library","library_state","imported_papers","existing_library","incremental_import","nodes","edges","graph","adjacency","references_by_id","cited_by_map"}

def seed_ids(graph,case,config,task=""):
    def find(obj):
        if isinstance(obj,dict):
            for key in SEED_KEYS:
                if obj.get(key):return obj[key]
            for key,val in obj.items():
                if key not in GRAPH_FIELDS:
                    found=find(val)
                    if found:return found
        elif isinstance(obj,list):
            values=[find(x) for x in obj];values=[v for v in values if v]
            if values:return [x for v in values for x in (v if isinstance(v,list) else [v])]
        return None
    q=find(config) or find(case)
    sections=[]
    if not q and task:
        seed_lines=[]
        for line in re.split(r'\n|(?<=[.!?])\s+',task):
            if re.match(r'^\s*[-*#>\s]*(?:other reference|exclude|compare|其他参考|排除|对比)',line,re.I):continue
            trigger_text=DOI.sub(lambda m:' '*len(m.group()),line)
            match=re.search(r'\b(?:seeds?|target paper|starting paper|starting from|trace from|anchor paper|focal paper|trace (?:the )?(?:citation|reference|lineage|forward|backward)|citation (?:trace|tracing|lineage|network) (?:of|for)|around (?:paper|work|article))\b|种子|目标论文|起点|出发|围绕|针对|以.{0,40}为(?:起点|中心|核心)|追踪',trigger_text,re.I)
            if match:seed_lines.append(line[match.start():])
        mentioned=set();sections=[]
        for line in seed_lines:
            section=re.split(r";|\b(?:compare|other reference|exclude)\b|对比|其他参考",line,maxsplit=1,flags=re.I)[0]
            sections.append(section)
            hits=[doi(m.group()) for m in DOI.finditer(section)]
            hits+= [m.group(1).lower()+':'+re.sub(r'v\d+$','',m.group(2).lower()) for m in re.finditer(r'\b(PMID|PMCID|arXiv)\s*:?\s*(PMC\d+|\d+(?:\.\d+(?:v\d+)?)?)',section,re.I)]
            if re.search(r"\bseeds\b|seed papers",line,re.I):mentioned.update(hits)
            elif hits:mentioned.add(hits[0])
        q=sorted(mentioned)
        if not q:
            flat=" "+fingerprint(" ".join(sections))+" "
            q=sorted({title for n in graph["nodes"].values() for title in [n.get("title"),*[v["title"] for v in n["versions"]]] if title and len(fingerprint(title).split())>=4 and " "+fingerprint(title)+" " in flat})
    if not isinstance(q,list):q=[q] if q else []
    seeds=[]; unresolved=[]
    for v in q:
        def fields(o):
            if not isinstance(o,dict):return [str(o).strip().lower()], []
            ids=[];titles=[]
            for k,x in o.items():
                if k.lower() in ("doi","id","paperid","canonical_work_id","pmid","pmcid","arxiv","openalex","work_id") and isinstance(x,(str,int)):
                    value=str(x).strip().lower()
                    ids.append(k.lower()+':'+value if k.lower() in ('pmid','pmcid','arxiv','openalex') else value)
                elif k=="title" and isinstance(x,str):titles.append(x)
                elif isinstance(x,dict):
                    sub,ts=fields(x);ids+=sub;titles+=ts
            return ids,titles
        vals,titles=fields(v)
        hits=[]
        for k,n in graph["nodes"].items():
            keys=[k,n.get("doi") or "",*n["aliases"],*(a+':'+b for a,b in n['identifiers'].items())]
            if any((doi(x) and doi(x) in n["aliases"]) or x in [s.lower() for s in keys] for x in vals):hits.append(k)
        # A stable ID takes precedence over a homonymous title; only fall back
        # to title when no explicit identifier resolved.
        if not hits:
            terms=titles if isinstance(v,dict) else vals
            hits=[k for k,n in graph["nodes"].items() if any(fingerprint(x)==fingerprint(title) for x in terms for title in [n.get("title"),*[v["title"] for v in n["versions"]]] if title)]
        if len(hits)==1:
            if hits[0] not in seeds:seeds.append(hits[0])
        else:unresolved.append({"requested":v,"matches":hits,"reason":"ambiguous" if hits else "not found"})
    if not q:
        lines=[line for line in task.splitlines() if not re.match(r'^\s*[-*#>\s]*(?:other reference|exclude|compare|其他参考|排除|对比)',line,re.I)]
        lines=[re.split(r';|\b(?:compare|other reference|exclude)\b|对比|其他参考|排除',line,maxsplit=1,flags=re.I)[0] for line in lines]
        scope=json.dumps({k:v for k,v in case.items() if k not in GRAPH_FIELDS and not re.match(r'other.reference|exclude|compare',k,re.I)},ensure_ascii=False)+' '+' '.join(lines)
        focal={d['owner'] for d in graph.get('pdf_digest',[]) if d.get('owner') and Path(d['file']).name.casefold() in scope.casefold()}
        dois={doi(m.group()) for m in DOI.finditer(scope)}
        flat=' '+fingerprint(scope)+' '
        for k,n in graph['nodes'].items():
            titles=[n.get('title'),*[v['title'] for v in n['versions']]]
            if dois.intersection([n.get('doi'),*n['aliases']]) or any(t and len(fingerprint(t).split())>=4 and ' '+fingerprint(t)+' ' in flat for t in titles):focal.add(k)
        if len(focal)==1:seeds=sorted(focal)
        elif len(focal)>1:unresolved.append({'requested':'focal work','matches':sorted(focal),'reason':'ambiguous focal work'})
    return seeds,unresolved

def analyze(graph,seeds,c):
    nodes=graph["nodes"]; out=defaultdict(set); inc=defaultdict(set); adj=defaultdict(list); ed={}
    for e in graph["edges"]:
        a,b=e["source"],e["target"]
        if e["relation"]!="cites":continue
        out[a].add(b);inc[b].add(a);ed[a,b]=e
        adj[a].append((b,e,"forward_edge"));adj[b].append((a,e,"reverse_edge"))
    terms=tokens(c.get("focus_terms","") if isinstance(c.get("focus_terms",""),str) else " ".join(c["focus_terms"]))
    def text(n):return tokens((n.get("title") or "")+" "+(n.get("abstract") or ""))
    texts={k:text(n) for k,n in nodes.items()}; df=defaultdict(int)
    for ts in texts.values():
        for t in ts:df[t]+=1
    def sim(k,s):
        a,b=texts[k],texts[s]|terms
        return sum(math.log(1+(len(nodes)+1)/(df[t]+1)) for t in a&b)/max(1,sum(math.log(1+(len(nodes)+1)/(df[t]+1)) for t in a|b))
    traces=[]; depth={}; direct=set(); roles=defaultdict(set); directions=defaultdict(set)
    for s in seeds:
        direct|=out[s]|inc[s]
        for direction,adjset in (("backward",out),("forward",inc)):
            visited={s};front={s};layers=[];reason="max_hops"
            hop_limit=max(1,min(4,int(c["max_hops"])))
            for hop in range(1,hop_limit+1):
                all_new={n for k in front for n in adjset[k]}-visited
                ordered=sorted(all_new,key=lambda k:(-sim(k,s),k))
                # Retain low-overlap titled works; stubs without further edges need no expansion.
                expanded=[k for k in ordered if (nodes[k].get('title') or '').strip() or adjset[k]]
                deferred=[k for k in ordered if k not in expanded]
                deprioritized=[k for k in ordered if not (nodes[k].get('title') or '').strip() or sim(k,s)<c['branch_similarity']]
                layers.append({"hop":hop,"seen":len(all_new),"accepted":ordered,"core_accepted":[k for k in ordered if k not in deprioritized],"low_signal_deprioritized":deprioritized,"accepted_ratio":1.0 if all_new else 0,"expanded_works":expanded if hop<hop_limit else [],"untitled_stubs_not_expanded":deferred,"untitled_stubs_deferred":deferred})
                for k in ordered:
                    depth[k]=min(depth.get(k,999),hop)
                    directions[k].add(direction)
                    if direction=="backward":roles[k].add("Foundational candidate" if hop>1 or len(inc[k])>=2 else "Method/Data reference candidate")
                    else:roles[k].add("Direct citing follow-up" if hop==1 else "Multi-hop frontier candidate")
                if not all_new:reason="local_graph_boundary";break
                visited.update(all_new);front=set(expanded)
                if not front and hop<hop_limit:reason="local_graph_boundary";break
            traces.append({"seed":s,"direction":direction,"layers":layers,"stop_reason":reason,"scope":"retained offline graph only"})
    # Mixed path BFS; shortest, tie-break more corroborated edges then lexical IDs.
    paths={}; directed_paths=[]; mixed_paths=[]
    for s in seeds:
        for direction,orient_filter in (("mixed",None),("backward","forward_edge"),("forward","reverse_edge")):
            q=deque([(s,[])]); visited={s}
            while q:
                k,p=q.popleft()
                if len(p)>=max(1,min(4,int(c['max_hops']))):continue
                for n,e,o in sorted(adj[k],key=lambda x:(-len(x[1]["evidence"]),x[0])):
                    if n in visited or orient_filter and o!=orient_filter:continue
                    visited.add(n)
                    route=p+[{"from":k,"to":n,"traversal":o,"source":e["source"],"target":e["target"],"relation":"cites","evidence":e["evidence"],"contexts":e["contexts"]}]
                    item={"seed":s,"target":n,"hops":route,"length":len(route),"direction":direction}
                    q.append((n,route))
                    if direction!='mixed':directed_paths.append(item)
                    else:
                        mixed_paths.append(item)
                        if n not in paths or len(route)<paths[n]['length']:paths[n]=item
    bridge_ids={h["to"] for p in paths.values() for h in p["hops"][:-1]}
    candidates=[]
    imported=graph["local_import_state"]
    pdf_owners={x["owner"] for x in graph["pdf_digest"]}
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
        if not best and k not in pdf_owners:continue
        if not best:best={"co_citation_jaccard":0,"coupling_jaccard":0,"term_similarity":0,"co_citation_count":0,"coupling_count":0,"shared_author_surnames":[],"shared_institutions":[]}
        P={1:1,2:.6,3:.36,4:.22}.get(depth.get(k),.25 if k in paths else 0)
        T=best['term_similarity']; co,bc=best['co_citation_jaccard'],best['coupling_jaccard']; G=min(1.0,max(co,bc)+.35*min(co,bc))
        C=.5*bool(k in pdf_owners or n['title'] and (n['authors'] or n['abstract'] or n['year']))+.3*any(h['contexts'] for h in paths.get(k,{}).get('hops',[]))+.2*(len({a['file'] for a in n['sources']})>=2)
        score=max(0,.35*P+.25*T+.20*G+.20*C-(.25 if not n['title'] else 0))
        if k not in depth and k not in pdf_owners and not (best["co_citation_count"] or best["coupling_count"] or T>=c.get('parallel_similarity',.22) and (best['shared_author_surnames'] or best['shared_institutions'])):continue
        if k not in direct and (best["co_citation_count"] or best["coupling_count"]):roles[k].add("Co-cited/Coupled parallel candidate")
        if inc[k] and out[k] and k in bridge_ids:roles[k].add("Bridge candidate")
        seedyears=[nodes[s]["year"] for s in seeds if nodes[s]["year"]]
        if k in direct and any(k in inc[s] for s in seeds) and n["year"] and seedyears and n["year"]>=min(seedyears):roles[k].add("Recent frontier candidate")
        if not roles[k]:roles[k].add("Local PDF candidate" if k in pdf_owners else "Related candidate")
        candidates.append({"id":k,"title":n["title"],"year":n["year"],"score":round(score,5),"signals":signals,"roles":sorted(roles[k]),"hop":depth.get(k),"path_length":paths[k]["length"] if k in paths else None,"direction":"both" if len(directions[k])==2 else next(iter(directions[k]),"mixed" if k in paths else "parallel"),"direct_citation":k in direct,"import_status":imported[k]["status"],"warnings":n["warnings"]})
    preferred=preferred_paths({'directed_paths':directed_paths,'paths':mixed_paths})
    for row in candidates:
        path=preferred.get(row['id'])
        row['path']={**path,'hops':[{**h,'evidence':h['evidence'][:2],'contexts':h['contexts'][:1]} for h in path['hops']]} if path else None
        row['path_length']=path['length'] if path else None
    candidates.sort(key=lambda x:(bool(x["warnings"]),not bool(x['title']),-x["score"],x["id"]))
    for i,n in enumerate(candidates,1):n["rank"]=i;n["short_id"]=f"C{i}"
    return {"seeds":[{"id":s,"title":nodes[s]["title"],"short_id":f"S{i}"} for i,s in enumerate(seeds,1)],"ambiguous_connections":graph["ambiguous_edges"],"candidates":candidates,"traces":traces,"paths":mixed_paths,"directed_paths":directed_paths,"roles":{k:sorted(v) for k,v in roles.items()},"network_summary":{"nodes":len(nodes),"directed_edges":sum(e["relation"]=="cites" for e in graph["edges"]),"ambiguous_edges":len(graph["ambiguous_edges"]),"seed_count":len(seeds),"candidate_count":len(candidates),"coverage":"local retained graph only; absence is not proof of no citations"}}

def render_lineage(graph,evidence,work,output,explicit_svg=False):
    rows=(evidence['seeds']+evidence['candidates'])[:24]; groups=defaultdict(list)
    for row in rows:
        direction=row.get('direction','seed');groups[{'both':'forward','mixed':'parallel'}.get(direction,direction)].append(row)
    pos={}; labels={}; width=1050; height=max(350,90*max((len(v) for v in groups.values()),default=0)+160+65*len(groups['parallel']))
    for group,items in groups.items():
        x={'backward':180,'seed':525,'forward':870,'both':870,'mixed':525,'parallel':525}.get(group,525)
        for i,row in enumerate(items):
            y=80+i*65 if group not in ('mixed','parallel') else height-55-i*60
            pos[row['id']]=(x,y); labels[row['id']]=row['short_id']+' '+(row.get('title') or row['id'])[:35]
    links=[(e['source'],e['target']) for e in graph['edges'] if e['source'] in pos and e['target'] in pos]
    parallel=[(s['seed'],r['id']) for r in groups['parallel'] for s in r['signals'] if s['seed'] in pos and (s['co_citation_count'] or s['coupling_count'])]
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8Z" fill="#456"/></marker></defs>', '<text x="525" y="22" text-anchor="middle" font-size="16">Origins | Seeds | Citing follow-ups — arrows: citing to cited</text>']
    for a,b in links:
        x,y=pos[a];u,v=pos[b];norm=max(1,math.hypot(u-x,v-y)); dx=(u-x)/norm;dy=(v-y)/norm
        svg.append(f'<line x1="{x+dx*135}" y1="{y+dy*23}" x2="{u-dx*135}" y2="{v-dy*23}" stroke="#456" stroke-width="1.5" marker-end="url(#arrow)"/>')
    for a,b in parallel:
        x,y=pos[a];u,v=pos[b];svg.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="#888" stroke-dasharray="6 4"/>')
    svg.append('<text x="525" y="43" text-anchor="middle" font-size="12">Dashed: co-citation or bibliographic coupling (not a citation)</text>')
    for k,(x,y) in pos.items():svg.append(f'<rect x="{x-140}" y="{y-22}" width="280" height="44" rx="6" fill="#e8f2f6" stroke="#456"/><text x="{x}" y="{y+5}" text-anchor="middle" font-family="sans-serif" font-size="11">{html.escape(labels[k])}</text>')
    svg.append('</svg>'); source=work/'citation_lineage.svg';source.write_text('\n'.join(svg),encoding='utf-8',newline='\n')
    preview=False
    try:
        import fitz
        with fitz.open(stream=source.read_bytes(),filetype='svg') as doc:
            doc[0].get_pixmap(dpi=150).save(str(output/'citation_lineage.png'))
            (output/'citation_lineage.pdf').write_bytes(doc.convert_to_pdf())
        preview=True
    except Exception:pass
    if preview:
        shutil.copyfile(source,output/'citation_lineage.svg')
        return
    try:
        import cairosvg
        cairosvg.svg2png(url=str(source),write_to=str(output/'citation_lineage.png'));preview=True
        cairosvg.svg2pdf(url=str(source),write_to=str(output/'citation_lineage.pdf'))
    except Exception:
        if shutil.which('rsvg-convert'):
            try:
                subprocess.run(['rsvg-convert','-o',str(output/'citation_lineage.png'),str(source)],check=True,capture_output=True,timeout=15);preview=True
                subprocess.run(['rsvg-convert','-f','pdf','-o',str(output/'citation_lineage.pdf'),str(source)],check=True,capture_output=True,timeout=15)
            except (OSError,subprocess.SubprocessError):pass
    if not preview:
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            fig,ax=plt.subplots(figsize=(width/100,height/100));ax.set_xlim(0,width);ax.set_ylim(height,0);ax.axis('off')
            for a,b in links:ax.annotate('',xy=pos[b],xytext=pos[a],arrowprops={'arrowstyle':'->','color':'#456','shrinkA':23,'shrinkB':23})
            for a,b in parallel:ax.plot([pos[a][0],pos[b][0]],[pos[a][1],pos[b][1]],'--',color='#888')
            for k,(x,y) in pos.items():ax.text(x,y,labels[k],ha='center',va='center',fontsize=8,bbox={'boxstyle':'round','fc':'#e8f2f6','ec':'#456'})
            ax.set_title('Offline lineage: citing to cited');fig.savefig(output/'citation_lineage.png',dpi=120);preview=True;fig.savefig(output/'citation_lineage.pdf');plt.close(fig)
        except Exception:pass
    if preview or explicit_svg:shutil.copyfile(source,output/'citation_lineage.svg')

def preferred_paths(evidence):
    paths={}
    for path in sorted(evidence["directed_paths"]+evidence["paths"],key=lambda p:(p.get("direction")=="mixed",p["length"])):
        paths.setdefault(path["target"],path)
    return paths

def write_review_brief(work,graph,evidence,meta=None):
    paths=preferred_paths(evidence)
    names={x['id']:x['short_id'] for x in evidence['seeds']+evidence['candidates']}
    core=evidence['candidates'][:10]+[c for c in evidence['candidates'][10:] if c['id'] in {p['owner'] for p in graph['pdf_digest']}]
    unresolved=evidence.get('unresolved_seeds',[])
    def clip(row,limit):
        data=row.encode('utf-8')
        return row if len(data)<=limit else data[:max(0,limit-3)].decode('utf-8','ignore')+'...'
    def byte_count(items):return sum(len(row.encode('utf-8'))+1 for row in items)
    diagnostics=graph.get('extraction_diagnostics',{})
    empty=diagnostics.get('empty_files',[])
    unmapped=diagnostics.get('unprocessed_keys',{})
    meta=meta or {}
    review_lines=['# Review brief','## Action Checklist',f"- Completion ready: {meta.get('completion_ready',False)}",'### Unmapped required contract paths (use contract_overrides or WorkspaceSDK)']
    pending=[f"- {x['path']} | {x['type']} | {x['reason']}" for x in meta.get('unmapped_required_paths',[])]
    if byte_count(pending)>2400:
        visible=[]
        for row in pending:
            if byte_count(visible)+len(row.encode('utf-8'))>2300:break
            visible.append(row)
        pending=visible+[f"- {len(pending)-len(visible)} additional paths in audit_report.json."]
    review_lines.extend(pending or ['- none'])
    review_lines.append('### Unreviewed local PDFs')
    review_lines.extend([f"- {x['short_id']} | {x['file']} | {x['text_file']} | {x['title'][:85]}" for x in meta.get('unreviewed_pdf_files',[])] or ['- none'])
    review_lines.extend(['### Unreviewed top core candidates',', '.join(meta.get('unreviewed_core_ids',[])) or 'none','Read case.json, task.md and targeted PDF pages. See audit_report.json for complete checklist.','## Review template','```json','{"verified_updates":{},"reviews":{},"contract_overrides":{},"uncertainty_notes":[]}', '```','## Contract',clip(graph['contract_summary'],600),'## Extraction coverage'])
    review_lines.append(clip(f"- Empty files ({len(empty)}): "+(', '.join(empty) or 'none'),300))
    review_lines.append(clip(f"- Unmapped top-level keys ({len(unmapped)} files): "+('; '.join(f"{file}: {', '.join(keys)}" for file,keys in unmapped.items()) or 'none'),350))
    samples=[(file,line) for file,lines in diagnostics.get('unresolved_pdf_references',{}).items() for line in lines][:3]
    review_lines.extend(clip(f"- Unresolved PDF reference: {file} | {line}",220) for file,line in samples)
    review_lines.extend([clip(f"Unresolved seeds: {unresolved}",200),f"Label discrepancies: {len(graph['pdf_label_discrepancies'])}; ambiguous version pairs: {len(graph.get('ambiguous_identity_pairs',[]))}. See facts.json for complete diagnostics."])
    review_lines.extend(clip(f"- {d['file']} vs {d['metadata_file']} ({', '.join(d['fields'])}): PDF {d.get('pdf_title')} | {d.get('pdf_year')} | {d.get('pdf_doi')}; metadata {d.get('metadata_title')} | {d.get('metadata_year')} | {d.get('metadata_doi')}",400) for d in graph['pdf_label_discrepancies'][:3])
    review_lines.extend(f"- Ambiguous versions: {p['left']} / {p['right']}" for p in graph.get('ambiguous_identity_pairs',[])[:3])
    seed_rows=[f"- {s['short_id']} {s['title']} | {s['id']}" for s in evidence['seeds']]
    pdf_rows=[]
    for d in graph['pdf_digest']:
        pdf_rows.append(f"- {names.get(d['owner'],'?')} {d['file']} | {d['text_file']} | {d['page_count']} pages | {d['year']} | {d['doi']} | {graph['local_import_state'].get(d['owner'],{}).get('status')} | {d['title'][:85]} | {(d['abstract'] or d['body_preview'])[:100]}")
    candidate_rows=[]
    for c in core:
        path=paths.get(c['id'],{});hops=path.get('hops',[])
        route=names.get(path.get('seed'),'')+''.join((' -> ' if h['traversal']=='forward_edge' else ' <- ')+names.get(h['to'],h['to']) for h in hops)
        quote=next((a['excerpt'] for h in hops for a in h['contexts'] if a.get('excerpt')),'')
        links=[p['text_file'] for p in graph['pdf_digest'] if p['owner']==c['id']]
        node=graph['nodes'][c['id']]
        candidate_rows.append(f"- {c['short_id']} {(c['title'] or c['id'])[:75]} | {route or c['direction']} | co={max((s['co_citation_count'] for s in c['signals']),default=0)} coupling={max((s['coupling_count'] for s in c['signals']),default=0)} | {c['import_status']} | flags={c['warnings']} conflicts={list(node['conflicts'])} | {' '.join(links)} | {quote[:120]}")
    review_lines+=['## Seeds']+seed_rows+['## ALL local PDFs']
    budget=8050-byte_count(review_lines)-len('## Ranked candidates\n')-max(0,len(candidate_rows))*35
    # Preserve all PDF rows before assigning the remaining space to candidates.
    if byte_count(pdf_rows)>budget:
        pdf_rows=[clip(row,max(4,budget//max(1,len(pdf_rows))-1)) for row in pdf_rows]
    review_lines+=pdf_rows+['## Ranked candidates']
    share=max(4,(8050-byte_count(review_lines))//max(1,len(candidate_rows))-1)
    review_lines.extend(clip(row,share) for row in candidate_rows)
    bounded_markdown(work/'review_brief.md',review_lines)


def run(work, output, config_path=None, case=None, input_root=None, publish=True):
    graph=read(work/"facts.json")
    if graph is None:raise ValueError("Missing facts.json; run extraction first")
    if case is None:case=read(work/'case_contract.json') or read('/input/case.json')
    config=read(Path(__file__).resolve().parent.parent/"config/defaults.json",{})
    config.update({k:case[k] for k in ('max_hops','focus_terms') if case and k in case})
    overrides=read(config_path or work/"trace_config.json",{}) or {}
    config.update(overrides)
    if config_path is not None:write(work/'trace_config.json',overrides)
    if any(config.get(k) for k in SEED_KEYS):
        seeds,unresolved=seed_ids(graph,{},config)
    else:
        seeds,unresolved=graph["detected_seeds"],graph["unresolved_seeds"]
    evidence=analyze(graph,seeds,config)
    evidence["unresolved_seeds"]=unresolved
    from ablation_metrics import compute_tracking_ablation
    evidence['tracking_ablation']=compute_tracking_ablation(graph,evidence)
    write(work/"citation_evidence.json",evidence)
    write(output/"citation_edges.json",graph["edges"])
    paths=preferred_paths(evidence)
    names={x["id"]:x["short_id"] for x in evidence["seeds"]+evidence["candidates"]}
    lines=["# Citation graph brief","Review EVERY core paper and local PDF. Use the actual methods, results and citation contexts. Structural roles are hypotheses.",
           "Use tracer_sdk.py to enrich the already published draft.",
           f"Unresolved seeds: {unresolved}","## Seeds"]
    for s in evidence["seeds"]:
        n=graph["nodes"][s["id"]]
        links=[p["text_file"] for p in graph["pdf_digest"] if p["owner"]==s["id"]]
        lines.append(f"- {s['short_id']} {s['id']} {n['title']} | versions: {[v['doi'] for v in n['versions'] if v['doi']]} | {links}")
    lines+=['## Label vs PDF Discrepancies']+[f"- {d['file']} vs {d['metadata_file']}: {', '.join(d['fields'])}" for d in graph['pdf_label_discrepancies']]
    lines+=['## ALL local PDF works']+[f"- {names.get(d['owner'],'?')} {d['title'][:90]} | {d['text_file']}" for d in graph['pdf_digest']]
    lines.append("## Candidates (all ranked candidates in citation_evidence.json)")
    # Prioritize core PDF and named papers in the brief; rank remains unchanged.
    owners={p["owner"] for p in graph["pdf_digest"]}
    core=evidence["candidates"][:25]
    core+= [c for c in evidence["candidates"][25:] if c["id"] in owners]
    rows=[]
    for c in core:
        path=paths.get(c["id"],{})
        hops=path.get("hops",[])
        route="".join((" -> " if h["traversal"]=="forward_edge" else " <- ")+names.get(h["to"],h["to"]) for h in hops)
        quote=next((a.get('cue','unclassified')+': '+a["excerpt"] for h in hops for a in h["contexts"] if a.get("excerpt")),"")
        links=[p["text_file"] for p in graph["pdf_digest"] if p["owner"]==c["id"]]
        node=graph["nodes"][c["id"]]
        rows.append(f"- {c['short_id']} {(c['title'] or c['id'])[:100]} | {c['direction']} h={c['hop']} | {', '.join(c['roles'])} | co={max((s['co_citation_count'] for s in c['signals']),default=0)} coupling={max((s['coupling_count'] for s in c['signals']),default=0)} | {names.get(path.get('seed'),'')}{route} | import={c['import_status']} | flags={c['warnings']} conflicts={list(node['conflicts'])} | {links} | {quote[:180]}")
    lines.append(f"Clusters: {len(graph['identity_clusters'])}; ambiguous identities: {len(graph.get('ambiguous_identity_pairs',[]))}; unresolved references: {len(graph.get('unresolved_references',[]))}; ambiguous connections: {len(graph['ambiguous_edges'])}.")
    for trace in evidence["traces"]:
        lines.append(f"- {trace['seed']} {trace['direction']}: {trace['stop_reason']}, accepted by hop {[len(x['accepted']) for x in trace['layers']]}")
    # Preserve a visible row for every selected core work under the brief budget.
    header=lines[:lines.index("## Candidates (all ranked candidates in citation_evidence.json)")+1]
    tail=lines[len(header):]
    room=max(100,7900-len("\n".join(lines).encode("utf-8")))//max(1,len(rows))
    clipped=[]
    for row in rows:
        text=row.encode("utf-8")
        clipped.append(row if len(text)<=room else text[:max(0,room-4)].decode("utf-8","ignore")+" ...")
    bounded_markdown(work/"citation_brief.md",header+clipped+tail)
    if case is not None and publish:
        from contract_tools import publish_draft
        publish_draft(case,graph,evidence,work,output,input_root=input_root)
    if publish:
        write_review_brief(work,graph,evidence,read(work/'synthesis_meta.json',{}))
    if config.get('render_lineage') or case and ('diagram' in str(case).lower() or 'lineage.svg' in str(case).lower()):render_lineage(graph,evidence,work,output,'lineage.svg' in str(case).lower())
    return evidence

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--work",type=Path,default=Path("/app/work"))
    parser.add_argument("--output",type=Path,default=Path("/app/output"))
    parser.add_argument("--config",type=Path)
    a=parser.parse_args()
    e=run(a.work,a.output,a.config)
    print(json.dumps(e["network_summary"]))
if __name__=="__main__":main()
