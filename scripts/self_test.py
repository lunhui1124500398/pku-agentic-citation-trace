"""Synthetic-only end-to-end regression, no official case data."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import copy, time, hashlib
from contract_tools import write, read, contract, validate_schema
from extract_fact_pack import Loader, extract
from run_citation_engine import run, seed_ids
from audit_output import audit

def synthetic_pdf(path,pages):
    def literal(s):return s.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",b"",b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",f"<< /Title ({literal(pages[0].splitlines()[0])}) >>".encode("ascii")]
    children=[]
    for page in pages:
        page_id=len(objects)+1;children.append(f"{page_id} 0 R")
        stream="BT /F1 11 Tf 48 740 Td 14 TL "+ " T* ".join(f"({literal(line)}) Tj" for line in page.splitlines())+" ET"
        data=stream.encode("ascii")
        objects.extend([f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {page_id+1} 0 R >>".encode(),b"<< /Length "+str(len(data)).encode()+b" >>\nstream\n"+data+b"\nendstream"])
    objects[1]=f"<< /Type /Pages /Kids [{' '.join(children)}] /Count {len(children)} >>".encode()
    buf=b"%PDF-1.4\n";offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(buf));buf+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    xref=len(buf);buf+=f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    buf+=b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets[1:])
    buf+=f"trailer\n<< /Size {len(offsets)} /Root 1 0 R /Info 4 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(buf)

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);inp=root/"input";work=root/"work";out=root/"output";inp.mkdir()
        def paper(key,title,year,authors=("Ada Sample","Bo Example"),**extra):
            return {"id":key,"title":title,"year":year,"authors":list(authors),**extra}
        nodes=[
          paper("seed","Synthetic lattice calibration method",2022,doi="10.99999/example.seed",type="journal-article"),
          paper("pre","Synthetic lattice calibration method: a preliminary report",2021,doi="10.99999/example.pre",type="posted-content"),
          paper("method","Synthetic lattice calibration reference",2018,authors=("Bo Example",)),
          paper("classic","Synthetic lattice calibration fundamentals",2014,authors=("Ada Sample",)),
          paper("forward","Synthetic lattice calibration extension",2024),
          paper("parallel","Synthetic lattice calibration alternatives",2023),
          paper("collision","Synthetic lattice calibration method",2022,authors=("Different Person",),doi="10.99999/example.other"),
          paper("notice","Retraction: Synthetic lattice calibration method",2025,doi="10.99999/example.notice"),
          paper("ambiguous","Unrelated synthetic material",2019)]
        edges=[{"source":s,"target":t,"relation":"cites"} for s,t in [("seed","method"),("method","classic"),("forward","seed"),("forward","parallel"),("parallel","method"),("notice","seed")]]
        edges.append({"source":"seed","target":"ambiguous"})
        write(inp/"reference_graph.json",{"nodes":nodes,"edges":edges})
        write(inp/"directed_map.json",{"reference_graph":{"adjacency":{"classic":["map-target"]}}})
        write(inp/"incoming_map.json",{"cited_by_map":{"seed":["map-citer"]}})
        write(inp/"unlabeled.json",{"adjacency":{"seed":["ambiguous-map"]}})
        write(inp/"semantic.json",{"id":"seed","references":[{"citedPaper":{"id":"method"}}],"citations":[{"citingPaper":{"id":"forward"}}]})
        write(inp/"openalex.json",{"id":"seed","referenced_works":["method"],"citations":[{"id":"oa-citer","title":"Synthetic citation extension"}]})
        write(inp/"related.json",{"id":"seed","citations":[{"id":"unknown-direction"}]})
        write(inp/"explicit_wrappers.json",{"id":"seed","citations":[{"citedPaper":{"id":"method"}},{"citingPaper":{"id":"forward"}}]})
        write(inp/"local_state.json",{"records":[{"id":"method","title":nodes[2]["title"],"import_status":"already_imported"}],"local_import_state":{"parallel":"not_imported"}})
        write(inp/"crossref.json",{"message":{"DOI":"10.99999/example.seed","title":[nodes[0]["title"]],"type":"journal-article","reference":[{"article-title":"Synthetic lattice calibration reference","id":"method"}]}})
        write(inp/"epmc_refs.json",{"request":{"id":"1001","source":"MED"},"referenceList":{"reference":[{"id":"1002","source":"MED","title":"Offline fixture reference item"}]}})
        write(inp/"epmc_citations.json",{"request":{"id":"1001","source":"MED"},"citationList":{"citation":[{"id":"1003","source":"MED","title":"Offline fixture citing item"}]}})
        (inp/"edges.csv").write_text("citing,cited,relation\ncsv-citing,csv-cited,cites\n",encoding="utf-8")
        (inp/"edges.xml").write_text("<root><edge><citing>xml-citing</citing><cited>xml-cited</cited></edge></root>",encoding="utf-8")
        (inp/"jats.xml").write_text('<article><front><article-meta><article-id pub-id-type="doi">10.99999/example.seed</article-id></article-meta></front><back><ref-list><ref><element-citation><article-title>Synthetic XML-only reference</article-title><pub-id pub-id-type="doi">10.99999/example.xml-ref</pub-id></element-citation></ref></ref-list></back></article>',encoding="utf-8")
        (inp/"records.bib").write_text('@article{bib-source, title={Synthetic bibliographic item}, year={2020}, author={Bo Example}}\n',encoding="utf-8")
        (inp/"records.ris").write_text("TY  - JOUR\nID  - ris-source\nTI  - Synthetic RIS record\nER  - \n",encoding="utf-8")
        (inp/"table.md").write_text("| citing | cited | relation |\n|---|---|---|\n| md-citing | md-cited | cites |\n",encoding="utf-8")
        # All version/identifier strings in this test are synthetic fixtures.
        case={"case_id":"synthetic-example-only","query":{"seed":{"doi":"10.99999/example.seed"}},
              "output_contract":{"json_schema":{"type":"object","additionalProperties":False,
                  "required":["case_id","status","lineage_summary","method_genealogy","import_audit","sources","uncertainty","change_records"],
                  "properties":{"case_id":{"type":"string"},"status":{"enum":["success","partial"]},
                    "lineage_summary":{"type":"object","additionalProperties":False,"required":["summary","edge"],"properties":{"summary":{"type":"string"},"edge":{"$ref":"#/$defs/edge"}}},
                    "method_genealogy":{"type":"array","items":{"type":"object"},"uniqueItems":True},
                    "import_audit":{"type":"object","additionalProperties":False,"required":["work_id","import_status"],"properties":{"work_id":{"type":"string"},"import_status":{"enum":["already_imported","unknown"]}}},
                    "sources":{"type":"array","items":{"type":"object"}},"uncertainty":{"type":"array","items":{"type":"string"}},"change_records":{"type":"array"}},
                  "$defs":{"edge":{"type":"object","required":["source","target","relation"],"additionalProperties":False,
                                     "properties":{"source":{"type":"string"},"target":{"type":"string"},"relation":{"const":"cites"}}}}}}}
        write(inp/"case.json",case)
        (inp/"task.md").write_text("Seed: 10.99999/example.seed\nOther reference: 10.99999/example.notice",encoding="utf-8")
        page1="Synthetic lattice calibration method\nAda Sample, Bo Example\n2022\n10.99999/example.seed\nAbstract: An explicitly synthetic experiment.\nIntroduction\nWe compare Example et al. (2018) and related methods [1,2].\n"
        refs="References and Notes\n[1] Example, B. (2018). Synthetic lattice calibration reference.\n[2] Example, B. (2018). Synthetic lattice calibration reference."
        ay="2. Works Cited\nExample, B. (2018). Synthetic lattice calibration reference."
        # Exercise page parser irrespective of optional PDF tools.
        loader=Loader(inp,work=work);loader.load()
        loader.pdf_pages("numbered.pdf",[page1,refs])
        loader.pdf_pages("author_year.pdf",[page1,ay])
        for d in loader.pdf_digest:
            assert d["abstract"] and loader.nodes[d["owner"]]["abstract"]==d["abstract"]
            assert (work/d["text_file"]).exists() and "text" not in d
        assert any(e.get("context") and "[1,2]" in e["context"]["excerpt"] for e in loader.edges)
        assert any(e.get("context") and "Example et al. (2018)" in e["context"]["excerpt"] for e in loader.edges)
        write(inp/"wrong_label.json",{"id":"label","title":"Erroneous solar battery storage label","year":1999,"abstract":"wrong unrelated topic","pdf_file":"wrong_label.pdf"})
        synthetic_pdf(inp/"wrong_label.pdf",[page1,ay])
        fixture_pages={"wrong_label.pdf":[page1,ay]}
        # Nine ~40 KB PDFs. Real extraction may be unavailable: the independent
        # page-parser tests above still exercise abstract and citations.
        filler="Synthetic stress sentence with repeated calibration tokens. "*14
        for i in range(8):
            pages=[f"Unique synthetic calibration paper {i}\nAda Sample\n2023\nAbstract: Synthetic stress abstract {i}.\nIntroduction\n"+ "\n".join([filler[:80]]*30)]
            pages.extend("\n".join([filler[:80]]*42) for _ in range(12))
            synthetic_pdf(inp/f"stress_{i}.pdf",pages)
            fixture_pages[f"stress_{i}.pdf"]=pages
        facts=extract(inp/"case.json",inp/"task.md",inp,work,out)
        assert read(out/"result.json")["status"]=="partial"
        assert len(facts["pdf_digest"])==9 and facts["pdf_label_discrepancies"]
        real_pdf=next(d for d in facts["pdf_digest"] if d["file"]=="wrong_label.pdf")
        if real_pdf["method"]!="pdf-info":
            assert real_pdf["abstract"] and facts["nodes"][real_pdf["owner"]]["abstract"]
            assert any(a["file"]=="wrong_label.pdf" for e in facts["edges"] for a in e["contexts"])
        else:assert facts["advisory_notes"]
        # Independently exercise the full extraction/serialization pipeline with
        # the exact large page fixtures even on hosts without optional readers.
        from unittest.mock import patch
        def fixture_pdf(loader,path,file):
            pages=fixture_pages[path.name]
            loader.pdf_pages(file,pages,"synthetic-page-fixture")
            for item in loader.files:
                if item["file"]==file:item["page_count"]=len(pages)
        with patch.object(Loader,"pdf",fixture_pdf):
            facts=extract(inp/"case.json",inp/"task.md",inp,work,out)
        evidence=run(work,out)
        assert all(d["abstract"] for d in facts["pdf_digest"])
        assert sum((work/d["text_file"]).stat().st_size for d in facts["pdf_digest"])>300000
        assert len(facts["pdf_digest"])==9
        assert facts["pdf_label_discrepancies"],facts["pdf_digest"]
        assert "Label vs PDF Discrepancies" in (work/"fact_pack.md").read_text(encoding="utf-8")
        for digest in facts["pdf_digest"]:
            if digest["abstract"]:assert facts["nodes"][digest["owner"]]["abstract"]
        identities={alias:n["id"] for n in facts["nodes"].values() for alias in n["aliases"]}
        edges={(e["source"],e["target"]) for e in facts["edges"]}
        for fr,to in [("1001","1002"),("1003","1001"),("csv-citing","csv-cited"),("xml-citing","xml-cited"),("classic","map-target"),("map-citer","seed"),("oa-citer","seed"),("forward","seed"),("md-citing","md-cited"),("seed","10.99999/example.xml-ref")]:
            assert (identities[fr],identities[to]) in edges,(fr,to)
        assert "bib-source" in identities and "ris-source" in identities
        assert identities["seed"]==identities["10.99999/example.pre"]!=identities["collision"]
        assert facts["nodes"][identities["notice"]]["warnings"]
        assert (identities["seed"],identities["ambiguous-map"]) not in edges
        assert (identities["seed"],identities["unknown-direction"]) not in edges
        assert facts["ambiguous_edges"]
        by={c["id"]:c for c in evidence["candidates"]}
        assert by[identities["classic"]]["hop"]==2
        assert by[identities["parallel"]]["signals"][0]["co_citation_count"]==1
        assert by[identities["parallel"]]["signals"][0]["coupling_count"]==1
        assert by[identities["method"]]["import_status"]=="already_imported"
        assert by[identities["classic"]]["import_status"]=="unknown"
        assert by[identities["parallel"]]["import_status"]=="explicit_not_imported"
        assert (identities["method"],identities["seed"]) not in edges
        assert len(evidence["seeds"])==1 and evidence["seeds"][0]["short_id"]=="S1"
        assert seed_ids(facts,{},{},"Other reference 10.99999/example.seed")[0]==[]
        assert seed_ids(facts,{},{},"Seed: 10.99999/example.seed; compare 10.99999/example.notice")[0]==[identities["seed"]]
        assert (work/"facts.json").stat().st_size<150000
        assert (work/"citation_evidence.json").stat().st_size<150000
        for filename in ("fact_pack.md","citation_brief.md"):assert (work/filename).stat().st_size<=8192
        for filename in (work/"facts.json",work/"citation_evidence.json",out/"citation_edges.json"):
            content=filename.read_text(encoding="utf-8")
            assert "[page:" not in content and filler[:60]*3 not in content
            assert len(content)<150000
        # Simulate agent writing an exact contract with custom structured fields.
        source=identities["seed"];target=identities["method"]
        chosen=next(e for e in facts["edges"] if (e["source"],e["target"])==(source,target))
        path=next(p for p in evidence["paths"] if p["target"]==identities["classic"])
        result={"case_id":facts["case_id"],"status":"success",
            "lineage_summary":{"summary":"Synthetic method is a reference; PDF label discrepancy flagged.","edge":{k:chosen[k] for k in ("source","target","relation")}},
            "method_genealogy":[path],"import_audit":{"work_id":target,"import_status":"already_imported"},
            "sources":chosen["evidence"],"uncertainty":["Retained graph only; metadata mismatch."],"change_records":[]}
        assert validate_schema(result,contract(case))==[]
        builder=work/"build_result.py"
        builder.write_text(r'''import json
from pathlib import Path
w=Path(__file__).parent
o=w.parent/"output"
f=json.loads((w/"facts.json").read_text(encoding="utf-8"))
t=json.loads((w/"citation_evidence.json").read_text(encoding="utf-8"))
ids={a:n["id"] for n in f["nodes"].values() for a in n["aliases"]}
source=t["seeds"][0]["id"]
target=ids["method"]
edge=next(e for e in f["edges"] if (e["source"],e["target"])==(source,target))
path=next(p for p in t["paths"] if p["target"]==ids["classic"])
result={"case_id":f["case_id"],"status":"success",
 "lineage_summary":{"summary":"Synthetic method is a reference; PDF label discrepancy flagged.","edge":{k:edge[k] for k in ("source","target","relation")}},
 "method_genealogy":[path],"import_audit":{"work_id":target,"import_status":"already_imported"},
 "sources":edge["evidence"],"uncertainty":["Retained graph only; metadata mismatch."],"change_records":[]}
(o/"result.json").write_text(json.dumps(result,ensure_ascii=False)+"\n",encoding="utf-8")
(o/"report.md").write_text("Synthetic test only.",encoding="utf-8")
''',encoding="utf-8")
        subprocess.run([sys.executable,"-I","-X","utf8",str(builder)],check=True)
        assert read(out/"result.json")==result
        result_bytes=(out/"result.json").stat().st_size
        assert result_bytes<100000
        script=Path(__file__).with_name("audit_output.py")
        def invoke(expected):
            before=(out/"result.json").read_bytes()
            start=time.perf_counter()
            proc=subprocess.run([sys.executable,"-I","-X","utf8",str(script),"--case",str(inp/"case.json"),"--work",str(work),"--output",str(out)],capture_output=True,text=True,encoding="utf-8")
            elapsed=time.perf_counter()-start
            assert proc.returncode==expected,proc.stdout+proc.stderr
            assert (out/"result.json").read_bytes()==before
            assert read(work/"audit_report.json")["valid"]==(expected==0)
            return elapsed
        duration=invoke(0)
        assert duration<1,duration
        internal_audit=read(work/"audit_report.json")["seconds"]
        assert internal_audit<0.5
        # Verify no rerun overwrites a direct synthesis.
        before=(out/"result.json").read_bytes()
        run(work,out)
        assert (out/"result.json").read_bytes()==before
        def reject(mutator):
            bad=copy.deepcopy(result);mutator(bad);write(out/"result.json",bad);invoke(1)
        def reverse(b):
            e=b["lineage_summary"]["edge"];e["source"],e["target"]=e["target"],e["source"]
        reject(reverse)
        reject(lambda b:b["method_genealogy"][0]["hops"][1].update({"from":source}))
        reject(lambda b:b["method_genealogy"][0]["hops"][0].update({"traversal":"reverse_edge"}))
        reject(lambda b:b["lineage_summary"].update(summary="Invented DOI 10.99999/fabricated"))
        reject(lambda b:b["sources"].append({"file":"missing.pdf","locator":"page:1"}))
        reject(lambda b:b["sources"].append({"file":"wrong_label.pdf","locator":"page:0"}))
        reject(lambda b:b["sources"].append({"file":"wrong_label.pdf","locator":"page:100"}))
        reject(lambda b:b.pop("import_audit"))
        reject(lambda b:b["lineage_summary"].update(summary="A"*501000))
        reject(lambda b:b["lineage_summary"].update(summary="B"*40000))
        reject(lambda b:b["lineage_summary"].update(summary="\n".join(fixture_pages["wrong_label.pdf"])))
        reject(lambda b:b["uncertainty"].append("PMID: 99999999"))
        reject(lambda b:b["uncertainty"].append("The work has zero global citations"))
        reject(lambda b:b["import_audit"].update({"work_id":identities["classic"],"import_status":"new"}))
        # Reference, combinator and scalar assertions.
        assert audit({**result,"uncertainty":["Missing snapshot does not imply zero global citations."]},case,facts,facts["edges"],evidence)["valid"]
        assert validate_schema(3,{"allOf":[{"type":"integer"},{"minimum":4}]})
        assert not validate_schema("a",{"oneOf":[{"const":"a"},{"const":"b"}]})
        assert validate_schema([1,1],{"type":"array","uniqueItems":True})
        assert validate_schema({"extra":1},{"type":"object","additionalProperties":False})
        print(json.dumps({"self_test":"passed","synthetic_only":True,"pdfs":len(facts["pdf_digest"]),"facts_bytes":(work/"facts.json").stat().st_size,"evidence_bytes":(work/"citation_evidence.json").stat().st_size,"result_bytes":result_bytes,"audit_seconds":internal_audit,"audit_wall_seconds":round(duration,6)}))

if __name__=="__main__":main()
