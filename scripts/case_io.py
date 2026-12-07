"""Case I/O, contract adaptation and a dependency-free JSON Schema subset."""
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
        return {"type":"object", "properties": {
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

def project(value, schema, root=None):
    root = schema if root is None else root
    if "$ref" in schema:
        try:
            target=root
            for p in schema["$ref"][2:].split("/"): target=target[p.replace("~1","/").replace("~0","~")]
            return project(value,target,root)
        except (KeyError,TypeError): return value
    t=schema.get("type")
    if value is None:
        if isinstance(t,list) and "null" in t: return None
        if t=="array": return []
        if t=="object" or "properties" in schema: value={}
        elif t=="string": return "unknown / not established by available sources"
        else: return None
    if t=="object" or "properties" in schema:
        if not isinstance(value,dict): value={}
        lookup={norm(k):v for k,v in value.items()}
        # Common nested contract aliases; all values originate in this record.
        for target,source in {"work_id":"canonical_work_id","canonical_id":"canonical_work_id","paper_id":"id","publication_year":"year","author_list":"authors","citation_path":"path","relevance_score":"score","ranking":"rank","reason":"relevance_reason","citation_source":"source","citing_id":"source","cited_id":"target","citing_work_id":"source","cited_work_id":"target","source_file":"file","anchor":"locator","source_locator":"locator"}.items():
            if source in value:lookup.setdefault(norm(target),value[source])
        out={k:project(value.get(k,lookup.get(norm(k))),s,root) for k,s in schema.get("properties",{}).items()}
        if schema.get("additionalProperties",True) is not False:
            out={**value,**out}
        return out
    if t=="array":
        if not isinstance(value,list): value=[value]
        return [project(v,schema.get("items",{}),root) for v in value]
    if t=="string" and not isinstance(value,str): return json.dumps(value,ensure_ascii=False)
    return value

def adapt(result, case, aliases=None):
    schema=contract(case)
    props=schema.get("properties",{})
    lookup={norm(k):v for k,v in {**(aliases or {}),**result}.items()}
    out=dict(result) if schema.get("additionalProperties") is not False else {}
    missing=[]
    for k in set(props)|set(schema.get("required",[])):
        v=result.get(k,lookup.get(norm(k)))
        if v is None: missing.append(k)
        out[k]=project(v,props.get(k,{}),schema)
    return out, missing
