"""Apply quote-grounded graph changes to an isolated copy of the facts."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import copy, re, json
from contract_tools import read, path_parts
from extract_fact_pack import (Loader, resolve, DOI, doi, tokens, STOP, first_author, notice, resource_roots,
                               sequel_conflict, normalize_quote, known_identifiers, import_status)

def source_path(file,work,input_root):
    paths=read(Path(work)/'source_paths.json',{}) if work else {}
    if file in paths:return Path(paths[file])
    root=Path(input_root or '/input')
    for base in resource_roots(root):
        for candidate in (base/file,base/Path(file).relative_to(base.name) if Path(file).parts and Path(file).parts[0]==base.name else base/file):
            if candidate.is_file():return candidate
    return root/file

def apply_updates(facts,evidence,patches,work,input_root):
    graph=copy.deepcopy(facts);nodes=graph['nodes'];states=graph['local_import_state']
    history=graph.setdefault('update_history',[])
    short={x['short_id'].lower():x['id'] for x in evidence['seeds']+evidence['candidates']}
    def identity(ref):
        if isinstance(ref,dict):ref=ref.get('work') or ref.get('id') or ref.get('work_id') or ref.get('doi')
        ref=str(ref).lower();ref=short.get(ref,ref)
        matches=[k for k,n in nodes.items() if ref in {str(s).lower() for s in [k,n['doi'],*n['aliases'],*(a+':'+b for a,b in n['identifiers'].items())]}]
        if len(matches)!=1:raise ValueError(f'Unknown or ambiguous work: {ref}')
        return matches[0]
    def anchor(item):
        file=item.get('file',''); locator=item.get('locator',''); quote=item.get('verbatim_quote','')
        if isinstance(locator,int) and not isinstance(locator,bool):locator=f'page:{locator}'
        if not isinstance(locator,str) or not locator.strip():raise ValueError('Missing source locator')
        pdf=next((d for d in graph['pdf_digest'] if file in (d['file'],d['text_file'])),None)
        if pdf:file=pdf['file']
        if file not in {x['file'] for x in graph['inventory']}:raise ValueError(f'Unknown source file: {file}')
        path=source_path(file,work,input_root)
        if not path.is_file():raise ValueError(f'Missing source: {file}')
        if pdf:
            match=re.match(r'^\s*(?:page\s*[:=]?\s*|p\.?\s*)(\d+)\b',locator,re.I)
            if not match or not 1<=int(match[1])<=pdf['page_count']:raise ValueError('Invalid PDF page locator')
            page=int(match[1]);suffix=locator[match.end():].strip()
            locator=f'page:{page}'+(suffix if suffix.startswith(':line:') else '')
            text=(Path(work)/pdf['text_file']).read_text(encoding='utf-8')
            pages={int(m[1]):m[2] for m in re.finditer(r'\[page:(\d+)\]\s*\n(.*?)(?=\n\[page:\d+\]|\Z)',text,re.S)}
            text=' '.join(pages.get(i,'') for i in range(page-1,page+2))
            q=normalize_quote(quote)
            if q and q not in normalize_quote(pages.get(page,'')) and any(q in normalize_quote(pages.get(i,'')) for i in (page-1,page+1)):raise ValueError('Quote occurs on a different PDF page')
        else:
            text=path.read_text(encoding='utf-8-sig')
            if path.suffix.lower()=='.json' and locator!='/':
                if locator.startswith(('/','$')):
                    try:
                        value=json.loads(text)
                        for part in path_parts(locator):value=value[int(part)] if isinstance(value,list) else value[part.strip("'")]
                        text=json.dumps(value,ensure_ascii=False)
                    except (KeyError,IndexError,ValueError,TypeError):raise ValueError(f'Invalid JSON locator {file} {locator}')
                elif not locator.startswith('line:'):raise ValueError(f'JSON record requires a pointer, JSONPath or line locator: {file}')
        q=normalize_quote(quote)
        if sum(c.isalnum() for c in q)<15 or q not in normalize_quote(text):raise ValueError(f'Quote not verified in {file} {locator}')
        return {'file':file,'locator':locator,'excerpt':quote,'verified_review':True},q
    def identifier_matches(kind,value,q):
        if kind=='doi':return doi(value) in {doi(m.group()) for m in DOI.finditer(q)}
        value=normalize_quote(value)
        return bool(re.search(r'(?<![\w.])'+re.escape(value)+r'(?![\w.])',q))
    def matches(n,q):
        if n.get('doi') and identifier_matches('doi',n['doi'],q) or any(identifier_matches(k,v,q) for k,v in n.get('identifiers',{}).items()):return True
        title=tokens(n.get('title'))-STOP;hit=title&tokens(q)
        au=first_author(n);year=str(n.get('year') or '')
        return (len(hit)>=2 and (au and au in tokens(q) or year and year in q)) or bool(au and au in tokens(q) and year and year in q)
    def global_id_match(n,q):
        return bool(n.get('doi') and identifier_matches('doi',n['doi'],q) or any(identifier_matches(k,v,q) for k,v in n.get('identifiers',{}).items() if k in ('arxiv','pmid','pmcid')))
    for op in ('add_nodes','add_verified_edges','merge_works','set_import_state'):
        for item in patches.get(op,[]):
            a,q=anchor(item);record={'operation':op,'source':a}
            if op=='add_nodes':
                loader=Loader(input_root,work=work);raw=loader.node(item,a,False)
                if not raw:raise ValueError('Missing node metadata')
                n=loader.nodes[raw];title=tokens(n['title'])-STOP
                ids={**n['identifiers'],**({'doi':n['doi']} if n['doi'] else {})}
                if not title or len(title&tokens(q))<min(3,max(1,len(title)*.6)) or any(not identifier_matches(k,v,q) for k,v in ids.items()):raise ValueError('Quote does not ground node metadata')
                new=resolve({'nodes':[n],'edges':[],'files':[],'issues':[],'imports':[]},{})['nodes'];cid=next(iter(new))
                if cid in nodes:raise ValueError('Work already exists: '+cid)
                nodes.update(new);states[cid]={'status':'unknown','records':[]};record['work_id']=cid
            elif op=='add_verified_edges':
                s,t=identity(item['citing']),identity(item['cited'])
                owners={k for k,n in nodes.items() if any(x['file']==a['file'] and not re.search(r'/(?:reference|references|referenceList|referenced_works|citations|citationList)/',x['locator'],re.I) for x in n['sources'])}
                pdf_owner=next((d['owner'] for d in graph['pdf_digest'] if d['file']==a['file']),None)
                if s==t or not matches(nodes[t],q) or not (pdf_owner==s or owners=={s} or matches(nodes[s],q)):raise ValueError('Quote does not ground both citation endpoints')
                e=next((e for e in graph['edges'] if (e['source'],e['target'])==(s,t)),None)
                record['added']=e is None
                if e is None:e={'source':s,'target':t,'relation':'cites','evidence':[],'contexts':[]};graph['edges'].append(e)
                if a not in e['evidence']:e['evidence'].append(a)
                if item.get('context_cue'):e['contexts'].append({**a,'cue':item['context_cue']})
                graph['ambiguous_edges']=[edge for edge in graph['ambiguous_edges'] if {edge['source'],edge['target']}!={s,t}]
                record.update(source_work=s,target_work=t)
            elif op=='merge_works':
                s,t=identity(item['primary']),identity(item['secondary']);n,m=nodes[s],nodes[t]
                version_link=re.search(r'version|preprint|published|journal|conference|proceedings|workshop|arxiv|biorxiv|medrxiv|chemrxiv|ssrn|same work|revision|revised|formerly|accepted|appeared|is[_-]preprint[_-]of|has[_-]preprint|is[_-]version[_-]of|is[_-]identical[_-]to|版本|预印本|期刊',q)
                if s==t or sequel_conflict(n,m) or bool(n['warnings'])!=bool(m['warnings']) or not matches(n,q) or not matches(m,q) or not (version_link or global_id_match(n,q) and global_id_match(m,q)):raise ValueError('Quote does not ground compatible versions')
                n['aliases']=sorted(set(n['aliases']+m['aliases']+[t]));n['versions']+=m['versions'];n['sources']+=m['sources']+[a]
                n['identifiers'].update({k:v for k,v in m['identifiers'].items() if k not in n['identifiers']})
                n['institutions']=sorted(set(n['institutions']+m['institutions']))
                n['merge_evidence']+=m['merge_evidence']
                n['merge_evidence'].append({'rule':'verified review','members':[v['raw_id'] for v in n['versions']],'source':a})
                for field in ('title','doi','authors','abstract','year','venue'):
                    if not n[field]:
                        n[field]=m[field]
                        if field in m['field_sources']:n['field_sources'][field]=m['field_sources'][field]
                    elif m[field] and n[field]!=m[field]:
                        values=n['conflicts'].setdefault(field,[n[field]])
                        if m[field] not in values:values.append(m[field])
                for key in ('edges','ambiguous_edges'):
                    merged={}
                    for e in graph[key]:
                        e['source']=s if e['source']==t else e['source'];e['target']=s if e['target']==t else e['target']
                        if e['source']==e['target']:continue
                        k=(e['source'],e['target'],e['relation'])
                        if k in merged:
                            for field in ('evidence','contexts','raw_pairs','raw_support'):merged[k].setdefault(field,[]).extend(x for x in e.get(field,[]) if x not in merged[k][field])
                        else:merged[k]=e
                    graph[key]=list(merged.values())
                states[s]['records']+=states.pop(t)['records'];states[s]['status']=import_status(states[s]['records'])
                for entry in states[s]['records']:entry['canonical_work_id']=s
                graph['detected_seeds']=list(dict.fromkeys(s if k==t else k for k in graph['detected_seeds']))
                for d in graph['pdf_digest']:
                    if d['owner']==t:d['owner']=s
                graph['identity_clusters']=[c for c in graph['identity_clusters'] if c['canonical_work_id'] not in (s,t)]+[{'canonical_work_id':s,'members':n['versions'],'merge_evidence':n['merge_evidence'],'conflicts':n['conflicts'],'warnings':n['warnings']}]
                for pair in graph['ambiguous_identity_pairs']:
                    for key in ('left','right'):
                        if pair[key]==t:pair[key]=s
                graph['ambiguous_identity_pairs']=[p for p in graph['ambiguous_identity_pairs'] if p['left']!=p['right']]
                for ref in graph['unresolved_references']:ref['candidate_work_ids']=list(dict.fromkeys(s if x==t else x for x in ref.get('candidate_work_ids',[])))
                del nodes[t];record.update(primary=s,secondary=t)
            else:
                cid=identity(item['work']); status=item['status']
                if not matches(nodes[cid],q) or not re.search(r'import|library|existing|new|pending|true|false|已导入|未导入',q):raise ValueError('Quote does not ground import state')
                entry={'canonical_work_id':cid,'record':{'import_status':status},'source':a}
                actual=import_status([entry])
                status_text=DOI.sub('',q)
                negative=bool(re.search(r'not[_ -]?imported|not[_ -]?in[_ -]?library|\bnew\b|pending|\bfalse\b|未导入',status_text))
                positive=bool(re.search(r'imported|existing|in[_ -]?library|\btrue\b|已导入',status_text))
                if actual=='unknown' or actual=='explicit_not_imported' and not negative or actual=='already_imported' and (not positive or negative):raise ValueError('Quote does not support requested import status')
                record['added']=entry not in states[cid]['records']
                if record['added']:states[cid]['records'].append(entry)
                states[cid]['status']=import_status(states[cid]['records']);record['work_id']=cid
            history.append(record)
    for item in patches.get('split_works',[]):
        cid=identity(item['work']);n=nodes[cid];ref=item['member_raw_id_or_doi'].lower()
        members=[v for v in n['versions'] if ref in (v['raw_id'].lower(),v.get('raw_alias','').lower(),v['doi'].lower())]
        if not members or len(members)==len(n['versions']):raise ValueError('Split must select a proper subset of known members')
        remaining=[v for v in n['versions'] if v not in members]; moved={v['raw_id'] for v in members}
        if cid.startswith('doi:') and any('doi:'+v['doi']==cid for v in members) and not any('doi:'+v['doi']==cid for v in remaining):
            members,remaining=remaining,members;moved={v['raw_id'] for v in members}
        from extract_fact_pack import digest
        new_id='work:'+digest('|'.join(sorted(moved)))
        if new_id in nodes:raise ValueError('Split identity already exists')
        def rebuild(versions,key):
            best=max(versions,key=lambda v:(bool(v['title']),bool(v['doi'])))
            aliases=sorted({x for v in versions for x in [v['doi'],v.get('raw_alias'),*v['identifiers'].values()] if x})
            return {**n,'id':key,'canonical_work_id':key,'versions':versions,'aliases':aliases,'title':best['title'],'doi':best['doi'],'year':best['year'],'identifiers':best['identifiers'],'sources':[a for v in versions for a in v['sources']],'merge_evidence':[],'conflicts':{},'field_sources':{},'abstract':'','reference_text':'','authors':[]}
        # An ambiguous edge cannot be assigned to a version without new evidence.
        for key in ('edges','ambiguous_edges'):
            rebuilt=[]
            for edge in graph[key]:
                if cid not in (edge['source'],edge['target']):rebuilt.append(edge);continue
                if any(a.get('verified_review') for a in edge['evidence']) or not edge.get('raw_support'):raise ValueError('Split requires member-level edge attribution')
                versions={}
                for support in edge['raw_support']:
                    s,t=(new_id if endpoint==cid and support['pair'][i] in moved else endpoint for i,endpoint in enumerate((edge['source'],edge['target'])))
                    if s==t:continue
                    obj=versions.setdefault((s,t),{'source':s,'target':t,'relation':edge['relation'],'evidence':[],'contexts':[],'raw_pairs':[],'raw_support':[]})
                    for field in ('evidence','contexts'):obj[field]+=[x for x in support[field] if x not in obj[field]]
                    if support['pair'] not in obj['raw_pairs']:obj['raw_pairs'].append(support['pair'])
                    obj['raw_support'].append(support)
                rebuilt.extend(versions.values())
            graph[key]=rebuilt
        nodes[cid]=rebuild(remaining,cid);nodes[new_id]=rebuild(members,new_id)
        records=states[cid]['records']; moved_records=[r for r in records if r.get('id') in moved]
        if any(r.get('id') is None for r in records):raise ValueError('Split requires attributable import records')
        states[cid]['records']=[r for r in records if r not in moved_records];states[new_id]={'records':moved_records}
        for k in (cid,new_id):
            for r in states[k]['records']:r['canonical_work_id']=k
            states[k]['status']=import_status(states[k]['records'])
        for d in graph['pdf_digest']:
            if d['owner']==cid and any(a['file']==d['file'] for v in members for a in v['sources']):d['owner']=new_id
        graph['identity_clusters']=[c for c in graph['identity_clusters'] if c['canonical_work_id']!=cid]
        for k in (cid,new_id):
            if len(nodes[k]['versions'])>1:graph['identity_clusters'].append({'canonical_work_id':k,'members':nodes[k]['versions'],'merge_evidence':[],'conflicts':{},'warnings':nodes[k]['warnings']})
        history.append({'operation':'split_works','work_id':cid,'new_work':new_id,'member':item['member_raw_id_or_doi']})
    if 'set_seeds' in patches:
        graph['detected_seeds']=list(dict.fromkeys(identity(x) for x in patches['set_seeds']));graph['unresolved_seeds']=[]
        history.append({'operation':'set_seeds','seeds':graph['detected_seeds']})
    graph['known_ids']=known_identifiers(nodes)
    return graph
