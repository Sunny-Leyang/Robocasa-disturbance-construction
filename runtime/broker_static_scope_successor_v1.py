"""Compose the already prepared v12 Static scope with the current authority broker."""
import hashlib
import importlib.util
from pathlib import Path

PARENT=Path('/data/rpcl/rpcl_candle_formal_admission_20261123_v1/lease_ticket_resident_candle_authority_v3.py')
PARENT_SHA='78e60d78683c50b57faa6cdb91fa9a23dd9168a5bce018624a606252c18b035c'

FROZEN_STATIC = {'/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_restock_ep67_e647_v1/STATIC_PROBE_SPEC.json': {'spec_sha': '0d0ea7b78af46b4471f15b17bb7e4e099c67826c7663c035964b02a4413ba979', 'family': 'D1', 'task': 'RestockBowls', 'episode': 67, 'event': 647}, '/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_restock_ep25_e694_v1/STATIC_PROBE_SPEC.json': {'spec_sha': '64e76360cd7af2f434e662aae6c966c39c10f6e679856ba06703c50af41b809f', 'family': 'D1', 'task': 'RestockBowls', 'episode': 25, 'event': 694}, '/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_washing_ep30_e213_v1/STATIC_PROBE_SPEC.json': {'spec_sha': 'a48df679798930fa49455358c6ba283be6be0b0af5c3a006ebf21ca9537c9449', 'family': 'D4', 'task': 'ReturnWashingSupplies', 'episode': 30, 'event': 213}, '/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_washing_ep18_e1049_v1/STATIC_PROBE_SPEC.json': {'spec_sha': '3d4ef1551e0a83a62dee164db055b55ecce7eee181201cffcfc678945dbd2f89', 'family': 'D4', 'task': 'ReturnWashingSupplies', 'episode': 18, 'event': 1049}}

def attach(prior):
    original=prior.allowed_static
    def allowed(path,spec,digest):
        expected=FROZEN_STATIC.get(str(Path(path).resolve()))
        if expected is not None:
            if (digest!=expected['spec_sha'] or
                hashlib.sha256(Path(path).read_bytes()).hexdigest()!=digest or
                any(spec.get(k)!=expected[k] for k in ('family','task','episode','event')) or
                spec.get('purpose')!='TRAIN_FEASIBILITY' or
                len(spec.get('phases',[]))!=1 or spec['phases'][0].get('phase')!='static'):
                raise ValueError('EXACT_FROZEN_STATIC_SCOPE_CHANGED')
            # Only exact scope membership; all enclosing authority gates remain.
            return True
        return original(path,spec,digest)
    prior.allowed_static=allowed
    return prior

def load_authority():
    if hashlib.sha256(PARENT.read_bytes()).hexdigest()!=PARENT_SHA:
        raise ValueError('AUTHORITY_BROKER_CHANGED')
    s=importlib.util.spec_from_file_location('pinned_current_authority',PARENT)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    old=m.load_parent
    m.load_parent=lambda:attach(old())
    return m

if __name__=='__main__':load_authority().main()
