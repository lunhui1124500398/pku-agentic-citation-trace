"""Case I/O, contract adaptation and a dependency-free JSON Schema subset."""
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
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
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
        for k in ("json_schema", "schema", "result_schema", "result.json","result_json"):
            if isinstance(c.get(k), dict):
                c = c[k]
                break
        if "properties" in c or c.get("type") == "object":
            return c
        fields = c.get("required_fields", c.get("fields", c.get("required", c)))
    else:
        fields = c
    if isinstance(fields, list):
        return {"type":"object", "required":[str(x if isinstance(x,str) else x.get("name",x.get("field",""))) for x in fields if isinstance(x,(str,dict))], "properties": {
            str(x if isinstance(x,str) else x.get("name", x.get("field",""))):
            ({} if isinstance(x,str) else x.get("schema", {k:v for k,v in x.items() if k in ("type","items","properties","description","required")}))
            for x in fields if isinstance(x,(str,dict))}}
    if isinstance(fields,dict):
        return {"type":"object","properties":{k:(v if isinstance(v,dict) else {"type":v} if v in ("object","array","string","number","integer","boolean","null") else {"description":str(v)}) for k,v in fields.items()}}
    return {"type":"object","properties":{}}

TYPES = {"object":dict,"array":list,"string":str,"number":(int,float),"integer":int,"boolean":bool,"null":type(None)}

def validate(value, schema, path="$", root=None):
    """Validate common JSON Schema keywords; report unsupported assertions separately."""
    root = schema if root is None else root
    if not isinstance(schema,dict):
        return [] if schema is not False else [path+": forbidden"]
    if "$ref" in schema:
        ref = schema["$ref"]
        try:
            target = root
            for p in ref[2:].split("/"):
                target = target[p.replace("~1","/").replace("~0","~")]
            return validate(value,target,path,root)
        except (KeyError,TypeError):
            return [path+": unresolved schema reference"]
    errors = []
    typ = schema.get("type")
    if typ:
        kinds = typ if isinstance(typ,list) else [typ]
        if not any(isinstance(value,TYPES.get(t,object)) and not (t in ("integer","number") and isinstance(value,bool)) for t in kinds):
            return [path+": expected "+str(typ)]
    if "enum" in schema and value not in schema["enum"]: errors.append(path+": enum")
    if "const" in schema and value != schema["const"]: errors.append(path+": const")
    for key in ("allOf","anyOf","oneOf"):
        if key in schema:
            checks = [validate(value,s,path,root) for s in schema[key]]
            if key=="allOf": errors.extend(e for c in checks for e in c)
            elif (sum(not c for c in checks)<1 if key=="anyOf" else sum(not c for c in checks)!=1): errors.append(path+": "+key)
    if isinstance(value,dict):
        props = schema.get("properties",{})
        for k in schema.get("required",[]):
            if k not in value: errors.append(path+"."+k+": required")
        for k,v in value.items():
            if k in props: errors.extend(validate(v,props[k],path+"."+k,root))
            elif schema.get("additionalProperties") is False: errors.append(path+"."+k+": unexpected")
            elif isinstance(schema.get("additionalProperties"),dict): errors.extend(validate(v,schema["additionalProperties"],path+"."+k,root))
    if isinstance(value,list):
        for i,v in enumerate(value): errors.extend(validate(v,schema.get("items",{}),f"{path}[{i}]",root))
        if len(value)<schema.get("minItems",0): errors.append(path+": minItems")
        if len(value)>schema.get("maxItems",float("inf")): errors.append(path+": maxItems")
        if schema.get("uniqueItems") and len({json.dumps(v,sort_keys=True) for v in value})!=len(value): errors.append(path+": uniqueItems")
    if isinstance(value,str):
        if len(value)<schema.get("minLength",0): errors.append(path+": minLength")
        if len(value)>schema.get("maxLength",float("inf")): errors.append(path+": maxLength")
        if "pattern" in schema and not re.search(schema["pattern"],value): errors.append(path+": pattern")
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        if value<schema.get("minimum",float("-inf")) or value>schema.get("maximum",float("inf")): errors.append(path+": numeric bounds")
    return errors

