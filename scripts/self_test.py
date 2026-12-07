"""Synthetic-only end-to-end regression, no official case data."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
import sys
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from case_io import write,read
from validate_result import check
from citation_pipeline import settings
from graph_loader import Loader
from entity_resolver import resolve

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);inp=root/"input";work=root/"work";out=root/"output";inp.mkdir()
        def paper(key,title,year,authors=("Ada Sample","Bo Example"),**extra):
            return {"id":key,"title":title,"year":year,"authors":list(authors),**extra}
        nodes=[
          paper("seed","Synthetic lattice calibration method",2022,doi="10.99999/example.seed",type="journal-article"),
          paper("pre","Synthetic lattice calibration method",2021,doi="10.99999/example.pre",type="posted-content"),
          paper("method","Synthetic lattice calibration reference",2018),
          paper("classic","Synthetic lattice calibration fundamentals",2014),
          paper("forward","Synthetic lattice calibration extension",2024),
          paper("parallel","Synthetic lattice calibration alternatives",2023),
          paper("collision","Synthetic lattice calibration method",2022,authors=("Different Person",),doi="10.99999/example.other"),
          paper("notice","Retraction: Synthetic lattice calibration method",2025,doi="10.99999/example.notice"),
          paper("ambiguous","Unrelated synthetic material",2019)]
        edges=[{"source":s,"target":t,"relation":"cites"} for s,t in [("seed","method"),("method","classic"),("forward","seed"),("forward","parallel"),("parallel","method"),("notice","seed")]]
        edges.append({"source":"seed","target":"ambiguous"})
        write(inp/"reference_graph.json",{"nodes":nodes,"edges":edges})
        write(inp/"local_state.json",{"records":[{"id":"method","title":nodes[2]["title"],"import_status":"already_imported"}]})
        write(inp/"crossref.json",{"message":{"DOI":"10.99999/example.seed","title":[nodes[0]["title"]],"type":"journal-article","reference":[{"article-title":"Synthetic lattice calibration reference","id":"method"}]}})
        write(inp/"epmc_refs.json",{"request":{"id":"1001","source":"MED"},"referenceList":{"reference":[{"id":"1002","source":"MED","title":"Offline fixture reference item"}]}})
        write(inp/"epmc_citations.json",{"request":{"id":"1001","source":"MED"},"citationList":{"citation":[{"id":"1003","source":"MED","title":"Offline fixture citing item"}]}})
        (inp/"edges.csv").write_text("citing,cited,relation\ncsv-citing,csv-cited,cites\n",encoding="utf-8")
        (inp/"edges.xml").write_text("<root><edge><citing>xml-citing</citing><cited>xml-cited</cited></edge></root>",encoding="utf-8")
        case={"case_id":"synthetic-example-only","example_only":True,"seed":"10.99999/example.seed","output_contract":{"type":"object","required":["case_id","status","candidate_papers","citation_edges","uncertainty"],"properties":{"case_id":{"type":"string"},"status":{"enum":["partial","complete"]},"candidate_papers":{"type":"array"},"citation_edges":{"type":"array"},"uncertainty":{"type":"array"}}}}
        write(inp/"case.json",case);(inp/"task.md").write_text("Synthetic example only.",encoding="utf-8")
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
        script=Path(__file__).with_name("citation_pipeline.py")
        def run(command,*args):
            subprocess.run([sys.executable,str(command),*map(str,args)],env=env,check=True)
        run(script,"init","--case",inp/"case.json","--task",inp/"task.md","--input-root",inp,"--work",work,"--output",out)
        assert read(out/"result.json")["status"]=="partial"
        run(script,"trace","--work",work)
        r=read(out/"result.json"); by={n["title"]:n for n in r["candidates"]}
        assert len(r["seeds"])==1
        identities={alias:n["id"] for n in r["nodes"] for alias in n["aliases"]}
        actual={(e["source"],e["target"]) for e in r["edges"] if e["relation"]=="cites"}
        for fr,to in [("1001","1002"),("1003","1001"),("csv-citing","csv-cited"),("xml-citing","xml-cited")]:
            assert (identities[fr],identities[to]) in actual,(fr,to)
        assert len(r["seeds"][0]["versions"])>=2
        assert by["Synthetic lattice calibration fundamentals"]["hop"]==2
        assert "Bridge" in by["Synthetic lattice calibration reference"]["roles"]
        assert by["Synthetic lattice calibration alternatives"]["signals"][0]["co_citation_count"]==1
        assert by["Synthetic lattice calibration alternatives"]["signals"][0]["coupling_count"]==1
        assert by["Synthetic lattice calibration extension"]["path"]["hops"][0]["traversal"]=="reverse_edge"
        assert by["Retraction: Synthetic lattice calibration method"]["warnings"]
        assert by["Synthetic lattice calibration reference"]["import_records"]
        assert any(e["relation"]=="undirected_or_ambiguous" for e in r["edges"])
        assert len([n for n in r["nodes"] if n["title"]==nodes[0]["title"]])==2
        write(work/"agent_review.json",{"decisions":{by["Synthetic lattice calibration alternatives"]["id"]:{"selection":"include","reason":"Synthetic shared references"}}})
        run(script,"finalize","--work",work)
        validator=script.with_name("validate_result.py")
        run(validator,"--work",work)
        assert read(out/"validation.json")["valid"] is True
        r=read(out/"result.json")
        graph=resolve(Loader(inp).load(),settings(work))
        e=next(e for e in r["edges"] if e["relation"]=="cites")
        e["source"],e["target"]=e["target"],e["source"]
        assert not check(r,case,graph)["valid"],"reversed edge must fail"
        print(json.dumps({"self_test":"passed","valid":True,"synthetic_only":True}))
if __name__=="__main__":main()
