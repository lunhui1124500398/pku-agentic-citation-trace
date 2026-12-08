"""Transactional scientific review and bespoke contract assembly."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse, json, copy, tempfile, shutil, os
from contract_tools import read, write, contract, synthesize_contract_draft, publish_if_valid, report_markdown, completion_diagnostics, remaining_placeholders, schema_properties

def atomic_write_bytes(dst,data):
    dst.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=dst.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(data)
        os.replace(tmp,dst)
    finally:
        Path(tmp).unlink(missing_ok=True)

def atomic_copy(src,dst):
    atomic_write_bytes(dst,src.read_bytes())

class WorkspaceSDK:
    def __init__(self,work='/app/work',output='/app/output',case='/input/case.json'):
        self.work_dir=Path(work); self.output=Path(output);self.case=read(case)
        self.input_root=Path(case).parent
        self.facts=read(self.work_dir/'facts.json');self.evidence=read(self.work_dir/'citation_evidence.json')
        if any(x is None for x in (self.case,self.facts,self.evidence)):raise ValueError('Compile workspace first')
        self.alias={}
        for k,n in self.facts['nodes'].items():
            for x in [k,n['doi'],*n['aliases']]:
                if x:self.alias.setdefault(str(x).lower(),set()).add(k)
        for n in self.evidence['seeds']+self.evidence['candidates']:self.alias[n['short_id'].lower()]={n['id']}
    def _id(self,ref):
        if isinstance(ref,dict):ref=ref.get('id',ref.get('work_id',ref.get('doi')))
        matches=self.alias.get(str(ref).lower(),set())
        if len(matches)!=1:raise KeyError(f'Unknown or ambiguous work: {ref}')
        return next(iter(matches))
    def draft_result(self):return synthesize_contract_draft(self.case,contract(self.case),self.facts,self.evidence)
    def seed(self,ref):
        k=self._id(ref)
        return next(({**self.work(k),**s} for s in self.evidence['seeds'] if s['id']==k),None)
    def work(self,ref):return copy.deepcopy(self.facts['nodes'][self._id(ref)])
    def candidates(self):return [{**self.work(n['id']),**copy.deepcopy(n)} for n in self.evidence['candidates']]
    def edge(self,citing,cited):return next((copy.deepcopy(e) for e in self.facts['edges'] if e['source']==self._id(citing) and e['target']==self._id(cited)),None)
    def edges(self):return copy.deepcopy(self.facts['edges'])
    def path(self,seed,target,direction='any'):
        paths=self.evidence['paths'] if direction in ('any','mixed') else self.evidence['directed_paths']
        return next((copy.deepcopy(p) for p in paths if p['seed']==self._id(seed) and p['target']==self._id(target) and (direction in ('any','mixed') or p['direction']==direction)),None)
    def clusters(self):return copy.deepcopy(self.facts['identity_clusters'])
    def ambiguous_pairs(self):return copy.deepcopy(self.facts.get('ambiguous_identity_pairs',[]))
    def import_state(self,ref):return copy.deepcopy(self.facts['local_import_state'][self._id(ref)])
    def discrepancies(self):return copy.deepcopy(self.facts['pdf_label_discrepancies'])
    def save_result(self,result_dict,report_md=None):
        old=read(self.work_dir/'synthesis_meta.json',{})
        saved=read(self.work_dir/'applied_reviews.json',{})
        pending=remaining_placeholders(result_dict,old)
        reviews=saved.get('reviews',{})
        custom_saved=True
        has_agent_input=bool(reviews or saved.get('contract_overrides') or self.facts.get('update_history') or custom_saved)
        meta=completion_diagnostics(self.facts,self.evidence,reviews,True,pending,custom_saved,has_agent_input=has_agent_input)
        if result_dict.get('status') in ('success','complete','completed','ok','done') and not meta['completion_ready']:
            options=schema_properties(contract(self.case),contract(self.case)).get('status',{}).get('enum')
            partial=next((x for x in ('partial','incomplete','partial_success') if options is None or x in options),None)
            if partial:result_dict={**result_dict,'status':partial}
        if 'case_id' not in result_dict and contract(self.case).get('additionalProperties') is not False:
            candidate={**result_dict,'case_id':self.facts['case_id']}
            from contract_tools import validate_schema
            if not validate_schema(candidate,contract(self.case)):result_dict=candidate
        if report_md is None:
            authored=dict(reviews)
            for key in ('seeds','candidates','selected_candidates','selected_papers'):
                for row in result_dict.get(key,[]) if isinstance(result_dict.get(key),list) else []:
                    if not isinstance(row,dict):continue
                    try:cid=self._id(row)
                    except KeyError:continue
                    selected={k:row[k] for k in ('reason','summary','scientific_role','decision','selection') if k in row}
                    if selected:authored[cid]={**authored.get(cid,{}),**selected}
            report_md=report_markdown(self.facts,self.evidence,authored,status=result_dict.get('status','partial'),unmapped=pending)
        report=publish_if_valid(result_dict,self.case,self.facts,self.evidence,self.work_dir,self.output,report_md,input_root=self.input_root,synthesis_meta=meta)
        if report['valid']:
            from run_citation_engine import write_review_brief
            write_review_brief(self.work_dir,self.facts,self.evidence,meta)
        print(json.dumps(report,ensure_ascii=False))
        if not report['valid']:raise SystemExit(1)
        marker=self.work_dir/'initial_draft.json'
        if marker.exists():marker.unlink()
        return report
    def apply(self,review_file):
        update=read(review_file) if review_file is not None else {}
        if not isinstance(update,dict):raise ValueError('Reviews must be a JSON object')
        saved=read(self.work_dir/'applied_reviews.json',{})
        from verified_updates import apply_updates
        from run_citation_engine import run, SEED_KEYS, write_review_brief
        facts=apply_updates(self.facts,self.evidence,update.get('verified_updates',update.get('graph_patches',{})),self.work_dir,self.input_root)
        reviews=saved.get('reviews',{})
        changes=[]
        def review_map(value):
            if isinstance(value,list):return {x.get('id',x.get('work_id',x.get('short_id',x.get('doi')))):{k:v for k,v in x.items() if k not in ('id','work_id','short_id','doi')} for x in value}
            return value
        for k,v in {**review_map(update.get('decisions',{})),**review_map(update.get('reviews',{}))}.items():
            try:ref=self._id(k)
            except KeyError:ref=k
            matches=[cid for cid,n in facts['nodes'].items() if str(ref).lower() in {str(x).lower() for x in [cid,n['doi'],*n['aliases']]}]
            if len(matches)!=1:raise ValueError(f'Unknown or ambiguous reviewed work: {k}')
            ref=matches[0];reviews[ref]={**reviews.get(ref,{}),**(v if isinstance(v,dict) else {'decision':v})}
            changes.append({'operation':'review','work_id':ref})
        overrides={**saved.get('contract_overrides',{}),**update.get('contract_fields',{}),**update.get('contract_overrides',{})}
        notes=list(dict.fromkeys(saved.get('uncertainty_notes',[])+update.get('uncertainty_notes',[])))
        report_notes=update.get('report_notes',saved.get('report_notes',''))
        changes=[{'operation':'extract'},{'operation':'trace'}]+facts.get('update_history',[])+saved.get('changes',[])+changes+[{'operation':'finalize'}]
        with tempfile.TemporaryDirectory(dir=self.work_dir) as tmp:
            stage=Path(tmp);out=stage/'output';out.mkdir()
            for name in ('source_paths.json','trace_config.json'):
                if (self.work_dir/name).exists():shutil.copyfile(self.work_dir/name,stage/name)
            if 'set_seeds' in update.get('verified_updates',update.get('graph_patches',{})):
                config={k:v for k,v in read(stage/'trace_config.json',{}).items() if k not in SEED_KEYS};config['seeds']=facts['detected_seeds'];write(stage/'trace_config.json',config)
            if (self.work_dir/'pdf_texts').exists():shutil.copytree(self.work_dir/'pdf_texts',stage/'pdf_texts')
            write(stage/'facts.json',facts)
            evidence=run(stage,out,case=self.case,input_root=self.input_root,publish=False)
            meta={}
            result=synthesize_contract_draft(self.case,contract(self.case),facts,evidence,reviews,overrides,finalized=True,change_records=changes,synthesis_meta=meta)
            for key in ('uncertainty','limitations','omissions','uncertainty_notes'):
                if isinstance(result.get(key),list):result[key]+= [n for n in notes if n not in result[key]]
            report=publish_if_valid(result,self.case,facts,evidence,stage,out,report_markdown(facts,evidence,reviews,report_notes+'\n'+'\n'.join(notes),result.get('status','partial'),meta['unmapped_required_paths']),input_root=self.input_root,synthesis_meta=meta)
            print(json.dumps(report,ensure_ascii=False))
            if not report['valid']:
                write(self.work_dir/'audit_report.json',report)
                raise SystemExit(1)
            write_review_brief(stage,facts,evidence,meta)
            write(stage/'applied_reviews.json',{'reviews':reviews,'contract_overrides':overrides,'uncertainty_notes':notes,'report_notes':report_notes,'changes':[x for x in changes if x['operation']=='review']})
            targets=[(p,self.output/p.name) for p in out.iterdir()]+[(stage/n,self.work_dir/n) for n in ('facts.json','citation_evidence.json','audit_report.json','citation_brief.md','review_brief.md','citation_lineage.svg','applied_reviews.json','trace_config.json','synthesis_meta.json') if (stage/n).exists()]
            previous={dst:dst.read_bytes() if dst.exists() else None for _,dst in targets}
            try:
                for src,dst in targets:atomic_copy(src,dst)
            except OSError:
                for dst,data in previous.items():
                    if data is None:dst.unlink(missing_ok=True)
                    else:atomic_write_bytes(dst,data)
                raise
        (self.work_dir/'initial_draft.json').unlink(missing_ok=True)
        self.facts=facts; self.evidence=evidence
        self.alias={}
        for k,n in facts['nodes'].items():
            for x in [k,n['doi'],*n['aliases']]:
                if x:self.alias.setdefault(str(x).lower(),set()).add(k)
        for n in evidence['seeds']+evidence['candidates']:self.alias[n['short_id'].lower()]={n['id']}
        return result

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['apply','finalize']);p.add_argument('--reviews',type=Path)
    for k,v in [('work','/app/work'),('output','/app/output'),('case','/input/case.json')]:p.add_argument('--'+k,default=v)
    a=p.parse_args();review=a.reviews or next((Path(a.work)/n for n in ('review.json','reviews.json','agent_review.json') if (Path(a.work)/n).is_file()),None)
    if review is None and a.command=='apply':p.exit(1,'Missing review.json\n')
    try:WorkspaceSDK(a.work,a.output,a.case).apply(review)
    except (ValueError,KeyError,IndexError,TypeError,OSError) as exc:
        diagnostics=read(Path(a.work)/'audit_report.json',{})
        write(Path(a.work)/'audit_report.json',{**diagnostics,'valid':False,'completion_ready':False,'errors':[{'path':'$','error':str(exc)}]})
        p.exit(1,str(exc)+'\n')
if __name__=='__main__':main()