ALIASES=(
 ("seeds","seed_papers","seed_works","seed_records","seed_paper","seed_work","seed_identity","seed"),
 ("candidates","candidate_papers","discovered_papers","related_papers","recommended_papers","ranked_candidates","literature"),
 ("edges","citation_edges","citation_links","reference_edges","graph_edges"),
 ("paths","evidence_paths","citation_paths","provenance_paths"),
 ("identity_clusters","clusters","dedup_clusters","merged_works","version_clusters"),
 ("roles","network_roles","node_roles"),
 ("network_summary","graph_summary"),
 ("local_import_state","incremental_state","import_state","import_summary"),
 ("change_records","changes","delta_records"),
 ("sources","evidence_sources","provenance"),
 ("uncertainty","limitations","warnings","gaps"),
)
def alias_lookup(value):
    lookup={norm(k):v for k,v in value.items()}
    for group in ALIASES:
        found=next((lookup[norm(k)] for k in group if norm(k) in lookup),None)
        if found is not None:
            for k in group:lookup.setdefault(norm(k),found)
    return lookup
def status_value(value,schema):
    groups=(("success","complete","completed","ok","done"),("partial","incomplete","partial_success"))
    for group in groups:
        if value in group:
            allowed=schema.get("enum")
            if allowed is None and "const" in schema:allowed=[schema["const"]]
            if allowed is None:return group[0]
            if value in allowed:return value
            return next((x for x in allowed if x in group),value)
    return value

def project(value, schema, root=None):
    root = schema if root is None else root
    if "$ref" in schema:
        try:
            target=root
            for p in schema["$ref"][2:].split("/"): target=target[p.replace("~1","/").replace("~0","~")]
            return project(value,target,root)
        except (KeyError,TypeError): return value
    t=schema.get("type")
    if isinstance(value,str) and schema.get("enum") and all(isinstance(x,str) and x in ("success","complete","completed","ok","done","partial","incomplete","partial_success") for x in schema["enum"]):
        value=status_value(value,schema)
    if value is None:return None
    if t=="object" or "properties" in schema:
        if isinstance(value,list) and len(value)==1 and isinstance(value[0],dict):value=value[0]
        if not isinstance(value,dict): value={}
        lookup=alias_lookup(value)
        # Common nested contract aliases; all values originate in this record.
        for target,source in {"work_id":"canonical_work_id","canonical_id":"canonical_work_id","paper_id":"id","publication_year":"year","author_list":"authors","citation_path":"path","relevance_score":"score","ranking":"rank","reason":"relevance_reason","citation_source":"source","citing_id":"source","cited_id":"target","citing_work_id":"source","cited_work_id":"target","source_file":"file","anchor":"locator","source_locator":"locator"}.items():
            if source in value:lookup.setdefault(norm(target),value[source])
        out={}
        for k,sub in schema.get("properties",{}).items():
            v=value.get(k,lookup.get(norm(k)))
            if v is None:
                if k not in value and norm(k) not in lookup:continue
                types=sub.get("type")
                if k not in schema.get("required",[]) and types and types!="null" and not (isinstance(types,list) and "null" in types):continue
            if norm(k)=="status" and isinstance(v,str):v=status_value(v,sub)
            out[k]=project(v,sub,root)
        if schema.get("additionalProperties",True) is not False:
            out={**{k:v for k,v in value.items() if k not in schema.get("properties",{})},**out}
        return out
    if t=="array":
        if not isinstance(value,list): value=[value]
        return [project(v,schema.get("items",{}),root) for v in value]
    if t=="string" and not isinstance(value,str): return json.dumps(value,ensure_ascii=False)
    return value

def adapt(result, case, aliases=None):
    schema=contract(case)
    props=schema.get("properties",{})
    lookup=alias_lookup({**(aliases or {}),**result})
    out=dict(result) if schema.get("additionalProperties") is not False else {}
    missing=[]
    for k in sorted(set(props)|set(schema.get("required",[]))):
        if k not in result and norm(k) not in lookup:
            if k in schema.get("required",[]):missing.append(k)
            continue
        v=result.get(k,lookup.get(norm(k)))
        if v is None and k not in schema.get("required",[]) and props.get(k,{}).get("type") not in (None,"null") and not (isinstance(props.get(k,{}).get("type"),list) and "null" in props[k]["type"]):
            out.pop(k,None);continue
        if norm(k)=="status" and isinstance(v,str):v=status_value(v,props.get(k,{}))
        out[k]=project(v,props.get(k,{}),schema)
    return out, missing
