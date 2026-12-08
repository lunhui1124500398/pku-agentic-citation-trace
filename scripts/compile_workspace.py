"""Compile offline inputs and publish a verified complete draft in one command."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse, json
from extract_fact_pack import extract
from contract_tools import read, write
from run_citation_engine import run

def compile_workspace(case,task,input_root,work,output,config=None):
    facts=extract(case,task,input_root,work,output)
    info=read(case,{})
    task_text=task.read_text(encoding='utf-8-sig') if task.is_file() else ''
    if 'lineage.svg' in task_text.lower() or 'diagram' in task_text.lower():info={**info,'requested_diagram':task_text[:1000]}
    evidence=run(work,output,config,info,input_root=input_root)
    return facts,evidence

def main():
    p=argparse.ArgumentParser()
    for name,default in [('case','/input/case.json'),('task','/input/task.md'),('input-root','/input'),('work','/app/work'),('output','/app/output')]:p.add_argument('--'+name,type=Path,default=Path(default))
    p.add_argument('--config',type=Path)
    a=p.parse_args(); _,e=compile_workspace(a.case,a.task,a.input_root,a.work,a.output,a.config)
    report=read(a.work/'audit_report.json',{})
    print(json.dumps({'network':e['network_summary'],'draft_audit':report},ensure_ascii=False))
    if not (a.output/'result.json').exists():raise SystemExit(1)
if __name__=='__main__':main()
