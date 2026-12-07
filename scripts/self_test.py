"""Synthetic-only end-to-end regression, no official case data."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from case_io import write,read,adapt,validate
from validate_result import check
from citation_pipeline import settings,scan
from graph_loader import Loader
from entity_resolver import resolve
from graph_analyzer import seed_ids

def synthetic_pdf(path,pages):
    def literal(s):return s.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",b"",b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",b"<< /Title (Synthetic lattice calibration method) >>"]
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
def pdf_regression(inp,work):
    pages=["Synthetic lattice calibration\nmethod\n10.99999/example.seed\nAbstract: An explicitly synthetic experiment.\nIntroduction\nWe compare the approaches (Example et al., 2018).\nA second approach is evaluated by Sample and Person (2014).\nThe numerical methods are cited [1,2] and [1-3].",
           "Methods\nThe calibration uses synthetic observations.\nReferences and Notes [1] Example, B. (2018). Synthetic lattice calibration reference.\n[2] Sample, A. (2014). Synthetic lattice calibration fundamentals.\n[3] Other, A. (2020). An unrelated reference.\nExample, B. (2018). Synthetic lattice calibration reference."]
    # Separate author-year bibliography exercises unnumbered segmentation.
    ay=[pages[0],"2. Works Cited Example, B. (2018). Synthetic lattice calibration reference.\nSample, A. (2014). Synthetic lattice calibration fundamentals."]
    loader=Loader(inp);loader.load()
    loader.pdf_pages("synthetic_author_year.pdf",ay)
    contexts=[e.get("context") for e in loader.edges if e["evidence"][0]["file"]=="synthetic_author_year.pdf"]
    assert any(c and "Example et al., 2018" in c["excerpt"] and c["locator"]=="page:1" for c in contexts),contexts
    assert any(c and "Sample and Person (2014)" in c["excerpt"] for c in contexts),contexts
    loader.pdf_pages("synthetic_numbered.pdf",pages)
    assert any(e.get("context") and e["context"]["locator"]=="page:1" for e in loader.edges if e["evidence"][0]["file"]=="synthetic_numbered.pdf")
    assert loader.pdf_digest[-1]["abstract"] and "Methods" in loader.pdf_digest[-1]["body_excerpt"]
    # Real PDF file integration: cite 1-hop method only so 2-hop classic remains hop 2
    # regardless of whether optional PDF extractors (pdftotext/fitz/pypdf) are installed.
    ay_seed=[pages[0],"2. Works Cited Example, B. (2018). Synthetic lattice calibration reference."]
    synthetic_pdf(inp/"synthetic.pdf",ay_seed)
    raw=scan(inp,work,loader.deadline)
    digest=read(work/"pdf_digest.json")
    assert len(digest)==1 and digest[0]["title"]=="Synthetic lattice calibration method"
    assert (work/digest[0]["text_file"]).exists()
    if digest[0]["method"]!="pdf-info":
        assert "synthetic experiment" in digest[0]["abstract"]
        assert any(e.get("context") and "Example et al., 2018" in e["context"]["excerpt"] for e in raw["edges"])
    else:assert raw["advisory_notes"]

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
        write(inp/"local_state.json",{"records":[{"id":"method","title":nodes[2]["title"],"import_status":"already_imported"}]})
        write(inp/"crossref.json",{"message":{"DOI":"10.99999/example.seed","title":[nodes[0]["title"]],"type":"journal-article","reference":[{"article-title":"Synthetic lattice calibration reference","id":"method"}]}})
        write(inp/"epmc_refs.json",{"request":{"id":"1001","source":"MED"},"referenceList":{"reference":[{"id":"1002","source":"MED","title":"Offline fixture reference item"}]}})
        write(inp/"epmc_citations.json",{"request":{"id":"1001","source":"MED"},"citationList":{"citation":[{"id":"1003","source":"MED","title":"Offline fixture citing item"}]}})
        (inp/"edges.csv").write_text("citing,cited,relation\ncsv-citing,csv-cited,cites\n",encoding="utf-8")
        (inp/"edges.xml").write_text("<root><edge><citing>xml-citing</citing><cited>xml-cited</cited></edge></root>",encoding="utf-8")
        case={"case_id":"synthetic-example-only","example_only":True,"query":{"seed":{"doi":"10.99999/example.seed"}},"output_contract":{"type":"object","required":["case_id","status","candidate_papers","citation_edges","uncertainty"],"properties":{"case_id":{"type":"string"},"status":{"enum":["partial","complete"]},"candidate_papers":{"type":"array"},"citation_edges":{"type":"array"},"uncertainty":{"type":"array"},"unset_optional":{"type":"string"}}}}
        write(inp/"case.json",case);(inp/"task.md").write_text("Synthetic example only.",encoding="utf-8")
        pdf_regression(inp,work)
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
        script=Path(__file__).with_name("citation_pipeline.py")
        def run(command,*args):
            subprocess.run([sys.executable,"-I","-X","utf8",str(command),*map(str,args)],env=env,check=True)
        run(script,"init","--case",inp/"case.json","--task",inp/"task.md","--input-root",inp,"--work",work,"--output",out)
        assert read(out/"result.json")["status"]=="partial"
        assert 0<(work/"corpus_brief.md").stat().st_size<=6000
        assert read(work/"pdf_digest.json")
        run(script,"trace","--work",work)
        r=read(out/"result.json"); by={n["title"]:n for n in r["candidates"]}
        assert len(r["seeds"])==1 and r["seeds"][0]["short_id"]=="S1"
        assert 0<(work/"agent_brief.md").stat().st_size<=8000
        assert "Review template" in (work/"agent_brief.md").read_text(encoding="utf8")
        assert r["status"]=="complete" and "unset_optional" not in r
        assert r["ambiguous_connections"]
        identities={alias:n["id"] for n in r["nodes"] for alias in n["aliases"]}
        actual={(e["source"],e["target"]) for e in r["edges"] if e["relation"]=="cites"}
        for fr,to in [("1001","1002"),("1003","1001"),("csv-citing","csv-cited"),("xml-citing","xml-cited"),("classic","map-target"),("map-citer","seed"),("oa-citer","seed"),("forward","seed")]:
            assert (identities[fr],identities[to]) in actual,(fr,to)
        assert len(r["seeds"][0]["versions"])>=2
        assert "10.99999/example.pre" in r["seeds"][0]["aliases"]
        assert (identities["seed"],identities["unknown-direction"]) not in actual
        assert (identities["seed"],identities["ambiguous-map"]) not in actual
        assert by["Synthetic lattice calibration fundamentals"]["hop"]==2
        assert "Bridge" in by["Synthetic lattice calibration reference"]["roles"]
        assert by["Synthetic lattice calibration alternatives"]["signals"][0]["co_citation_count"]==1
        assert by["Synthetic lattice calibration alternatives"]["signals"][0]["coupling_count"]==1
        assert by["Synthetic lattice calibration extension"]["path"]["hops"][0]["traversal"]=="reverse_edge"
        assert by["Retraction: Synthetic lattice calibration method"]["warnings"]
        assert by["Synthetic lattice calibration reference"]["import_records"]
        assert any(e["relation"]=="undirected_or_ambiguous" for e in r["edges"])
        assert identities["seed"]!=identities["collision"]
        write(work/"agent_review.json",{"decisions":{by["Synthetic lattice calibration alternatives"]["short_id"]:{"selection":"include","reason":"Synthetic shared references"}}})
        run(script,"finalize","--work",work)
        validator=script.with_name("validate_result.py")
        run(validator,"--work",work)
        assert read(out/"validation.json")["valid"] is True
        r=read(out/"result.json")
        chosen=next(n for n in r["candidates"] if n["short_id"]==by["Synthetic lattice calibration alternatives"]["short_id"])
        assert chosen["review_evidence"] and r["status"]=="complete"
        graph=resolve(Loader(inp).load(),settings(work))
        assert seed_ids(graph,{"query":{}},{},"Trace 10.99999/example.seed")[0]
        for allowed in ("success","complete","completed","ok","done"):
            projected,missing=adapt({"status":"success"},{"output_contract":{"type":"object","required":["status"],"properties":{"status":{"enum":[allowed]},"not_mapped":{"type":"string"}}}})
            assert projected["status"]==allowed and not missing and "not_mapped" not in projected
        import copy
        invented=copy.deepcopy(r);invented["candidates"][0]["doi"]="10.99999/fabricated"
        assert not check(invented,case,graph)["valid"],"fabricated DOI must fail"
        # Strict projection: aliases retain replayed orientation even when the
        # contract deliberately excludes the anchor excerpt or evidence field.
        strict={"case_id":case["case_id"],"output_contract":{"type":"object","additionalProperties":False,"required":["status","citation_links"],"properties":{"status":{"enum":["success","partial"]},"citation_links":{"type":"array","items":{"type":"object","additionalProperties":False,"required":["citing_id","cited_id","relation"],"properties":{"citing_id":{"type":"string"},"cited_id":{"type":"string"},"relation":{"type":"string"}}}}}}}
        projected,missing=adapt(r,strict)
        assert not missing and check(projected,strict,graph,graph["edges"])["valid"]
        bad=copy.deepcopy(projected);edge=next(x for x in bad["citation_links"] if x["relation"]=="cites")
        edge["citing_id"],edge["cited_id"]=edge["cited_id"],edge["citing_id"]
        assert not check(bad,strict,graph,graph["edges"])["valid"]
        # Explicit paraphrase at a real location binds exact verified anchors.
        anchor=chosen["review_evidence"][0]
        write(work/"agent_review.json",[{"doi":r["seeds"][0]["doi"],"selection":"include","reason":"Not a candidate"}])
        run(script,"finalize","--work",work)
        assert read(out/"result.json")["status"]=="partial"
        write(work/"agent_review.json",{"decisions":[{"canonical_work_id":chosen["id"],"selection":"include","reason":"Verified shared references","evidence":[{**anchor,"excerpt":"Paraphrased fixture excerpt"}]}]})
        run(script,"finalize","--work",work)
        assert read(out/"result.json")["status"]=="complete"
        assert next(n for n in read(out/"result.json")["candidates"] if n["id"]==chosen["id"])["review_evidence"][0]==anchor
        run(validator,"--work",work)
        e=next(e for e in r["edges"] if e["relation"]=="cites")
        e["source"],e["target"]=e["target"],e["source"]
        assert not check(r,case,graph)["valid"],"reversed edge must fail"
        print(json.dumps({"self_test":"passed","valid":True,"synthetic_only":True}))
if __name__=="__main__":main()
