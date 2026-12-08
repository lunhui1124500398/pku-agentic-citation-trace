"""Synthetic-only end-to-end regression, no official case data."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import copy, time, hashlib, json, os, subprocess, tempfile
from contract_tools import write, read, contract, validate_schema, synthesize_contract_draft
from extract_fact_pack import Loader, extract, resolve, doi, parse_unstructured_ref, metadata, sequel_conflict
from run_citation_engine import run, seed_ids, analyze, preferred_paths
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

def v4_regression(root):
    from compile_workspace import compile_workspace
    from tracer_sdk import WorkspaceSDK
    from unittest.mock import patch
    inp=root/'v4-input';inp.mkdir();work=root/'v4-work';out=root/'v4-output'
    a='Remote sensing calibration pipeline'; b='Bayesian spatial uncertainty estimator'
    pages={'a.pdf':[f'{a}\nAda Stone\n2021\nAbstract: Calibration.\nIntroduction\nWe use Lake (2018).\n',f'References\nLake, B. (2018). {b}.'],
           'b.pdf':[f'{b}\nBo Lake\n2018\nAbstract: Estimation.\nIntroduction\nWe compare Stone (2021).\n',f'References\nStone, A. (2021). {a}.']}
    for f,ps in pages.items():synthetic_pdf(inp/f,ps)
    def graph_for(order):
        loader=Loader(inp,work=work)
        for f in order:loader.pdf_pages(f,pages[f])
        raw={'nodes':list(loader.nodes.values()),'edges':loader.edges,'files':[],'issues':[],'imports':[]}
        g=resolve(raw,{})
        return {(g['nodes'][e['source']]['title'],g['nodes'][e['target']]['title']) for e in g['edges']}
    assert graph_for(pages)==graph_for(reversed(pages))=={(a,b),(b,a)}
    seed='10.99999/v4.seed'; middle='10.99999/v4.middle'; origin='10.99999/v4.origin'
    write(inp/'records.json',{'message':{'items':[
        {'DOI':seed,'title':'Ocean circulation prediction model','author':[{'family':'Stone'}],'year':2022,'reference':[{'unstructured':'Lake, B. (2018). Bayesian spatial uncertainty estimator.'},{'DOI':middle},{'unstructured':'Vale, A. (2019). Shared ambiguous optical method.'}]},
        {'DOI':middle,'title':'Numerical integration framework','reference':[{'DOI':origin}]},
        {'DOI':origin,'title':'Ancient discrete algebra theorem'},
        {'DOI':'10.99999/v4.x','title':'Shared ambiguous optical method','year':2019,'authors':['Ada Vale']},
        {'DOI':'10.99999/v4.y','title':'Shared ambiguous optical method','year':2019,'authors':['Ada Vale']} ]}})
    write(inp/'local_a.json',{'id':'1','title':'Local unrelated alpha work','authors':['One Person'],'year':2001})
    write(inp/'local_b.json',{'id':'1','title':'Local unrelated beta work','authors':['Other Person'],'year':2001})
    case={'case_id':'v4-synthetic','seed_doi':seed,'output_contract':{'type':'object','additionalProperties':False,'required':['case_id','status','candidates','paths','uncertainty'],'properties':{
        'case_id':{'type':'string'},'status':{'enum':['success','partial']},'candidates':{'type':'array','minItems':1,'items':{'type':'object','additionalProperties':False,'required':['work_id','title','reason'],'properties':{'work_id':{'type':'string'},'title':{'type':'string'},'reason':{'type':'string','minLength':1}}}},
        'paths':{'type':'array','minItems':1,'items':{'type':'object','additionalProperties':False,'required':['source','target','path_length'],'properties':{'source':{'type':'string'},'target':{'type':'string'},'path_length':{'type':'integer'}}}},'uncertainty':{'type':'array','minItems':1,'items':{'type':'string'}}}}}
    c=inp/'case.json';write(c,case)
    def supplied(loader,path,file):loader.pdf_pages(file,pages[file]);loader.files[-1]['page_count']=len(pages[file])
    with patch.object(Loader,'pdf',supplied):facts,e=compile_workspace(c,inp/'task.md',inp,work,out)
    assert read(work/'audit_report.json')['valid'],read(work/'audit_report.json')
    assert read(out/'result.json')['candidates']
    assert len([n for n in facts['nodes'].values() if '1' in n['aliases']])==2
    assert any(len(r['candidate_work_ids'])==2 for r in facts['unresolved_references'])
    sdk=WorkspaceSDK(work,out,c); s=sdk.seed('S1')['id']; t=sdk.work(origin)['id']; path=sdk.path(s,t,'backward')
    assert path['length']==2 and any(x['id']==t and x['hop']==2 for x in e['candidates'])
    assert any(facts['nodes'][edge['target']]['title']==b for edge in facts['edges'] if edge['source']==s)
    for hop in path['hops']:hop['traversal']='backward'
    custom={'summary':{'source':s,'target':t,'path_length':2},'path':path,'sources':[{'file':'records.json','locator':'$.message.items[0]'}]}
    loose={'case_id':'v4-synthetic','output_contract':{'type':'object'}}
    assert audit(custom,loose,facts,read(out/'citation_edges.json'),e,work_dir=work)['valid']
    path['hops'][0]['traversal']='cites';assert audit(custom,loose,facts,evidence=e,work_dir=work)['valid']
    write(work/'reviews.json',{'reviews':{'C1':{'reason':'Reviewed local scientific interpretation.'}}})
    script=Path(__file__).with_name('tracer_sdk.py')
    subprocess.run([sys.executable,'-I','-X','utf8',str(script),'apply','--case',str(c),'--work',str(work),'--output',str(out)],check=True)
    assert read(out/'result.json')['candidates'][0]['reason']=='Reviewed local scientific interpretation.'
    before=(out/'result.json').read_bytes();bad=read(out/'result.json');bad['candidates'][0]['reason']='Invented DOI 10.99999/v4.fake'
    try:sdk.save_result(bad)
    except SystemExit as exc:assert exc.code==1
    else:raise AssertionError('Invalid update accepted')
    assert (out/'result.json').read_bytes()==before

def release_regression(root):
    from tracer_sdk import WorkspaceSDK
    inp=root/'release-input'; inp.mkdir()
    work=root/'release-work'; work.mkdir()
    out=root/'release-output'
    foundation='Sparse adaptive spatial calibration algorithms'
    titles=['Synthetic optical tracking experiment','Synthetic acoustic tracking experiment']
    pages={}
    for i,title in enumerate(titles):
        pages[f'paper{i}.pdf']=[f'{title}\nAda Stone\n2022\nAbstract: A synthetic experiment.\nIntroduction\nWe use Vale (2020).',
                               f'References\nVale, A. (2020). {foundation}.']
    loader=Loader(inp,work=work)
    for file,text in pages.items():
        synthetic_pdf(inp/file,text)
        loader.pdf_pages(file,text)
    raw={'nodes':list(loader.nodes.values()),'edges':loader.edges,'files':[],'issues':[],'imports':[]}
    graph=resolve(raw,{})
    shared=[k for k,n in graph['nodes'].items() if n['title']==foundation]
    assert len(shared)==1,shared
    owners=[next(k for k,n in graph['nodes'].items() if n['title']==t) for t in titles]
    assert {(edge['source'],edge['target']) for edge in graph['edges']}=={(k,shared[0]) for k in owners}
    graph.update(local_import_state={k:{'status':'unknown'} for k in graph['nodes']},pdf_digest=[{'owner':k} for k in owners],ambiguous_edges=[])
    evidence=analyze(graph,[owners[0]],read(Path(__file__).resolve().parent.parent/'config/defaults.json'))
    assert any(c['id']==owners[1] and c['signals'][0]['coupling_count']>=1 for c in evidence['candidates'])
    # Real PDF extraction when a reader is available; the page fixture above
    # also verifies the complete resolver on hosts with only the Info fallback.
    actual=Loader(inp,work=work).load()
    if all(d['method']!='pdf-info' for d in actual['pdf_digest']):
        actual_graph=resolve(actual,{})
        actual_shared=[k for k,n in actual_graph['nodes'].items() if n['title']==foundation]
        assert len(actual_shared)==1 and sum(e['target']==actual_shared[0] for e in actual_graph['edges'])==2

    assert doi('10.1101/2020.07.22.211482.10.1101/2020.07.22.211482')=='10.1101/2020.07.22.211482'
    assert parse_unstructured_ref('Vale, A. Sparse adaptive spatial calibration algorithms. Journal 1923-1930 (2020).')['year']==2020
    assert metadata({'DOI':'10.48550/arXiv.2205.15019'})['identifiers']['arxiv']=='2205.15019'
    arxiv=Loader(inp,work=work)
    arxiv.node({'doi':'10.48550/arXiv.2205.15019','title':'A synthetic reference'},arxiv.anchor('datacite.json','/0'))
    arxiv.node('arXiv:2205.15019',arxiv.anchor('arxiv.json','/0'))
    resolved=resolve({'nodes':list(arxiv.nodes.values()),'edges':[],'files':[],'issues':[],'imports':[]},{})
    assert len(resolved['nodes'])==1 and any(e['rule']=='exact arxiv' for c in resolved['identity_clusters'] for e in c['merge_evidence'])
    assert sequel_conflict({'title':'Novel Model 2 calibration'},{'title':'Novel Model 3 calibration'})
    assert sequel_conflict({'title':'Calibration Part II'},{'title':'Calibration Part III'})
    assert not sequel_conflict({'title':'A 3-track calibration'},{'title':'A three-track calibration'})
    shorter={'target':'T','seed':'S2','length':2,'direction':'forward'}
    longer={'target':'T','seed':'S1','length':3,'direction':'backward'}
    mixed={'target':'T','seed':'S3','length':1,'direction':'mixed'}
    assert preferred_paths({'directed_paths':[longer,shorter],'paths':[mixed]})['T']==shorter

    # Use a separate structured-only CLI fixture so stdlib hosts can execute Step 1.
    inp=root/'contract-input'; inp.mkdir(); work=root/'contract-work'; out=root/'contract-output'
    seed='10.99999/release.seed'; citer='10.99999/release.citer'
    write(inp/'records.json',{'message':{'items':[
        {'DOI':seed,'title':'Synthetic seed calibration method','year':2020,'authors':['A Vale']},
        {'DOI':citer,'title':'Synthetic citer calibration method','year':2021,'authors':['A Stone'],'reference':[{'DOI':seed},
          {'unstructured':'Vale, A. (2020). Shared ambiguous optical method.'}]},
        {'DOI':'10.99999/release.x','title':'Shared ambiguous optical method','year':2020,'authors':['A Vale']},
        {'DOI':'10.99999/release.y','title':'Shared ambiguous optical method','year':2020,'authors':['A Vale']}
    ]}})
    schema={'$defs':{'finding':{'type':'string','minLength':3}},'allOf':[
        {'type':'object','required':['case_id','status'],'properties':{'case_id':{'type':'string'},'status':{'enum':['success','partial']}}},
        {'type':'object','required':['key_findings','network_summary','selected_papers'],'properties':{
            'key_findings':{'type':'array','minItems':1,'items':{'$ref':'#/$defs/finding','minLength':8}},
            'network_summary':{'type':'object'},
            'selected_papers':{'type':'array','minItems':1,'items':{'type':'object','required':['work_id'],'properties':{'work_id':{'type':'string'}}}}}}
    ]}
    c=inp/'case.json'; case={'case_id':'release-synthetic','seed_doi':seed,'output_contract':schema};write(c,case)
    script=Path(__file__).with_name('compile_workspace.py')
    def compile_cli(work,out):
        return subprocess.run([sys.executable,'-I','-X','utf8',str(script),'--case',str(c),'--task',str(inp/'task.md'),'--input-root',str(inp),'--work',str(work),'--output',str(out)],capture_output=True,text=True,encoding='utf-8')
    proc=compile_cli(work,out)
    assert proc.returncode==0,proc.stderr+proc.stdout
    facts=read(work/'facts.json');evidence=read(work/'citation_evidence.json');result=read(out/'result.json')
    assert 'input_root' not in facts and read(work/'audit_report.json')['valid']
    assert (work/'citation_lineage.svg').is_file()
    assert (out/'citation_lineage.svg').is_file()==(out/'citation_lineage.png').is_file()
    assert result['key_findings'] and result['network_summary']['directed_edges']>=1
    assert not validate_schema(result,schema)
    # Unknown array names are projected from observed domain objects using
    # the resolved item schema, including local reference siblings.
    item_schemas={
        'sources_table':{'type':'object','required':['file','locator'],'properties':{'file':{'type':'string'},'locator':{'type':'string'}}},
        'work_table':{'type':'object','required':['work_id','title'],'properties':{'work_id':{'type':'string'},'title':{'type':'string'}}},
        'link_table':{'type':'object','required':['source','target'],'properties':{'source':{'type':'string'},'target':{'type':'string'}}},
        'route_table':{'type':'object','required':['source','target','path_length'],'properties':{'source':{'type':'string'},'target':{'type':'string'},'path_length':{'type':'integer'}}},
        'finding_table':{'type':'object','required':['finding'],'properties':{'finding':{'type':'string','minLength':5}}}
    }
    referenced={'$defs':{**item_schemas,'body':{'type':'object','required':list(item_schemas),'properties':{
        k:{'type':'array','minItems':1,'items':{'$ref':f'#/$defs/{k}'}} for k in item_schemas}}},
        '$ref':'#/$defs/body','minProperties':5}
    projected=synthesize_contract_draft(case,referenced,facts,evidence)
    assert not validate_schema(projected,referenced),validate_schema(projected,referenced)
    assert all(projected[k] for k in item_schemas) and projected['finding_table'][0]['finding']!='unknown'
    for combiner in ('anyOf','oneOf'):
        alt={combiner:[{'type':'object','required':['network_summary'],'properties':{'network_summary':{'type':'object'}}},{'type':'string'}]}
        sample=synthesize_contract_draft(case,alt,facts,evidence)
        assert 'network_summary' in sample and not validate_schema(sample,alt)
    recursive={'type':'object','properties':{'child':{'$ref':'#'},'value':{'type':'string'}}}
    assert not validate_schema({'child':{'value':'observed'}},recursive)
    sdk=WorkspaceSDK(work,out,c)
    s=sdk.work(seed)['id'];t=sdk.work(citer)['id']
    unresolved=[r for r in facts['unresolved_references'] if len(r['candidate_work_ids'])==2]
    assert unresolved and any(e['source']==t and facts['nodes'][e['target']]['title']=='Shared ambiguous optical method' and not facts['nodes'][e['target']]['doi'] for e in facts['edges'])
    loose={'case_id':'release-synthetic','output_contract':{'type':'object'}}
    for start,end in ((t,s),(s,t)):
        custom={'path':{'seed':start,'target':end,'hops':[{'from':start,'to':end,'direction':'forward'}]}}
        custom['sources']=[{'file':'records.json','locator':'$.message.items[0]','excerpt':'Synthetic seed calibration method'}]
        assert audit(custom,loose,facts,evidence=evidence,input_root=inp)['valid']
    bad={'path':{'seed':s,'target':t,'hops':[{'from':s,'to':t,'direction':'forward_edge'}]}}
    assert not audit(bad,loose,facts,evidence=evidence)['valid']

    # An unsatisfiable constraint must retain the best-effort checkpoint and exact diagnostics.
    case['output_contract']['allOf'].append({'required':['unavailable','broken_ref'],'properties':{
        'unavailable':{'type':'string','pattern':'^UNOBTAINABLE$'},'broken_ref':{'$ref':'#/$defs/missing','type':'string'}}})
    write(c,case); work2=root/'invalid-work';out2=root/'invalid-output'
    proc=compile_cli(work2,out2)
    assert proc.returncode==0,proc.stderr+proc.stdout
    partial=read(out2/'result.json')
    assert partial['status']=='partial' and partial==read(work2/'initial_draft.json')
    assert (out2/'report.md').is_file() and not read(work2/'audit_report.json')['valid']
    errors=read(work2/'audit_report.json')['errors']
    assert any(e['path']=='$.unavailable' and e['error']=='pattern' for e in errors)
    assert any(e['path']=='$.broken_ref' and 'reference' in e['error'] for e in errors)
    before=(out2/'result.json').read_bytes()
    try:WorkspaceSDK(work2,out2,c).save_result(partial)
    except SystemExit as exc:assert exc.code==1
    else:raise AssertionError('Invalid checkpoint update accepted')
    assert (out2/'result.json').read_bytes()==before
    write(work2/'reviews.json',{'contract_overrides':{'status':'invalid'}})
    apply_script=Path(__file__).with_name('tracer_sdk.py')
    rejected=subprocess.run([sys.executable,'-I','-X','utf8',str(apply_script),'apply','--case',str(c),'--work',str(work2),'--output',str(out2)],capture_output=True,text=True,encoding='utf-8')
    assert rejected.returncode==1 and (out2/'result.json').read_bytes()==before
    assert not (work2/'applied_reviews.json').exists()

def v5_regression(root):
    from compile_workspace import compile_workspace
    from importlib.util import find_spec
    from unittest.mock import patch
    from tracer_sdk import atomic_copy, WorkspaceSDK
    from extract_fact_pack import declared_resources
    inp=root/'v5-input';inp.mkdir();work=root/'v5-work';out=root/'v5-output';env=root/'environment';env.mkdir()
    seed='10.99999/v5.seed';middle='10.99999/v5.middle';new='10.99999/v5.new';version_a='10.99999/v5.a';version_b='10.99999/v5.b'
    write(inp/'works.json',{'works':[{'doi':seed,'title':'Ocean boundary lattice calibration','references':[{'doi':middle}]},{'doi':middle,'title':'Adaptive mesh spatial integration','id':'middle'}, {'doi':version_a,'title':'Numerical ocean grid method','year':2020},{'doi':version_b,'title':'Revised coastal integration framework','year':2021}]})
    (inp/'task.md').write_text(f'Please trace citations starting from {seed}; compare 10.99999/other.\nOther reference: 10.99999/extra.','utf-8')
    (env/'resources.yaml').write_text('resources:\n  - path: records.yaml\n','utf-8')
    (env/'records.yaml').write_text('records:\n  - title: Spatial lattice sampling model\n    doi: 10.99999/v5.yaml\n','utf-8')
    (env/'records.html').write_text('<meta name="citation_title" content="Stratified coastal grid sampling"><meta name="citation_doi" content="10.99999/v5.html">','utf-8')
    (env/'records.nbib').write_text('PMID- 123456\nTI  - Spectral ocean calibration framework\nDP  - 2023\n','utf-8')
    (env/'records.txt').write_text('title,doi\nOcean wave simulation model,10.99999/v5.txt\n','utf-8')
    write(env/'state.json',{'records':[{'id':'middle','imported':True}]})
    quotations=[f'Harbor mesh discretization scheme {new}',f'{middle} cites Harbor mesh discretization scheme {new}',f'{version_a} is the preprint version of {version_b}',f'{new} is already imported into the library',f'{version_a} / {version_b}', 'Numerical ocean grid method (2020) appeared in the conference as Revised coastal integration framework (2021)']
    (env/'review_evidence.md').write_text('\n'.join(quotations),'utf-8')
    extra='10.99999/v5.extra'
    pdf_quote=f'Coastal grid error estimation framework {extra}'
    pdf_pages=[f'Ocean boundary lattice calibration\nAda Stone\n2022\n{seed}\nAbstract: Spatial calibration.\nIntroduction\n{pdf_quote}\nMethods\n{extra} cites {middle}']
    pdf_file=inp/'focal.pdf';synthetic_pdf(pdf_file,pdf_pages)
    (env/'new_owner.md').write_text(f'Tidal boundary discretization model 10.99999/v5.owner\nThis model cites {middle}','utf-8')
    case={'case_id':'v5-synthetic','output_contract':{'type':'object','properties':{'status':{'enum':['partial','success']}}}};c=inp/'case.json';write(c,case)
    old=Path.cwd()
    try:
        os.chdir(root)
        assert (env/'records.yaml').resolve() in declared_resources(inp,{},''),declared_resources(inp,{},'')
        assert (env/'records.html').resolve() in declared_resources(inp,{},'Use environment/records.html')
        with patch.object(Loader,'pdf',lambda loader,path,file:loader.pdf_pages(file,pdf_pages)):facts,evidence=compile_workspace(c,inp/'task.md',inp,work,out)
    finally:os.chdir(old)
    result=read(out/'result.json')
    expected_fields={'case_id','status','sources','uncertainty','change_records','seeds','network_summary','roles',
                     'local_import_state','pdf_label_discrepancies','tracking_ablation','scope','search_log','quality_checks',
                     'traces','backward_trace','forward_trace','screening','ambiguous_identity_pairs','unresolved_references',
                     'related_candidates','excluded_candidates','identity_clusters','edges','candidates','selected_candidates',
                     'paths','directed_paths','nodes'}
    assert result['status']=='partial' and len(result)==29 and set(result)==expected_fields
    assert result['sources'] and result['local_import_state'] and result['roles'] and result['screening'] and result['nodes']
    assert len(json.dumps(result['local_import_state'],ensure_ascii=False,separators=(',',':')).encode('utf-8'))<6000
    assert result['selected_candidates'] and result['selected_candidates'][0]['decision']=='include'
    assert read(work/'audit_report.json')['valid'],read(work/'audit_report.json')
    assert len(evidence['seeds'])==1 and not evidence['unresolved_seeds']
    assert seed_ids(facts,{}, {},f'Trace the citation lineage of {seed}.')==([f'doi:{seed}'],[])
    assert seed_ids(facts,{}, {},'Please examine focal.pdf.\nOther reference: '+middle)==([f'doi:{seed}'],[])
    assert seed_ids(facts,{'question':'Adaptive mesh spatial integration'}, {},'')==([f'doi:{middle}'],[])
    assert seed_ids(facts,{}, {},f'Please examine {seed} and {middle}.')[1]
    assert all(x in facts['known_ids'] for x in ('10.99999/v5.yaml','10.99999/v5.html','pmid:123456','10.99999/v5.txt'))
    assert facts['local_import_state']['doi:'+middle]['status']=='already_imported'
    assert (work/'review_brief.md').stat().st_size<=8192
    brief=(work/'review_brief.md').read_text('utf-8')
    assert all(s in brief for s in ('Empty files','Unmapped top-level keys','focal.pdf','pdf_texts/','S1 -> C','co=','coupling=','flags=','conflicts='))
    if find_spec('fitz'):assert all((out/('citation_lineage.'+ext)).is_file() for ext in ('svg','png','pdf'))
    strict={'type':'object','additionalProperties':False,'properties':{'status':{'type':'string'}}}
    assert synthesize_contract_draft(case,strict,facts,evidence)=={'status':'partial'}
    bounded=synthesize_contract_draft(case,{'type':'object','maxProperties':2},facts,evidence)
    assert bounded=={'case_id':'v5-synthetic','status':'partial'}
    projected=synthesize_contract_draft(case,{},facts,evidence,overrides={'custom.detail':{'from_result':'/seeds/0/id'}})
    assert projected['custom']['detail']==evidence['seeds'][0]['id']
    projected=synthesize_contract_draft(case,{},facts,evidence,overrides={'custom.detail':{'$from_result':'/seeds/0/id'}})
    assert projected['custom']['detail']==evidence['seeds'][0]['id']
    enum_schema={'type':'object','additionalProperties':False,'properties':{'candidates':{'type':'array','items':{'type':'object','additionalProperties':False,'properties':{'selection':{'enum':['selected','candidate']}}}}}}
    assert synthesize_contract_draft(case,enum_schema,facts,evidence)['candidates'][0]['selection']=='selected'
    assert synthesize_contract_draft(case,strict,{**facts,'edges':[]},evidence,finalized=True)['status']=='partial'
    # Check the advisory and hard size boundaries independently.
    for size,valid,warning in ((230000,True,False),(339999,True,False),(340000,True,True),(350000,True,True),(500000,True,True),(500001,False,False)):
        report=audit({'status':'partial'},case,facts,evidence=evidence,size=size)
        assert report['valid']==valid,(size,report)
        assert any('340 KB' in x['warning'] for x in report['warnings'])==warning,(size,report)
        if not valid:assert any('500 KB' in x['error'] for x in report['errors'])
    # Simulate separate mount points: replacement is permitted only within a destination directory.
    source=root/'copy-source';source.write_bytes(b'new contents')
    dest=out/'copy-dest';dest.write_bytes(b'old contents')
    replace=os.replace
    def same_mount(src,dst):
        if Path(src).parent!=Path(dst).parent:raise OSError(18,'Invalid cross-device link')
        return replace(src,dst)
    with patch('tracer_sdk.os.replace',side_effect=same_mount):atomic_copy(source,dest)
    assert dest.read_bytes()==b'new contents' and source.read_bytes()==b'new contents'
    def anchor(i):return {'file':'environment/review_evidence.md','locator':'line:'+str(i+1),'verbatim_quote':quotations[i]}
    from verified_updates import apply_updates
    for i in (4,5):
        merged=apply_updates(facts,evidence,{'merge_works':[{'primary':version_b,'secondary':version_a,**anchor(i)}]},work,inp)
        assert len(merged['nodes'])==len(facts['nodes'])-1 and version_a in merged['nodes']['doi:'+version_b]['aliases']
    updates={'add_nodes':[{'doi':new,'title':'Harbor mesh discretization scheme',**anchor(0)}],
             'add_verified_edges':[{'citing':middle,'cited':new,**anchor(1)}],
             'merge_works':[{'primary':version_b,'secondary':version_a,**anchor(2)}],
             'set_import_state':[{'work':new,'status':'already_imported',**anchor(3)}]}
    review=work/'review.json';write(review,{'verified_updates':updates,'reviews':{'C1':{'reason':'Observed integration link'}}})
    cmd=[sys.executable,'-I','-X','utf8',str(Path(__file__).with_name('tracer_sdk.py')),'apply','--case',str(c),'--work',str(work),'--output',str(out)]
    proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8');assert proc.returncode==0,proc.stdout+proc.stderr
    result=read(out/'result.json');assert result['status']=='success' and result['change_records'] and result['tracking_ablation']['verified_review_update_gain']['add_nodes']==1
    assert any(p['target']=='doi:'+new and p['length']==2 for p in result['directed_paths'])
    assert read(work/'audit_report.json')['valid']
    updated=read(work/'facts.json');updated_evidence=read(work/'citation_evidence.json')
    split=apply_updates(updated,updated_evidence,{'split_works':[{'work':version_b,'member_raw_id_or_doi':version_a}]},work,inp)
    assert len(split['nodes'])==len(updated['nodes'])+1
    # A newly added source owns its local file, and a verified direction replaces an ambiguous pair.
    owner='10.99999/v5.owner'
    owner_updates={'add_nodes':[{'doi':owner,'title':'Tidal boundary discretization model','file':'environment/new_owner.md','locator':'line:1','verbatim_quote':f'Tidal boundary discretization model {owner}'}],'add_verified_edges':[{'citing':owner,'cited':middle,'file':'environment/new_owner.md','locator':'line:2','verbatim_quote':f'This model cites {middle}'}]}
    owner_graph=apply_updates(updated,updated_evidence,owner_updates,work,inp)
    owner_graph['ambiguous_edges'].append({'source':'doi:'+middle,'target':'doi:'+owner,'relation':'undirected_or_ambiguous','evidence':[],'contexts':[]})
    directed=apply_updates(owner_graph,updated_evidence,{'add_verified_edges':owner_updates['add_verified_edges']},work,inp)
    assert not any({e['source'],e['target']}=={'doi:'+middle,'doi:'+owner} for e in directed['ambiguous_edges'])
    before=[p.read_bytes() for p in (work/'facts.json',out/'result.json')]
    for invalid in ({'add_verified_edges':[{'citing':seed,'cited':new,**anchor(1)}]}, {'add_nodes':[{'doi':'10.99999/fake','title':'Fabricated spatial calibration method',**anchor(0),'verbatim_quote':'Invented quotation that is absent'}]}):
        write(review,{'verified_updates':invalid});proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8')
        assert proc.returncode==1,proc.stdout+proc.stderr
        assert before==[p.read_bytes() for p in (work/'facts.json',out/'result.json')]
    write(review,{'graph_patches':{'set_seeds':[middle]},'contract_fields':{'status':'invalid'}})
    proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8');assert proc.returncode==1
    assert before==[p.read_bytes() for p in (work/'facts.json',out/'result.json')]
    write(review,{'contract_overrides':{'bad':{'$from_result':'/seeds/999/id'}}})
    proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8')
    assert proc.returncode==1 and 'Traceback' not in proc.stderr
    assert before==[p.read_bytes() for p in (work/'facts.json',out/'result.json')]
    # Force a mid-commit failure and verify that every target is restored.
    write(review,{'reviews':{'C1':{'reason':'A rollback fixture'}}})
    previous={p:p.read_bytes() for folder in (work,out) for p in folder.iterdir() if p.is_file()}
    copies=[]
    def fail_second(src,dst):
        copies.append(dst)
        if len(copies)==2:raise OSError(18,'Simulated commit failure')
        atomic_copy(src,dst)
    with patch('tracer_sdk.atomic_copy',side_effect=fail_second):
        try:WorkspaceSDK(work,out,c).apply(review)
        except OSError:pass
        else:raise AssertionError('Commit failure escaped rollback')
    assert all(p.read_bytes()==data for p,data in previous.items())
    # A real PDF quote, a new seed and its edge in one review transaction.
    pdf_update={'add_nodes':[{'doi':extra,'title':'Coastal grid error estimation framework','file':'focal.pdf','locator':'page: 1','verbatim_quote':pdf_quote}],
                'add_verified_edges':[{'citing':extra,'cited':middle,'file':'focal.pdf','locator':1,'verbatim_quote':f'{extra} cites {middle}'}],
                'set_seeds':[{'doi':extra}]}
    write(review,{'verified_updates':pdf_update})
    proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8');assert proc.returncode==0,proc.stdout+proc.stderr
    assert read(work/'facts.json')['detected_seeds']==['doi:'+extra]
    assert read(out/'result.json')['seeds'][0]['id']=='doi:'+extra
    assert read(work/'facts.json')['nodes']['doi:'+extra]['sources'][0]['locator']=='page:1'
    audit_cmd=[sys.executable,'-I','-X','utf8',str(Path(__file__).with_name('audit_output.py')),'--case',str(c),'--work',str(work),'--output',str(out)]
    subprocess.run(audit_cmd,check=True)
    # OCR works with a bounded fallback even if no optional PDF library extracts body text.
    ocr_file=inp/'ocr-fixture.pdf';synthetic_pdf(ocr_file,['Tiny','Tiny','Tiny'])
    ocr_text=b'Coastal mesh calibration framework\nAda Stone\n2022\nAbstract: Numerical grid calibration in a synthetic ocean experiment.\nIntroduction\nSpatial methods and results.'
    calls=[]
    def fake_ocr(args,**kwargs):
        calls.append((args,kwargs))
        return subprocess.CompletedProcess(args,0,stdout=ocr_text if args[0]=='tesseract' else b'',stderr=b'')
    with patch('extract_fact_pack.shutil.which',side_effect=lambda name:name if name in ('pdftoppm','tesseract') else None),patch('extract_fact_pack.subprocess.run',side_effect=fake_ocr):
        loader=Loader(inp,work=work);loader.pdf(ocr_file,'ocr-fixture.pdf')
    assert '+ocr' in loader.pdf_digest[0]['method'] and loader.pdf_digest[0]['page_count']==3
    assert all(0<kwargs['timeout']<=20 for _,kwargs in calls)
    assert [args[args.index('-f')+1] for args,_ in calls if args[0]=='pdftoppm']==['3','1','2']
    # Numbered parenthetical and attached citations recover contexts, but measurements do not.
    context_loader=Loader(inp,work=work)
    context_body='Spatial ocean calibration framework\nAda Stone\n2022\nAbstract: Synthetic experiment.\nIntroduction\nWe use methods (1, 2). We extend model3,5. Values include covid-4, 4.14, (4) mm, value3,4 nm, and 2024.'
    refs='References\n'+'\n'.join(f'[{i}] Vale, A. (2020). Synthetic lattice method {i}. 10.99999/context.{i}' for i in range(1,6))
    context_loader.pdf_pages('contexts.pdf',[context_body,refs])
    contexts={context_loader.nodes[e['target']]['doi']:e.get('context',{}).get('excerpt','') for e in context_loader.edges}
    assert '(1, 2)' in contexts['10.99999/context.1'] and '(1, 2)' in contexts['10.99999/context.2']
    assert 'model3,5' in contexts['10.99999/context.3'] and 'model3,5' in contexts['10.99999/context.5']
    assert not contexts['10.99999/context.4']

def v6_regression(root):
    from compile_workspace import compile_workspace
    from tracer_sdk import WorkspaceSDK
    from verified_updates import apply_updates
    from ablation_metrics import compute_tracking_ablation
    inp=root/'v6-input';inp.mkdir();work=root/'v6-work';out=root/'v6-output'
    seed='10.99999/v6.seed'; ref='10.99999/v6.ref'; stub='10.99999/v6.stub'; citer='10.99999/v6.citer'
    pre='10.99999/v6.pre'; journal='10.99999/v6.journal'; supplement='10.99999/v6.supp'; dat='10.99999/v6.dat'
    records=[{'DOI':seed,'title':'Synthetic coastal model seed','year':2020,'author':[{'given':'Ada','family':'Vale'}],
              'relation':{'cites':[{'id':ref,'id-type':'doi'},{'id':stub,'id-type':'doi'}],'is-cited-by':[{'id':citer,'id-type':'doi'}]}},
             {'DOI':ref,'title':'Older independent foundational algorithm','year':1999,'author':[{'given':'Lee','family':'Stone'}]},
             {'DOI':citer,'title':'Later model comparison paper','year':2022},
             {'DOI':journal,'title':'Synthetic versioned calibration method','type':'journal-article'},
             {'DOI':journal,'title':'Synthetic versioned calibration method','year':2021,'authors':['Ada Vale']}]
    write(inp/'records.json',{'message':{'items':records}})
    write(inp/'datacite.json',{'data':[{'attributes':{'doi':dat,'titles':[{'title':'DataCite model paper'}],'creators':[{'givenName':'Ada','familyName':'Vale','affiliation':[{'name':'Example Institute'}]}],'publicationYear':2023,'descriptions':[{'description':'Synthetic model methods'}],
        'relatedIdentifiers':[{'relatedIdentifier':seed,'relationType':'Cites'},{'relatedIdentifier':ref,'relationType':'IsCitedBy'}]}},
        {'attributes':{'doi':pre,'titles':[{'title':'Synthetic versioned calibration method'}],'creators':[{'name':'Ada Vale'}],'publicationYear':2020,'types':{'resourceTypeGeneral':'Preprint'},
        'relatedIdentifiers':[{'relatedIdentifier':journal,'relationType':'IsPreprintOf'},{'relatedIdentifier':supplement,'relationType':'HasSupplement'}]}},
        {'attributes':{'doi':supplement,'titles':[{'title':'Supplementary material to calibration study'}],'relatedIdentifiers':[{'relatedIdentifier':pre,'relationType':'IsSupplementTo'}]}}]})
    write(inp/'scopus.json',{'abstracts-retrieval-response':{'coredata':{'dc:title':'Publisher coastal research','prism:doi':'10.99999/v6.scopus','dc:creator':'Ada Vale','prism:coverDate':'2024-01-01','prism:publicationName':'Example Journal'},
         'bibrecord':{'tail':{'bibliography':{'reference':[{'ref-info':{'ref-title':{'ref-titletext':'Older independent foundational algorithm'}},'ref-fulltext':f'Stone, L. (1999). Older independent foundational algorithm. {ref}'}]}}}}})
    schema={'type':'object','required':['case_id','status','candidates','selected_papers','bespoke_analysis','count'],'properties':{
         'case_id':{'type':'string'},'status':{'enum':['partial','success']},'bespoke_analysis':{'type':'string'},'count':{'type':'integer'},'optional_custom':{'type':'string'},
         'candidates':{'type':'array','items':{'type':'object','properties':{'id':{'type':'string'},'title':{'type':'string'},'network_summary':{'type':'object'}}}},
         'selected_papers':{'type':'array','items':{'type':'object','properties':{'id':{'type':'string'},'title':{'type':'string'}}}}}}
    case={'case_id':'v6-synthetic','seed_doi':seed,'output_contract':schema};case_path=inp/'case.json';write(case_path,case)
    pdf_page=f'Synthetic coastal model seed\nAda Vale\n2020\n{seed}\nAbstract: Synthetic coastal model.\nIntroduction\nReferences\n[1] Stone, L. (1999). Older independent foundational algorithm. {ref}'
    synthetic_pdf(inp/'seed.pdf',[pdf_page])
    from unittest.mock import patch
    with patch.object(Loader,'pdf',lambda self,path,file:self.pdf_pages(file,[pdf_page])):
        facts,e=compile_workspace(case_path,inp/'task.md',inp,work,out)
    report=read(work/'audit_report.json');result=read(out/'result.json')
    assert report['valid'] and not report['completion_ready'] and result['status']=='partial'
    assert {x['path'] for x in report['unmapped_required_paths']}=={'$.bespoke_analysis','$.count'},report
    assert '$.bespoke_analysis' in (work/'review_brief.md').read_text(encoding='utf8')
    assert [x['file'] for x in report['unreviewed_pdf_files']]==['seed.pdf']
    assert not audit({**result,'status':'success'},case,facts,evidence=e,work_dir=work,input_root=inp)['valid']
    nested={'type':'object','required':['candidates'],'properties':{'candidates':{'type':'array','items':{'type':'object','required':['network_summary'],'properties':{'network_summary':{'type':'object'}}}}}}
    nested_meta={}
    nested_result=synthesize_contract_draft(case,nested,facts,e,synthesis_meta=nested_meta)
    assert nested_result['candidates'][0]['network_summary']=={} and any(x['path']=='$.candidates[0].network_summary' for x in nested_meta['unmapped_required_paths'])
    assert 'optional_custom' not in result and all('network_summary' not in c for c in result['candidates'])
    assert all(set(('doi','path','sources','roles','import_status','reason'))<=c.keys() for c in result['candidates'])
    stubrow=next(c for c in result['candidates'] if c['doi']==stub)
    assert stubrow['selection']=='uncertain' and all(c['doi']!=stub for k in ('selected_candidates','selected_papers') for c in result[k])
    id_of=lambda d:next(k for k,n in facts['nodes'].items() if d in n['aliases'])
    edge_set={(x['source'],x['target']) for x in facts['edges']}
    assert {(id_of(seed),id_of(ref)),(id_of(citer),id_of(seed)),(id_of(dat),id_of(seed)),(id_of(ref),id_of(dat)),(id_of('10.99999/v6.scopus'),id_of(ref))}<=edge_set
    assert id_of(pre)==id_of(journal) and id_of(supplement)!=id_of(pre)
    assert all(id_of(supplement) not in pair for pair in edge_set)
    assert facts['nodes'][id_of(journal)]['authors'] and facts['nodes'][id_of(journal)]['year']
    assert facts['nodes'][id_of(dat)]['title']=='DataCite model paper'
    assert any(v['year']==2021 for v in facts['nodes'][id_of(journal)]['versions'])
    # Independent CLI transaction: empty finalize cannot satisfy engagement;
    # then contract overrides alone resolve the required fields and promote.
    import shutil
    override_work=root/'override-only-work';override_out=root/'override-only-output'
    shutil.copytree(work,override_work);shutil.copytree(out,override_out)
    override_file=override_work/'review.json'
    args=['--case',str(case_path),'--work',str(override_work),'--output',str(override_out)]
    apply_cmd=[sys.executable,'-I','-X','utf8',str(Path(__file__).with_name('tracer_sdk.py')),'apply',*args,'--reviews',str(override_file)]
    audit_cmd=[sys.executable,'-I','-X','utf8',str(Path(__file__).with_name('audit_output.py')),*args]
    write(override_file,{})
    subprocess.run(apply_cmd,check=True,capture_output=True)
    subprocess.run(audit_cmd,check=True,capture_output=True)
    empty_report=read(override_work/'audit_report.json')
    assert empty_report['valid'] and not empty_report['has_agent_input'] and not empty_report['completion_ready']
    assert read(override_out/'result.json')['status']=='partial'
    write(override_file,{'reviews':{},'contract_overrides':{'bespoke_analysis':'Source-backed synthetic analysis.','count':0}})
    subprocess.run(apply_cmd,check=True,capture_output=True)
    subprocess.run(audit_cmd,check=True,capture_output=True)
    override_report=read(override_work/'audit_report.json')
    assert override_report['valid'] and override_report['has_agent_input'] and override_report['completion_ready']
    assert read(override_out/'result.json')['status']=='success'
    assert not override_report['unmapped_required_paths'] and read(override_work/'applied_reviews.json')['reviews']=={}
    sdk=WorkspaceSDK(work,out,case_path);review=work/'review.json'
    write(review,{'reviews':{id_of(ref):{'reason':'Reviewed synthetic foundational method.'},id_of(seed):{'reason':'Reviewed source seed PDF.'}}})
    sdk.apply(review)
    report=read(work/'audit_report.json')
    assert report['valid'] and not report['completion_ready'] and read(out/'result.json')['status']=='partial'
    assert not report['unreviewed_pdf_files']
    write(review,{'contract_overrides':{'bespoke_analysis':'A source-backed synthetic comparison.','count':0}})
    sdk.apply(review);result=read(out/'result.json');report=read(work/'audit_report.json')
    assert report['valid'] and report['completion_ready'] and result['status']=='success' and result['count']==0
    assert not report['unmapped_required_paths'] and 'Completion ready: True' in (work/'review_brief.md').read_text(encoding='utf8')
    isolated={**facts,'edges':[edge for edge in facts['edges'] if id_of(seed) not in (edge['source'],edge['target'])]}
    isolated_meta={}
    draft=synthesize_contract_draft(case,schema,isolated,e,reviews={id_of(seed):{'reason':'Reviewed'}},overrides={'bespoke_analysis':'Limited trace','count':0},finalized=True,synthesis_meta=isolated_meta)
    assert draft['status']=='partial' and not isolated_meta['completion_ready']
    rendered_report=(out/'report.md').read_text(encoding='utf8')
    skill=(Path(__file__).resolve().parent.parent/'SKILL.md').read_text(encoding='utf8')
    assert 'cites' in rendered_report and 'Stop reason' in rendered_report
    assert '\u2014' in rendered_report
    assert '\u79bb\u7ebf\u5f15\u6587\u8ffd\u8e2a\u3001\u7248\u672c\u6d88\u6b67\u3001\u79d1\u5b66\u5ba1\u9605\u3001\u589e\u91cf\u5bfc\u5165\u6838\u5bf9\u4e0e\u7cbe\u786e\u5951\u7ea6\u7ec4\u88c5\u3002' in skill
    assert all('??' not in text and ' ? ' not in text for text in (skill,rendered_report))
    sdk.save_result({**result,'status':'partial'})
    assert read(out/'result.json')['status']=='partial'
    before=(out/'result.json').read_bytes()
    write(review,{'contract_overrides':{'count':'invalid'}})
    try:sdk.apply(review)
    except SystemExit as exc:assert exc.code==1
    else:raise AssertionError('Invalid contract accepted')
    assert not read(work/'audit_report.json')['valid'] and (out/'result.json').read_bytes()==before
    # Exact source pointer is checked for quote, even when the quote exists elsewhere.
    patch={'add_verified_edges':[{'citing':seed,'cited':ref,'file':'records.json','locator':'/message/items/2','verbatim_quote':json.dumps(records[0],ensure_ascii=False)}]}
    try:apply_updates(facts,e,patch,work,inp)
    except ValueError as exc:assert 'Quote not verified' in str(exc)
    else:raise AssertionError('Wrong JSON record accepted')
    patch['add_verified_edges'][0]['locator']='$.message.items[0]'
    updated_facts=apply_updates(facts,e,patch,work,inp)
    updated_meta={}
    permissive_case={**case,'output_contract':{'type':'object'}}
    updated_result=synthesize_contract_draft(permissive_case,contract(permissive_case),updated_facts,e,finalized=True,synthesis_meta=updated_meta)
    assert updated_facts['update_history'] and updated_meta['has_agent_input'] and updated_meta['completion_ready'] and updated_result['status']=='success'
    # Bibliographic DOI retains author/year/title; standalone parsed reference can
    # be resolved by pass 2 and the cluster must contain the remapped member.
    loader=Loader(inp,work=work)
    loader.pdf_pages('fixture.pdf',['Synthetic calibration paper\nAda Vale\n2024\nAbstract: Calibration.\nReferences\n[1] Stone, L. (1999). Older independent foundational algorithm. '+ref])
    rawref=next(n for n in loader.nodes.values() if n['doi']==ref)
    assert rawref['title'] and rawref['authors'] and rawref['year']==1999
    loader=Loader(inp,work=work)
    loader.node({'DOI':ref,'title':'Older independent foundational algorithm','authors':['Lee Stone'],'year':1999},loader.anchor('a.json','/0'))
    loader.node({'unstructured':'Stone, L. (1999). Older independent foundational algorithm.'},loader.anchor('b.json','/reference/0'))
    raw=resolve({'nodes':list(loader.nodes.values()),'edges':[],'imports':[],'files':[],'issues':[]},{})
    assert len(raw['nodes'])==1 and len(raw['identity_clusters'][0]['members'])==2
    # Canonical metadata must backfill from a weaker, exact-identifier record.
    loader=Loader(inp,work=work)
    loader.node({'doi':ref,'title':'Older independent foundational algorithm','type':'journal-article'},loader.anchor('a.json','/0'))
    loader.node({'doi':ref,'title':'Older independent foundational algorithm','authors':['Lee Stone'],'year':1999},loader.anchor('b.json','/0'))
    raw=resolve({'nodes':list(loader.nodes.values()),'edges':[],'imports':[],'files':[],'issues':[]},{})
    node=next(iter(raw['nodes'].values()))
    assert node['year']==1999 and node['authors']==['Lee Stone'] and node['field_sources']['year']['file']=='b.json'
    # A merged canonical edge may have both structured and PDF raw endpoints.
    versions=lambda d,r:{'doi':d,'raw_id':r,'identifiers':{}}
    combo={'nodes':{'S':{'doi':'s','versions':[versions('s','s1'),versions('sp','s2')]},'T':{'doi':'t','versions':[versions('t','t1')]}},
           'edges':[{'source':'S','target':'T','evidence':[{'file':'a.json','locator':'/0'},{'file':'a.pdf','locator':'page:1'}],
                     'raw_pairs':[['s2','t1'],['s1','t1']], 'raw_support':[{'pair':['s2','t1'],'evidence':[{'file':'a.json','locator':'/0'}]},{'pair':['s1','t1'],'evidence':[{'file':'a.pdf','locator':'page:1'}]}]}]}
    counts=compute_tracking_ablation(combo,{'seeds':[{'id':'S'}],'traces':[{'layers':[{}]}]})
    assert counts['stage_1hop_structured']['works']==0 and counts['pdf_and_unstructured_gain']['works']==1

def main():
    with tempfile.TemporaryDirectory() as tmp:
        v5_regression(Path(tmp))
        v6_regression(Path(tmp))
        root=Path(tmp);inp=root/"input";work=root/"work";out=root/"output";inp.mkdir()
        v4_regression(root)
        release_regression(root)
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
        assert not (out/'result.json').exists()  # extraction alone never publishes an incomplete shell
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
        assert read(work/'audit_report.json')['valid'],read(work/'audit_report.json')
        assert all(d["abstract"] for d in facts["pdf_digest"])
        assert sum((work/d["text_file"]).stat().st_size for d in facts["pdf_digest"])>300000
        assert len(facts["pdf_digest"])==9
        assert facts["pdf_label_discrepancies"],facts["pdf_digest"]
        assert "Label vs PDF Discrepancies" in (work/"fact_pack.md").read_text(encoding="utf-8")
        review_brief=(work/'review_brief.md').read_text(encoding='utf-8')
        assert 'PDF ' in review_brief and 'metadata ' in review_brief
        assert all(d['text_file'] in review_brief for d in facts['pdf_digest'])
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
        for filename in ("fact_pack.md","citation_brief.md","review_brief.md"):assert (work/filename).stat().st_size<=8192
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
