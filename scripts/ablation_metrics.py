"""Deterministic discovery counts for the retained case graph."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

def compute_tracking_ablation(facts, evidence):
    seeds={s['id'] for s in evidence['seeds']}
    def unstructured(a):
        return Path(a['file']).suffix.lower() in ('.pdf','.txt') or a.get('unstructured_reference',False) or 'unstructured' in a['locator']
    def review(a):return a.get('verified_review',False)
    edges=facts['edges'];limit=max((len(t['layers']) for t in evidence['traces']),default=1)
    original=[e for e in edges if any(not review(a) for a in e['evidence'])]
    structured=[e for e in original if any(not unstructured(a) and not review(a) for a in e['evidence'])]
    # Group duplicate mentions of the same publication but keep distinct
    # preprint/journal identities apart for the pre-merge counterfactual.
    raw_to_version={};version_to_work={}
    for cid,n in facts['nodes'].items():
        for v in n['versions']:
            key=v['doi'] or next((k+':'+x for k,x in v['identifiers'].items()),None) or v['raw_id']
            raw_to_version[v['raw_id']]=key;version_to_work[key]=cid
    start=set()
    for cid in seeds:
        n=facts['nodes'][cid];version=n['versions'][0] if n['versions'] else None
        key=n['doi'] or (raw_to_version.get(version['raw_id']) if version else None)
        if key:start.add(key)
    def pairs(items,canonical=False,structured_only=False):
        if canonical:return {(e['source'],e['target']) for e in items}
        return {(raw_to_version[a],raw_to_version[b]) for e in items for support in e.get('raw_support',[]) if any(not review(anchor) and (not structured_only or not unstructured(anchor)) for anchor in support['evidence']) for a,b in [support['pair']] if a in raw_to_version and b in raw_to_version}
    def reach(links,initial,hops):
        found=set()
        for s in initial:
            for direction in (0,1):
                front={s};seen={s}
                for _ in range(hops):
                    front={p[1-direction] for p in links if p[direction] in front}-seen;seen|=front
                found|=seen
        return found-initial
    def mapped(keys):return {version_to_work[k] for k in keys if k in version_to_work}-seeds
    baseline=mapped(reach(pairs(structured,structured_only=True),start,1))
    multi=mapped(reach(pairs(structured,structured_only=True),start,limit))|baseline
    unstructured_works=mapped(reach(pairs(original),start,limit))|multi
    canonical=reach(pairs(original,True),seeds,limit)|unstructured_works
    recovered=[e for e in original if e not in structured]
    raw=sum(len(n['versions']) for n in facts['nodes'].values())
    merged=[n for n in facts['nodes'].values() if len(n['versions'])>1]
    links=pairs(original,True)
    incoming={k:{a for a,b in links if b==k} for k in facts['nodes']}
    outgoing={k:{b for a,b in links if a==k} for k in facts['nodes']}
    direct=reach(links,seeds,1)
    parallel={k for k in facts['nodes'] if k not in direct|seeds and any(incoming[k]&incoming[s] or outgoing[k]&outgoing[s] for s in seeds)}
    history=facts.get('update_history',[])
    return {'stage_1hop_structured':{'works':len(baseline)},
            'multihop_gain':{'works':len(multi-baseline)},
            'pdf_and_unstructured_gain':{'edges':len(recovered),'works':len(unstructured_works-multi)},
            'entity_version_merge_gain':{'duplicate_records':raw-len(facts['nodes']),'clusters':len(merged),'cross_version_bridges':len(canonical-unstructured_works)},
            'parallel_cocitation_coupling_gain':{'works':len(parallel-canonical)},
            'verified_review_update_gain':{k:sum(x.get('operation')==k and x.get('added',True) for x in history) for k in ('add_nodes','add_verified_edges','merge_works','set_import_state')}}
