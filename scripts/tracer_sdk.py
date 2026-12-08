"""Transactional scientific review and bespoke contract assembly."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse, json, copy
from contract_tools import read, write, contract, synthesize_contract_draft, publish_if_valid, report_markdown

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
        report=publish_if_valid(result_dict,self.case,self.facts,self.evidence,self.work_dir,self.output,report_md,input_root=self.input_root)
        print(json.dumps(report,ensure_ascii=False))
        if not report['valid']:raise SystemExit(1)
        marker=self.work_dir/'initial_draft.json'
        if marker.exists():marker.unlink()
        return report
    def apply(self,review_file):
        update=read(review_file)
        if not isinstance(update,dict):raise ValueError('Reviews must be a JSON object')
        saved=read(self.work_dir/'applied_reviews.json',{})
        reviews=saved.get('reviews',{})
        for k,v in {**update.get('decisions',{}),**update.get('reviews',{})}.items():
            ref=self._id(k);reviews[ref]={**reviews.get(ref,{}),**(v if isinstance(v,dict) else {'decision':v})}
        overrides={**saved.get('contract_overrides',{}),**update.get('contract_overrides',{})}
        notes=list(dict.fromkeys(saved.get('uncertainty_notes',[])+update.get('uncertainty_notes',[])))
        report_notes=update.get('report_notes',saved.get('report_notes',''))
        result=synthesize_contract_draft(self.case,contract(self.case),self.facts,self.evidence,reviews,overrides)
        for key in ('uncertainty','limitations','omissions','uncertainty_notes'):
            if isinstance(result.get(key),list):result[key]+= [n for n in notes if n not in result[key]]
        self.save_result(result,report_markdown(self.facts,self.evidence,reviews,report_notes+'\n'+'\n'.join(notes)))
        write(self.work_dir/'applied_reviews.json',{'reviews':reviews,'contract_overrides':overrides,'uncertainty_notes':notes,'report_notes':report_notes})
        return result

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['apply']);p.add_argument('--reviews',type=Path)
    for k,v in [('work','/app/work'),('output','/app/output'),('case','/input/case.json')]:p.add_argument('--'+k,default=v)
    a=p.parse_args();WorkspaceSDK(a.work,a.output,a.case).apply(a.reviews or Path(a.work)/'reviews.json')
if __name__=='__main__':main()
