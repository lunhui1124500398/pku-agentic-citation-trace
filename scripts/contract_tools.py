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
        if isinstance(c,dict) and any(k in c for k in ("properties","type","$ref","allOf","anyOf","oneOf")):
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
    if isinstance(value,dict):
        if len(value)<schema.get("minProperties",0) or len(value)>schema.get("maxProperties",float("inf")):errors.append(path+": property count bounds")
        props = schema.get("properties",{})
        for k in schema.get("required",[]):
            if k not in value: errors.append(property_path(path,k)+": required")
        for k,v in value.items():
            if k in props: errors.extend(validate(v,props[k],property_path(path,k),root))
            elif schema.get("additionalProperties") is False: errors.append(property_path(path,k)+": unexpected")
            elif isinstance(schema.get("additionalProperties"),dict): errors.extend(validate(v,schema["additionalProperties"],property_path(path,k),root))
    if isinstance(value,list):
        for i,v in enumerate(value): errors.extend(validate(v,schema.get("items",{}),f"{path}[{i}]",root))
        if len(value)<schema.get("minItems",0): errors.append(path+": minItems")
        if len(value)>schema.get("maxItems",float("inf")): errors.append(path+": maxItems")
        if schema.get("uniqueItems") and any(equal_json(x,y) for i,x in enumerate(value) for y in value[:i]): errors.append(path+": uniqueItems")
    if isinstance(value,str):
        if len(value)<schema.get("minLength",0): errors.append(path+": minLength")
        if len(value)>schema.get("maxLength",float("inf")): errors.append(path+": maxLength")
        if "pattern" in schema and not re.search(schema["pattern"],value): errors.append(path+": pattern")
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        if value<schema.get("minimum",float("-inf")) or value>schema.get("maximum",float("inf")) or value<=schema.get("exclusiveMinimum",float("-inf")) or value>=schema.get("exclusiveMaximum",float("inf")): errors.append(path+": numeric bounds")
    return errors


def validate_schema(value, schema):
    return [{"path": e.rsplit(": ",1)[0], "error": e.rsplit(": ",1)[1]} for e in validate(value,schema)]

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
            target=root
            for part in s["$ref"][2:].split("/"): target=target[part.replace("~1","/").replace("~0","~")]
            return build(target,key)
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
