"""Case I/O, contract normalization and independent JSON Schema validation."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import json, os, re, tempfile
from pathlib import Path

def read(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default

def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(value, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())

def contract(case):
    c = case.get("output_contract", {})
    if isinstance(c, dict):
        while isinstance(c, dict):
            found = False
            for k in ("json_schema", "schema", "result_schema", "result.json","result_json"):
                if isinstance(c.get(k), (dict,list)):
                    c = c[k]
                    found = True
                    break
            if not found: break
        if isinstance(c,dict) and any(k in c for k in ("properties","type","$ref","allOf","anyOf","oneOf","additionalProperties","maxProperties","minProperties","required")):
            return c
        fields = c.get("required_fields", c.get("fields", c.get("required", c))) if isinstance(c,dict) else c
    else:
        fields = c
    if isinstance(fields, list):
        return {"type":"object", "required":[str(x if isinstance(x,str) else x.get("name",x.get("field",""))) for x in fields if isinstance(x,(str,dict)) and (isinstance(x,str) or x.get("required",True) is not False)], "properties": {
            str(x if isinstance(x,str) else x.get("name", x.get("field",""))):
            ({} if isinstance(x,str) else x.get("schema", {k:v for k,v in x.items() if k in ("type","items","properties","description","required")}))
            for x in fields if isinstance(x,(str,dict))}}
    if isinstance(fields,dict):
        return {"type":"object","required":list(fields),"properties":{k:(v if isinstance(v,dict) else {"type":v} if v in ("object","array","string","number","integer","boolean","null") else {"description":str(v)}) for k,v in fields.items()}}
    return {"type":"object","properties":{}}

TYPES = {"object":dict,"array":list,"string":str,"number":(int,float),"integer":int,"boolean":bool,"null":type(None)}

def equal_json(a,b):
    if isinstance(a,bool) or isinstance(b,bool):return type(a)==type(b) and a==b
    if isinstance(a,dict) and isinstance(b,dict):return a.keys()==b.keys() and all(equal_json(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(equal_json(x,y) for x,y in zip(a,b))
    return a==b

def property_path(path,key):
    return path+"."+key if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",key) else path+"["+json.dumps(key,ensure_ascii=False)+"]"

def resolve_ref(root, ref):
    """Resolve local JSON Pointer references, including the document root."""
    if ref == "#":
        return root
    if not isinstance(ref,str) or not ref.startswith("#/"):
        return None
    target=root
    try:
        for part in ref[2:].split("/"):
            part=part.replace("~1","/").replace("~0","~")
            target=target[int(part)] if isinstance(target,list) else target[part]
    except (KeyError,TypeError,IndexError,ValueError):
        return None
    return target

def expanded_schema(s, root):
    """Expand references for projection, preserving sibling constraints."""
    seen=set()
    while isinstance(s,dict) and "$ref" in s:
        ref=s["$ref"]
        siblings={k:v for k,v in s.items() if k!="$ref"}
        target=resolve_ref(root,ref)
        if not isinstance(ref,str) or ref in seen or not isinstance(target,dict):
            return siblings
        seen.add(ref)
        s={**target,**siblings}
    return s

def schema_properties(schema, root, depth=0, seen=None):
    """Find declared properties through local references and combinators."""
    if seen is None:seen=set()
    if depth>30 or id(schema) in seen:return {}
    seen.add(id(schema))
    schema=expanded_schema(schema,root)
    if not isinstance(schema,dict):return {}
    props=dict(schema.get('properties',{}))
    for keyword in ('allOf','anyOf','oneOf'):
        for branch in schema.get(keyword,[]):
            props.update(schema_properties(branch,root,depth+1,seen))
    return props

def validate(value, schema, path="$", root=None):
    """Validate common JSON Schema keywords; report unsupported assertions separately."""
    root = schema if root is None else root
    if not isinstance(schema,dict):
        return [] if schema is not False else [path+": forbidden"]
    if "$ref" in schema:
        try:
            target = resolve_ref(root,schema["$ref"])
            if target is None or target is schema:
                return [path+": unresolved or circular schema reference"]
            return validate(value,target,path,root) + validate(value,{k:v for k,v in schema.items() if k!="$ref"},path,root)
        except (KeyError,TypeError,IndexError,RecursionError):
            return [path+": unresolved schema reference"]
    errors = []
    typ = schema.get("type")
    if typ:
        kinds = typ if isinstance(typ,list) else [typ]
        if not any(t in TYPES and (isinstance(value,TYPES[t]) or t=="integer" and isinstance(value,float) and value.is_integer()) and not (t in ("integer","number") and isinstance(value,bool)) for t in kinds):
            return [path+": expected "+str(typ)]
    if "enum" in schema and not any(equal_json(value,x) for x in schema["enum"]): errors.append(path+": enum")
    if "const" in schema and not equal_json(value,schema["const"]): errors.append(path+": const")
    for key in ("allOf","anyOf","oneOf"):
        if key in schema:
            checks = [validate(value,s,path,root) for s in schema[key]]
            if key=="allOf": errors.extend(e for c in checks for e in c)
            elif (sum(not c for c in checks)<1 if key=="anyOf" else sum(not c for c in checks)!=1): errors.append(path+": "+key)
    if 'not' in schema and not validate(value,schema['not'],path,root):errors.append(path+': not')
    if 'if' in schema:
        branch='else' if validate(value,schema['if'],path,root) else 'then'
        if branch in schema:errors.extend(validate(value,schema[branch],path,root))
    if isinstance(value,dict):
        if len(value)<schema.get("minProperties",0) or len(value)>schema.get("maxProperties",float("inf")):errors.append(path+": property count bounds")
        props = schema.get("properties",{})
        for k in schema.get("required",[]):
            if k not in value: errors.append(property_path(path,k)+": required")
        for k,v in value.items():
            patterns=[s for p,s in schema.get('patternProperties',{}).items() if re.search(p,k)]
            for sub in patterns:errors.extend(validate(v,sub,property_path(path,k),root))
            if k in props: errors.extend(validate(v,props[k],property_path(path,k),root))
            elif not patterns and schema.get("additionalProperties") is False: errors.append(property_path(path,k)+": unexpected")
            elif not patterns and isinstance(schema.get("additionalProperties"),dict): errors.extend(validate(v,schema["additionalProperties"],property_path(path,k),root))
        for k,required in schema.get('dependentRequired',{}).items():
            if k in value:
                for field in required:
                    if field not in value:errors.append(property_path(path,field)+': dependent required')
    if isinstance(value,list):
        prefix=schema.get('prefixItems',[]);items=schema.get('items',{})
        if isinstance(items,list):prefix=items;items=schema.get('additionalItems',{})
        for i,v in enumerate(value): errors.extend(validate(v,prefix[i] if i<len(prefix) else items,f"{path}[{i}]",root))
        if 'contains' in schema:
            count=sum(not validate(v,schema['contains'],path,root) for v in value)
            if not schema.get('minContains',1)<=count<=schema.get('maxContains',float('inf')):errors.append(path+': contains')
        if len(value)<schema.get("minItems",0): errors.append(path+": minItems")
        if len(value)>schema.get("maxItems",float("inf")): errors.append(path+": maxItems")
        if schema.get("uniqueItems") and any(equal_json(x,y) for i,x in enumerate(value) for y in value[:i]): errors.append(path+": uniqueItems")
    if isinstance(value,str):
        if len(value)<schema.get("minLength",0): errors.append(path+": minLength")
        if len(value)>schema.get("maxLength",float("inf")): errors.append(path+": maxLength")
        if "pattern" in schema and not re.search(schema["pattern"],value): errors.append(path+": pattern")
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        if value<schema.get("minimum",float("-inf")) or value>schema.get("maximum",float("inf")) or value<=schema.get("exclusiveMinimum",float("-inf")) or value>=schema.get("exclusiveMaximum",float("inf")): errors.append(path+": numeric bounds")
        if 'multipleOf' in schema and schema['multipleOf']>0 and abs(value/schema['multipleOf']-round(value/schema['multipleOf']))>1e-9:errors.append(path+': multipleOf')
    return errors


def validate_schema(value, schema, root=None):
    try:
        errors=validate(value,schema,root=root)
    except (KeyError,TypeError,ValueError,IndexError,RecursionError,re.error) as exc:
        return [{"path":"$","error":f"Invalid or unsupported schema assertion: {type(exc).__name__}: {exc}"}]
    return [{"path": e.rsplit(": ",1)[0], "error": e.rsplit(": ",1)[1]} for e in errors]

def make_partial_skeleton(case, schema, inventory):
    """Only populate honest values. A contract requiring evidence may be unsatisfiable before extraction."""
    root = schema
    missing = object()
    honest = {"case_id": case.get("case_id",case.get("id","unknown")),
              "status": "partial", "sources": [], "uncertainty": ["Extraction and scientific review pending."],
              "change_records": []}
    def build(s, key=""):
        if not isinstance(s,dict): return missing
        if "$ref" in s:
            return build(expanded_schema(s,root),key)
        if key=="status":
            return next((x for x in ("partial","incomplete","partial_success") if not validate(x,s,root=root)),missing)
        if key in honest:
            v=honest[key]
            if not validate(v,s,root=root): return v
            if key=="uncertainty" and not validate(v[0],s,root=root):return v[0]
        for branch in s.get("anyOf",s.get("oneOf",[])):
            v=build(branch,key)
            if v is not missing and not validate(v,s,root=root):return v
        if "allOf" in s:
            v={}
            for branch in s["allOf"]:
                b=build(branch,key)
                if isinstance(b,dict):v.update(b)
            return v
        t=s.get("type")
        if "properties" in s or t=="object":
            props=s.get("properties",{})
            return {k:v for k in set(s.get("required",[]))| (set(props)&set(honest)) if (v:=build(props.get(k,{}),k)) is not missing}
        if t=="array" and not s.get("minItems"):return []
        if t=="string" and not s.get("minLength") and not s.get("enum") and "const" not in s:return ""
        if t=="null" or isinstance(t,list) and "null" in t:return None
        return missing
    value=build(schema)
    if not isinstance(value,dict):value={}
    if not schema.get("properties") and schema.get("additionalProperties") is not False and not any(k in schema for k in ("allOf","anyOf","oneOf","$ref")):value.update(honest)
    return value

def describe_contract(schema):
    lines=[]
    def walk(s,path="$",required=True,depth=0):
        if not isinstance(s,dict) or depth>12:return
        label="required" if required else "optional"
        details={k:v for k,v in s.items() if k in ("type","enum","const","additionalProperties","minItems","maxItems","uniqueItems","$ref","minimum","maximum","minLength","maxLength")}
        lines.append(f"- `{path}` ({label}): "+json.dumps(details,ensure_ascii=False,separators=(",",":")))
        for k,v in s.get("properties",{}).items():walk(v,path+"."+k,k in s.get("required",[]),depth+1)
        for k in ("$defs","definitions"):
            for name,v in s.get(k,{}).items():walk(v,path+"."+k+"."+name,True,depth+1)
        if isinstance(s.get("items"),dict):walk(s["items"],path+"[]",True,depth+1)
        for k in ("allOf","anyOf","oneOf"):
            for i,v in enumerate(s.get(k,[])):walk(v,f"{path} ({k} {i+1})",required,depth+1)
    walk(schema)
    return "\n".join(lines)

def path_parts(key):
    if key.startswith('/'):return [p.replace('~1','/').replace('~0','~') for p in key[1:].split('/')]
    return [json.loads(m[1]) if m[1] else m[2] for m in re.finditer(r'\[("(?:[^"\\]|\\.)*")\]|([^.$\[\]]+)',key)]

def value_at(value,path,default=None):
    try:
        for part in path_parts(path):value=value[int(part)] if isinstance(value,list) else value[part]
        return value
    except (KeyError,IndexError,TypeError,ValueError):return default

def remaining_placeholders(result,meta):
    missing=object()
    return [item for item in meta.get('unmapped_required_paths',[]) if equal_json(value_at(result,item['path'],missing),item.get('value')) or value_at(result,item['path'],missing) is missing]

def completion_diagnostics(facts,evidence,reviews=None,finalized=False,unmapped=None,custom_saved=False,has_agent_input=None):
    reviews=reviews or {}; unmapped=unmapped or []
    rows=evidence['seeds']+evidence['candidates']
    def reviewed(row):
        n=facts['nodes'][row['id']]
        return any(k and isinstance(reviews.get(k),dict) and bool(reviews[k]) for k in [row['id'],row['short_id'],n['doi'],*n['aliases']])
    by_id={r['id']:r for r in rows}
    pdfs=[{'short_id':by_id.get(d['owner'],{}).get('short_id','?'),'file':d['file'],'text_file':d['text_file'],'title':d['title']} for d in facts['pdf_digest'] if d['owner'] not in by_id or not reviewed(by_id[d['owner']])]
    core=[r['short_id'] for r in evidence['candidates'][:10] if (r.get('title') or '').strip() and not reviewed(r)]
    seeds={r['id'] for r in evidence['seeds']}
    connected=any(e['source'] in seeds or e['target'] in seeds for e in facts['edges'] if e['relation']=='cites')
    if has_agent_input is None:
        has_agent_input=bool(reviews or facts.get('update_history') or custom_saved)
    ready=bool(finalized and seeds and connected and not evidence.get('unresolved_seeds') and not unmapped and has_agent_input)
    return {'completion_ready':ready,'unmapped_required_paths':unmapped,'unreviewed_pdf_files':pdfs,'unreviewed_core_ids':core,'finalized':finalized,'custom_saved':custom_saved,'has_agent_input':bool(has_agent_input)}

def synthesize_contract_draft(case,schema,facts,evidence,reviews=None,overrides=None,finalized=False,change_records=None,synthesis_meta=None):
    """Project observed domain objects into the supplied schema; never invent identities."""
    nodes=facts['nodes']; reviews=reviews or {}; overrides=overrides or {}
    def enrich(row):
        n=nodes[row['id']]; state=facts['local_import_state'][row['id']]
        review=next((reviews[k] for k in [row.get('short_id'),row['id'],n['doi'],*n['aliases']] if k in reviews),{})
        reason='; '.join(row.get('roles',[])) or 'Observed seed work'
        selection='include' if (n.get('title') or '').strip() and not n.get('warnings') and (row.get('hop') is not None or any(s.get('co_citation_count') or s.get('coupling_count') for s in row.get('signals',[]))) else 'uncertain'
        if not (n.get('title') or '').strip():reason='Identifier-only reference stub without retained title/author metadata in offline snapshot.'
        elif not review:reason+=' (provisional structural signal; review PDF/source methods)'
        result={**n,**row,'work_id':row['id'],'import_status':state['status'],'import_state':state,
                'reason':reason,'summary':(n.get('abstract') or reason)[:750], 'scientific_role':'; '.join(row.get('roles',[])) or 'Observed seed work',
                'selection':selection,'decision':selection,'evidence':n['sources'],**review}
        if 'decision' in review and 'selection' not in review:result['selection']=review['decision']
        if 'selection' in review and 'decision' not in review:result['decision']=review['selection']
        return result
    seeds=[enrich(x) for x in evidence['seeds']]; candidates=[enrich(x) for x in evidence['candidates']]
    def declared_fields(spec):
        if isinstance(spec,dict):
            return set(spec.get('properties',{}))|{k for v in spec.values() for k in declared_fields(v)}
        if isinstance(spec,list):return {k for v in spec for k in declared_fields(v)}
        return set()
    declared=declared_fields(schema)
    def concise(row):
        fields=('id','canonical_work_id','work_id','short_id','doi','title','authors','year','venue','rank','score','hop','path_length','direction','roles','scientific_role','selection','decision','reason','import_status','path','sources','warnings','conflicts','signals','direct_citation','versions')
        reviewed=next((reviews[k] for k in [row.get('short_id'),row['id'],row.get('doi'),*nodes[row['id']]['aliases']] if k in reviews),{})
        result={k:v for k,v in row.items() if k in fields or k in reviewed or k in declared}
        # Full evidence is in facts.json and the edge sidecar; retain representative anchors.
        if 'sources' in result and 'sources' not in declared:result['sources']=[{k:a[k] for k in ('file','locator')} for a in result['sources'][:3]]
        if 'versions' in result and 'versions' not in declared:
            versions=[{k:v for k,v in version.items() if k in ('doi','title','year','version')} for version in result['versions']]
            result['versions']=list({json.dumps(v,sort_keys=True,ensure_ascii=False):v for v in versions}.values())
        if 'conflicts' in result and 'conflicts' not in declared:
            result['conflicts']={k:[str(x)[:120] for x in v[:3]] if k=='abstract' else v for k,v in result['conflicts'].items()}
        if 'path' in result and result['path'] and 'path' not in declared:
            path=result['path']
            result['path']={**path,'hops':[{**h,'evidence':[{k:a[k] for k in ('file','locator')} for a in h['evidence'][:1]],'contexts':[{k:v for k,v in a.items() if k in ('file','locator','cue')} for a in h['contexts']]} for h in path['hops']]}
        if 'signals' in result and 'signals' not in declared:
            result['signals']=[{**sig,'shared_terms':sig['shared_terms'][:12]} for sig in result['signals']]
        return result
    seeds=[concise(x) for x in seeds];candidates=[concise(x) for x in candidates]
    edges=[{**e,'citing':e['source'],'cited':e['target'],'citing_id':e['source'],'cited_id':e['target']} for e in facts['edges']]
    paths=[{**p,'source':p['seed'],'path_length':p['length']} for p in evidence['paths']]
    states=[{'id':k,'work_id':k,'canonical_work_id':k,'title':nodes[k]['title'],'import_status':v['status'],**v} for k,v in facts['local_import_state'].items()]
    states.sort(key=lambda x:x['import_status']=='unknown')
    uncertainty=['Offline retained snapshots only; absent citations or import records do not establish global or new status. Scientific roles are structural hypotheses pending review.']
    if facts['pdf_label_discrepancies']:uncertainty.append('PDF label discrepancies: '+ '; '.join(x['file']+' vs '+x['metadata_file']+' ('+', '.join(x['fields'])+')' for x in facts['pdf_label_discrepancies']))
    if facts.get('unresolved_references'):uncertainty.append(f"{len(facts['unresolved_references'])} unresolved reference mentions.")
    if evidence.get('unresolved_seeds'):uncertainty.append('Some requested seeds could not be resolved.')
    source_list=list({(a['file'],a['locator']):a for n in nodes.values() for a in n['sources']}.values())
    domain={}
    def aliases(value,*keys):
        for key in keys:domain[norm(key)]=value
    has_agent_input=bool(reviews or overrides or facts.get('update_history'))
    status='success' if completion_diagnostics(facts,evidence,reviews,finalized,has_agent_input=has_agent_input)['completion_ready'] else 'partial'
    if status=='partial':uncertainty.append('Checkpoint pending review.' if not finalized else 'Completion requires a resolved seed-connected citation edge, substantive agent input and resolved required contract mappings.')
    aliases(facts['case_id'],'case_id'); aliases(status,'status')
    aliases(seeds,'seeds','seed_papers','seed_works','seed'); aliases(candidates,'candidates','papers','results','ranked_candidates','related_works','works')
    aliases(edges,'edges','citation_edges','edge','citations'); aliases(paths,'paths','lineage','genealogy','method_genealogy','lineage_summary','citation_paths')
    aliases(evidence['traces'],'traces','iterations','trace_iterations','hop_layers'); aliases(facts['identity_clusters'],'identity_clusters','dedup','version_merges','clusters')
    aliases(facts.get('ambiguous_identity_pairs',[]),'ambiguous_identities','ambiguous_identity_pairs','ambiguous_pairs')
    aliases(states,'local_import_state','import_audit','import_statuses','import_states'); aliases(facts['pdf_label_discrepancies'],'pdf_label_discrepancies','discrepancies','label_mismatches')
    aliases(evidence['network_summary'],'network_summary','graph_summary'); aliases(evidence['roles'],'roles'); aliases(source_list,'sources','evidence','source_anchors')
    aliases(uncertainty,'uncertainty','limitations','omissions','uncertainty_notes'); aliases([],'change_records'); aliases(evidence.get('unresolved_seeds',[]),'unresolved_seeds'); aliases(facts.get('unresolved_references',[]),'unresolved_references')
    aliases(' '.join(uncertainty),'summary','scope','description','report','conclusion'); aliases(evidence['directed_paths'] if 'directed_paths' in evidence else paths,'directed_paths')
    for direction in ('backward','forward','parallel','mixed'):
        aliases([x for x in candidates if x.get('direction')==direction or direction=='parallel' and any('parallel' in role.lower() for role in x['roles']) or x.get('direction')=='both' and direction in ('backward','forward')],direction,direction+'_papers',direction+'_candidates',direction+'_results')
    selected=[x for x in candidates if x['decision'] in ('include','selected','accept','accepted','retain','included')]
    excluded=[x for x in candidates if x['decision'] in ('exclude','excluded','reject','rejected')]
    changes=change_records if change_records is not None else [{'operation':'extract'},{'operation':'trace'}]+facts.get('update_history',[])
    compact_nodes=[{k:n[k] for k in ('id','title','doi','year','authors','identifiers','aliases')} for n in nodes.values()]
    full_payload=dict(case_id=facts['case_id'],status=status,seeds=seeds,candidates=candidates,
        selected_candidates=selected,excluded_candidates=excluded,screening=[{'id':x['id'],'decision':x['decision'],'reason':x['reason']} for x in candidates],
        nodes=compact_nodes,edges=edges,paths=paths,directed_paths=evidence.get('directed_paths',paths),traces=evidence['traces'],
        backward_trace=[x for x in evidence['traces'] if x['direction']=='backward'],forward_trace=[x for x in evidence['traces'] if x['direction']=='forward'],
        related_candidates=[{'id':x['id'],'title':x['title'],'roles':x['roles']} for x in candidates if not x['direct_citation']],roles=evidence['roles'],network_summary=evidence['network_summary'],
        identity_clusters=facts['identity_clusters'],ambiguous_identity_pairs=facts.get('ambiguous_identity_pairs',[]),unresolved_references=facts.get('unresolved_references',[]),
        local_import_state=states,pdf_label_discrepancies=facts['pdf_label_discrepancies'],tracking_ablation=evidence.get('tracking_ablation',{}),
        scope={'mode':'offline','focus_terms':case.get('focus_terms',[]),'max_hops':case.get('max_hops',3)},search_log=facts['observed_requests'],quality_checks={'warnings':facts['warnings'],'unresolved_seed_count':len(evidence.get('unresolved_seeds',[]))},
        sources=source_list,uncertainty=uncertainty,change_records=changes)
    for key,value in full_payload.items():aliases(value,key)
    aliases(candidates,'candidate_papers','recommended_papers')
    aliases(selected,'selected_candidates','selected_papers','included_papers','core_papers','final_candidates','filtered_results','screened_results'); aliases(seeds,'seed_records'); aliases([x['id'] for x in seeds],'seed_ids')
    aliases(edges,'edge_table','citation_graph'); aliases(paths,'path_explanations','trace_paths')
    aliases(facts['identity_clusters'],'deduplication','deduplication_records'); aliases(evidence['roles'],'network_roles')
    aliases(source_list,'source_evidence'); aliases(facts['observed_requests'],'query_log','search_queries'); aliases(evidence['traces'],'search_iterations','iteration_log'); aliases(full_payload['screening'],'screening_log')
    aliases(full_payload['scope'],'search_strategy','query_strategy','search_scope'); aliases(states,'import_state','incremental_import')
    for key,st in [('already_imported','already_imported'),('new_candidates','explicit_not_imported'),('import_unknown','unknown')]:aliases([x for x in states if x['status']==st],key)
    aliases(full_payload['quality_checks'],'quality_assessment'); aliases(changes,'changes'); aliases(full_payload['tracking_ablation'],'ablation','tracking_gain')
    missing=object()
    findings=list(uncertainty)
    for row in candidates+seeds:
        if row.get('title'):
            findings.append(f"{row['title']}: {row.get('summary',row['reason'])}")
    def fallback_items(item):
        item=expanded_schema(item,schema)
        if not isinstance(item,dict):return findings
        fields={norm(k) for k in schema_properties(item,schema)}
        if fields & {'hops','length','pathlength','stepcount','seed','start','destination'}:
            return paths
        if fields & {'citing','cited','citingid','citedid','citingworkid','citedworkid','citingdoi','citeddoi'} or {'source','target'}<=fields:
            return edges
        if fields & {'file','sourcefile','locator','sourcelocator','excerpt'}:
            return source_list
        if fields & {'id','workid','canonicalworkid','paperid','paperdoi','doi','papertitle','authors','publicationyear','shortid','scientificrole','selection','rank','importstatus'}:
            return candidates or seeds
        if item.get('type')=='object' or fields:
            summaries=[{'summary':x,'finding':x,'key_finding':x,'description':x,'reason':x,'title':x,'text':x,'statement':x} for x in findings]
            return summaries
        return findings

    unmapped={}
    def project(s,v=missing,key='',depth=0,path='$',required=True,root_level=True):
        def mark(reason):
            if required:unmapped[path]={'path':path,'type':s.get('type','enum' if 'enum' in s else 'unspecified'),'reason':reason}
        if v is missing and root_level and depth==0 and key:v=domain.get(norm(key),missing)
        if depth>30:return None
        if not isinstance(s,dict):return None if v is missing else v
        if '$ref' in s:
            return project(expanded_schema(s,schema),v,key,depth+1,path,required,root_level)
        if 'const' in s:return s['const']
        if 'enum' in s:
            options=s['enum']; equivalents={'success':['complete','completed','ok','done'],'partial':['incomplete','partial_success'],'explicit_not_imported':['not_imported','new','pending_import'],'already_imported':['existing','imported'],'candidate':['include','selected','accept','accepted','retain','review'],'include':['selected','candidate','accept','accepted','retain','included'],'uncertain':['review','candidate','pending','ambiguous'],'mixed':['any','parallel'],'forward_edge':['backward','cites','outgoing'],'reverse_edge':['forward','cited_by','incoming']}
            for x in [v,*equivalents.get(str(v),[])]:
                if x in options:return x
            mark('unmapped enum')
            return next((x for x in ('unknown','unresolved','partial','uncertain','not_applicable') if x in options),options[0] if options else None)
        for kw in ('anyOf','oneOf'):
            if kw in s:
                alternatives=[]
                siblings={k:z for k,z in s.items() if k!=kw}
                common=project(siblings,v,key,depth+1,path,required,root_level) if siblings.get('properties') or siblings.get('required') else None
                before=dict(unmapped);branch_meta=[]
                for branch in s[kw]:
                    unmapped.clear();unmapped.update(before)
                    x=project(branch,v,key,depth+1,path,required,root_level)
                    if isinstance(common,dict) and isinstance(x,dict):x={**common,**x}
                    if not validate(x,s,root=schema):return x
                    alternatives.append(x);branch_meta.append(dict(unmapped))
                if alternatives:
                    i=min(range(len(alternatives)),key=lambda i:len(validate(alternatives[i],s,root=schema)))
                    unmapped.clear();unmapped.update(branch_meta[i])
                    return alternatives[i]
        if 'allOf' in s:
            objs=[project(x,v,key,depth+1,path,required,root_level) for x in s['allOf']]
            siblings={k:z for k,z in s.items() if k!='allOf'}
            if siblings.get('properties') or siblings.get('required'):
                objs.insert(0,project(siblings,v,key,depth+1,path,required,root_level))
            if all(isinstance(x,dict) for x in objs):return {k:z for obj in objs for k,z in obj.items()}
            for x in objs:
                if not validate(x,s,root=schema):return x
        t=s.get('type') or ('object' if 'properties' in s else 'array' if 'items' in s else None)
        if isinstance(t,list):
            if v is None and 'null' in t:return None
            t=next((x for x in t if x!='null'),t[0])
        if t=='object':
            if isinstance(v,list):v=v[0] if v else {}
            obj=v if isinstance(v,dict) else {}; props=s.get('properties',{}); reqs=s.get('required',[])
            if v is missing and not reqs:mark('unmapped object')
            if not props and s.get('additionalProperties') is not False and not isinstance(s.get('additionalProperties'),dict):return obj
            idx={norm(k):x for k,x in obj.items()}; result={}
            for k,sub in props.items():
                x=idx.get(norm(k),missing)
                synonym={'sourcefile':'file','sourcelocator':'locator','paperdoi':'doi','publicationyear':'year','papertitle':'title','rationale':'reason','relevance':'reason','scientificsummary':'summary','citationcontext':'contexts','stepcount':'length','pathlength':'length','start':'seed','end':'target','citingworkid':'source','citedworkid':'target','citingdoi':'source','citeddoi':'target','direction':'traversal','decision':'selection','selection':'decision'}
                if x is missing and norm(k) in synonym:x=idx.get(synonym[norm(k)],missing)
                if x is missing and norm(k)=='paper' and 'id' in obj:x=obj
                if norm(k) in ('citingdoi','citeddoi') and isinstance(x,str) and x in nodes:x=nodes[x]['doi']
                if x is missing and norm(k) in ('workid','canonicalworkid','paperid','paper','doi','title','id'):
                    x=idx.get('id',missing) if norm(k) not in ('doi','title') else missing
                if x is missing and root_level:x=domain.get(norm(k),missing)
                if x is not missing or k in reqs:result[k]=project(sub,x,k,depth+1,property_path(path,k),k in reqs,False)
            for k in reqs:
                if k not in result:result[k]=project({},idx.get(norm(k),missing),k,depth+1,property_path(path,k),True,False)
            if not root_level and s.get('additionalProperties') is not False:
                extra=s.get('additionalProperties',{})
                for k,x in obj.items():
                    if k in props or k in result or len(result)>=s.get('maxProperties',float('inf')):continue
                    if isinstance(extra,dict) and validate(x,extra,root=schema):continue
                    result[k]=x
            return result
        if t=='array':
            if v is missing:mark('unmapped array')
            seq=v if isinstance(v,list) else list(v.values()) if isinstance(v,dict) else [] if v is missing or v is None else [v]
            result=[]
            for x in seq:
                if len(result)>=s.get('maxItems',len(seq)):break
                before=dict(unmapped)
                y=project(s.get('items',{}),x,key,depth+1,f'{path}[{len(result)}]',required,False)
                if not s.get('uniqueItems') or y not in result:result.append(y)
                else:unmapped.clear();unmapped.update(before)
            if len(result)<s.get('minItems',0):
                mark('generic minimum-items fallback')
                for x in ([] if norm(key) in {'selectedcandidates','selectedpapers','includedpapers','corepapers','finalcandidates','filteredresults','screenedresults'} else fallback_items(s.get('items',{}))):
                    before=dict(unmapped)
                    y=project(s.get('items',{}),x,key,depth+1,f'{path}[{len(result)}]',required,False)
                    if y not in result and not validate(y,s.get('items',{}),root=schema):
                        result.append(y)
                    else:unmapped.clear();unmapped.update(before)
                    if len(result)>=s['minItems']:break
            return result[:s.get('maxItems',len(result))]
        if t=='string':
            if isinstance(v,list):v='; '.join(str(x.get('title') or x.get('id') or x) if isinstance(x,dict) else str(x) for x in v)
            if isinstance(v,dict):v=v.get('id') or v.get('summary') or v.get('title') or 'See supporting report.'
            if v is missing:mark('unmapped string')
            if v is missing or v is None or v=='':v='unknown'
            return str(v)[:s.get('maxLength',100000)]
        if t in ('number','integer'):
            if v is missing or not isinstance(v,(int,float)) or isinstance(v,bool):mark('unmapped numeric value')
            return (int(v) if t=='integer' else v) if isinstance(v,(int,float)) and not isinstance(v,bool) else s.get('minimum',0)
        if t=='boolean':
            if v is missing or not isinstance(v,bool):mark('unmapped boolean')
            return v if isinstance(v,bool) else False
        if t=='null':
            if v is missing:mark('unmapped null')
            return None
        if v is missing:mark('unmapped value')
        return None if v is missing else v
    root={k:domain[norm(k)] for k in schema_properties(schema,schema) if norm(k) in domain}
    result=project(schema,root)
    def root_permissive(s,depth=0):
        s=expanded_schema(s,schema)
        return depth<20 and s.get('additionalProperties') is not False and all(root_permissive(x,depth+1) for key in ('allOf','anyOf','oneOf') for x in s.get(key,[]) if isinstance(x,dict))
    if isinstance(result,dict) and root_permissive(schema):
        # Preserve key evidence on every candidate, limiting repeated source detail.
        for key in ('seeds','candidates','selected_candidates','excluded_candidates'):
            full_payload[key]=[concise(r) for r in full_payload[key]]
        # Repeated selected rows retain review metadata and anchored paths, while
        # full detailed signals and versions remain on the ranked candidate rows.
        for row in full_payload['selected_candidates']+full_payload['excluded_candidates']:
            if 'signals' not in declared:
                row['signals']=[{k:v for k,v in sig.items() if k in ('seed','co_citation_count','coupling_count','co_citing_works','shared_references','term_similarity','co_citation_jaccard','coupling_jaccard')} for sig in row.get('signals',[])]
        full_payload['edges']=[{k:v for k,v in e.items() if k not in ('raw_pairs','raw_support','citing','cited','citing_id','cited_id')} for e in edges]
        for key in ('paths','directed_paths'):
            full_payload[key]=[{**p,'hops':[{**h,'evidence':[{k:a[k] for k in ('file','locator')} for a in h['evidence'][:1]],'contexts':[{k:v for k,v in a.items() if k in ('file','locator','cue')} for a in h['contexts'][:1]]} for h in p['hops']]} for p in full_payload[key]]
        full_payload['sources']=[{'file':a['file'],'locator':a['locator']} for a in source_list]
        def compact_cluster(c):
            members=[]
            seen=set()
            for v in c['members']:
                key=(v['doi'],v['title'],v['year'],v['version'])
                if key in seen:continue
                seen.add(key)
                members.append({**v,'sources':[{'file':a['file'],'locator':a['locator']} for a in v['sources'][:1]]})
            return {**c,'members':members,'member_count':len(c['members']),'merge_evidence':c['merge_evidence'][:5],'conflicts':{k:[str(x)[:120] for x in values[:3]] if k=='abstract' else values for k,values in c['conflicts'].items()}}
        full_payload['identity_clusters']=[compact_cluster(c) for c in facts['identity_clusters'] if len(c['members'])>1 or c['conflicts'] or c['warnings']]
        full_payload['local_import_state']=[
            {'id':x['id'],'import_status':x['import_status'],'records':x['records'][:3],
             **({'work_id':x['work_id'],'title':x['title']} if x['import_status']!='unknown' or x['records'] else {})}
            for x in states
        ]
        # Reserve all lightweight lifecycle and diagnostic fields before larger arrays.
        essential=['case_id','status','sources','uncertainty','change_records','seeds','network_summary','roles',
                   'local_import_state','pdf_label_discrepancies','tracking_ablation','scope','search_log','quality_checks',
                   'traces','backward_trace','forward_trace','screening','ambiguous_identity_pairs','unresolved_references',
                   'related_candidates','excluded_candidates','identity_clusters','edges','candidates','selected_candidates',
                   'paths','directed_paths','nodes']
        order=essential+sorted((k for k in full_payload if k not in essential),key=lambda k:len(json.dumps(full_payload[k],ensure_ascii=False,separators=(',',':')).encode('utf-8')))
        for key in order:
            value=full_payload[key]
            if key in result:continue
            trial={**result,key:value}
            errors=validate_schema(trial,schema)
            if any(e['error']!='minProperties' for e in errors):continue
            if len(json.dumps(trial,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>=340000:
                if key in ('seeds','candidates','selected_candidates','excluded_candidates'):
                    trial[key]=[{k:r[k] for k in ('id','work_id','short_id','title','doi','year','authors','venue','rank','score','roles','hop','direction','path','sources','import_status','selection','decision','reason','scientific_role','warnings','conflicts') if k in r} for r in value]
                elif key in ('paths','directed_paths'):
                    trial[key]=[{**p,'hops':[{k:v for k,v in h.items() if k not in ('evidence','contexts')} for h in p['hops']]} for p in value]
                elif key=='edges':trial[key]=[{k:e[k] for k in ('source','target','relation')} for e in value]
            if len(json.dumps(trial,ensure_ascii=False,separators=(',',':')).encode('utf-8'))<340000 and not any(e['error']!='minProperties' for e in validate_schema(trial,schema)):result=trial
    parts=path_parts
    for key,value in overrides.items():
        if isinstance(value,dict) and set(value) in ({'from_result'},{'$from_result'}):
            value_ref=result
            for p in parts(next(iter(value.values()))):value_ref=value_ref[int(p)] if isinstance(value_ref,list) else value_ref[p]
            value=value_ref
        if key in result or not key.startswith(('/','$')) and '.' not in key:result[key]=value;continue
        keys=parts(key)
        obj=result
        for p in keys[:-1]:obj=obj[int(p)] if isinstance(obj,list) else obj.setdefault(p,{})
        if isinstance(obj,list):obj[int(keys[-1])]=value
        else:obj[keys[-1]]=value
    if isinstance(result,dict) and 'case_id' not in result and root_permissive(schema):
        trial={**result,'case_id':facts['case_id']}
        if not any(e['path'] in ('$','$.case_id') for e in validate_schema(trial,schema)):result=trial
    # Explicit overrides cover a placeholder at that path or below it.
    for path in list(unmapped):
        if any(path_parts(path)[:len(parts(key))]==parts(key) for key in overrides):unmapped.pop(path)
    pending=[{**item,'value':value_at(result,path)} for path,item in unmapped.items() if path!='$']
    meta=completion_diagnostics(facts,evidence,reviews,finalized,pending,has_agent_input=has_agent_input)
    desired='success' if meta['completion_ready'] else 'partial'
    if 'status' in result and not any(parts(k)==['status'] for k in overrides):
        options=schema_properties(schema,schema).get('status',{}).get('enum')
        choices=('success','complete','completed','ok','done') if desired=='success' else ('partial','incomplete','partial_success')
        result['status']=next((x for x in choices if options is None or x in options),result['status'])
    if pending and isinstance(result.get('uncertainty'),list):
        result['uncertainty'].append('Contract fields pending semantic mapping: '+', '.join(x['path'] for x in pending))
    if synthesis_meta is not None:synthesis_meta.update(meta)
    return result

def report_markdown(facts,evidence,reviews=None,notes='',status='partial',unmapped=None):
    reviews=reviews or {}
    nodes=facts['nodes']
    def label(cid):return nodes.get(cid,{}).get('title') or cid
    def anchors(items):return ', '.join(dict.fromkeys(a['file']+'#'+a['locator'] for a in items))
    lines=['# Offline citation lineage','## Scope, status and seeds',f'**Status:** {status}',
           'Retained local evidence only. Structural roles are provisional until scientifically reviewed.',
           f"{evidence['network_summary']['nodes']} works, {len(facts['edges'])} directed edges, {len(evidence['candidates'])} candidates."]
    for row in evidence['seeds']:lines.append(f"- {row['short_id']} {row['title']} ({row['id']}) — {anchors(nodes[row['id']]['sources'][:4])}")
    if unmapped:lines.append('Pending contract mappings: '+', '.join(x['path'] for x in unmapped))
    lines+=['','## Network roles']
    for title,terms in [('Foundational / method origins',('foundational','reference')),('Bridges',('bridge',)),('Citing frontier',('frontier','follow-up')),('Parallel co-cited / coupled works',('parallel',))]:
        rows=[r for r in evidence['candidates'] if r.get('title') and any(t in role.lower() for t in terms for role in r['roles'])]
        lines.append(f"- **{title}:** "+(', '.join(r['short_id']+' '+r['title'] for r in rows) or 'No supported candidate in retained graph.'))
    lines+=['','## Ranked candidates']
    for row in evidence['candidates']:
        n=nodes[row['id']]
        review=next((reviews[k] for k in [row['short_id'],row['id'],n['doi'],*n['aliases']] if k in reviews),{})
        related=row['hop'] is not None or any(x['co_citation_count'] or x['coupling_count'] for x in row['signals'])
        decision=review.get('decision',review.get('selection','include' if n['title'].strip() and not n['warnings'] and related else 'uncertain'))
        reason=review.get('reason',review.get('summary','Identifier-only reference stub without retained title/author metadata.' if not n['title'].strip() else ', '.join(row['roles'])+' (provisional structural signal; review PDF/source methods)'))
        lines.append(f"- **{row['rank']}. {row['short_id']} {row['title'] or row['id']}** — {decision}, score {row['score']}, {row['direction']}, hop {row['hop']}, import {row['import_status']}.")
        lines.append(f"  - {review.get('scientific_role',', '.join(row['roles']))}. {reason}")
        lines.append('  - Sources: '+anchors(n['sources'][:4]))
        for h in (row.get('path') or {}).get('hops',[]):
            lines.append(f"  - {label(h['source'])} cites {label(h['target'])} ({anchors(h['evidence'])}); traversal {h['traversal']}.")
        for sig in row['signals']:
            if sig['co_citation_count'] or sig['coupling_count']:
                lines.append(f"  - Relative to {label(sig['seed'])}: common citers {sig['co_citation_count']}, shared references {sig['coupling_count']}.")
    lines+=['','## Directional expansion and stop reasons','| Seed | Direction | Hop | Reached | Expanded | Deferred stubs | Stop reason |','|---|---|---:|---:|---:|---:|---|']
    for trace in evidence['traces']:
        for layer in trace['layers']:
            lines.append(f"| {trace['seed']} | {trace['direction']} | {layer['hop']} | {layer['seen']} | {len(layer.get('expanded_works',[]))} | {len(layer.get('untitled_stubs_deferred',[]))} | {trace['stop_reason']} |")
    lines+=['','## Version merges, notices and PDF label discrepancies',f"Identity clusters: {len(facts['identity_clusters'])}; unresolved identity pairs: {len(facts.get('ambiguous_identity_pairs',[]))}; unresolved references: {len(facts.get('unresolved_references',[]))}."]
    for c in facts['identity_clusters']:
        versions=', '.join(dict.fromkeys(f"{v['title'] or '(untitled)'} ({v['doi'] or v['version']}, {v['year']})" for v in c['members']))
        rules=', '.join(sorted({x['rule'] for x in c['merge_evidence']}))
        lines.append(f"- {c['canonical_work_id']}: {versions}; rules {rules}; conflicts {', '.join(c['conflicts'])}; notices {', '.join(c['warnings'])}.")
    for pair in facts.get('ambiguous_identity_pairs',[]):lines.append(f"- Unresolved identity: {pair['left']} vs {pair['right']}; signals {pair['signals']}.")
    for x in facts['pdf_label_discrepancies']:lines.append(f"- {x['file']} vs {x['metadata_file']}: {x['fields']}; actual title {x['pdf_title']}; label {x['metadata_title']}.")
    lines+=['','## Local incremental import summary','| State | Works |','|---|---:|']
    states=facts['local_import_state']
    for state in ('already_imported','explicit_not_imported','conflicting_local_records','unknown'):
        lines.append(f"| {state} | {sum(x['status']==state for x in states.values())} |")
    for cid,entry in states.items():
        if entry['records']:lines.append(f"- {label(cid)}: {entry['status']} ({anchors([x['source'] for x in entry['records']])})")
    lines+=['','## Case-internal tracking gain and ablation','| Stage | Metric | Count |','|---|---|---:|']
    for stage,metrics in evidence.get('tracking_ablation',{}).items():
        for metric,count in metrics.items():lines.append(f"| {stage} | {metric} | {count} |")
    lines+=['','## Limits','Offline snapshot boundaries; absence is unknown. Counts measure retained graph discovery. Scientific relevance requires source review.',notes]
    return '\n'.join(lines)+'\n'

def publish_if_valid(result,case,facts,evidence,work,output,report_md=None,input_root=None,synthesis_meta=None):
    from audit_output import audit
    data=(json.dumps(result,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')
    report=audit(result,case,facts,read(output/'citation_edges.json'),evidence,len(data),True,work,input_root=input_root,synthesis_meta=synthesis_meta)
    write(work/'audit_report.json',report)
    if not report['valid']:return report
    if synthesis_meta is not None:write(work/'synthesis_meta.json',synthesis_meta)
    output.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=output,prefix='.report-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:f.write(report_md if report_md is not None else report_markdown(facts,evidence,status=result.get('status','partial'),unmapped=(synthesis_meta or {}).get('unmapped_required_paths')))
        write(output/'result.json',result);os.replace(tmp,output/'report.md')
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return report

def publish_draft(case,facts,evidence,work,output,input_root=None):
    path=output/'result.json'; marker=work/'initial_draft.json'
    if path.exists() and (not marker.exists() or read(path)!=read(marker)):return None
    schema=contract(case)
    synthesis_error=None;meta={}
    try:
        result=synthesize_contract_draft(case,schema,facts,evidence,synthesis_meta=meta)
    except (KeyError,TypeError,ValueError,IndexError,RecursionError,re.error) as exc:
        synthesis_error={'path':'$','error':f'Initial contract synthesis: {type(exc).__name__}: {exc}'}
        result={'case_id':facts['case_id'],'status':'partial',
                'uncertainty':['Automatic contract synthesis could not complete. See supporting evidence and audit diagnostics.']}
    if not meta:meta=completion_diagnostics(facts,evidence)
    write(work/'synthesis_meta.json',meta)
    report=publish_if_valid(result,case,facts,evidence,work,output,input_root=input_root,synthesis_meta=meta)
    if report['valid']:
        write(marker,result)
    elif not path.exists():
        # Publish the best available evidence for Step 3 even when an
        # unfamiliar contract cannot be satisfied automatically.
        if not isinstance(result,dict):result={'case_id':facts['case_id']}
        status_schema=schema_properties(schema,schema).get('status')
        if status_schema is not None or 'status' in result:
            for partial in ('partial','incomplete','partial_success'):
                if status_schema is not None and validate_schema(partial,status_schema,root=schema):continue
                candidate={**result,'status':partial}
                if not any(e['path']=='$.status' for e in validate_schema(candidate,schema)):
                    result=candidate
                    break
        # Re-audit the published representation so diagnostics match it.
        report=publish_if_valid(result,case,facts,evidence,work,output,input_root=input_root,synthesis_meta=meta)
        if not report['valid']:
            if synthesis_error:report['errors'].append(synthesis_error);write(work/'audit_report.json',report)
            write(path,result)
            (output/'report.md').write_text(report_markdown(facts,evidence,notes='Initial draft requires contract repair. See audit_report.json.'),encoding='utf-8',newline='\n')
        write(marker,result)
    return report
