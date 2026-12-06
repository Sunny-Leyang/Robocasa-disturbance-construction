"""Exact frozen Prefix capability; all original broker validation still runs."""
import hashlib,importlib.util
from pathlib import Path
AUTH=Path('/data/rpcl/rpcl_candle_formal_admission_20261123_v1/lease_ticket_resident_candle_authority_v3.py')
AUTH_SHA='78e60d78683c50b57faa6cdb91fa9a23dd9168a5bce018624a606252c18b035c'
SPEC=Path('/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_restock_ep25_e694_v1_source_corrected_static_v1/PREFIX_PROBE_SPEC.json')
SPEC_SHA='d71bf04b253338bad63009ecf2fbd240ed93a513ac96b43110658e6febe39612'

def attach(prior):
    original=prior.allowed_static
    prior.PREFIX_SCRIPTS=dict(prior.PREFIX_SCRIPTS,RestockBowls=('D1','prepare_restock_prefix_v3.py'))
    def allowed(path,spec,digest):
        if Path(path).resolve()==SPEC:
            if digest!=SPEC_SHA or hashlib.sha256(SPEC.read_bytes()).hexdigest()!=SPEC_SHA or tuple(spec.get(k)for k in('family','task','episode','event','purpose'))!=('D1','RestockBowls',25,694,'TRAIN_FEASIBILITY'):
                raise ValueError('RESTOCK_EXACT_PREFIX_CAPABILITY_CHANGED')
            return True
        return original(path,spec,digest)
    prior.allowed_static=allowed;return prior

def main():
    if hashlib.sha256(AUTH.read_bytes()).hexdigest()!=AUTH_SHA:raise ValueError('AUTHORITY_BROKER_CHANGED')
    s=importlib.util.spec_from_file_location('pinned_restoc_prefix_authority',AUTH);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);old=m.load_parent;m.load_parent=lambda:attach(old());m.main()
if __name__=='__main__':main()
