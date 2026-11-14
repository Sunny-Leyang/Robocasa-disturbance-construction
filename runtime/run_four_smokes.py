"""One serial smoke per previously verified source; no accepted-set writes."""
import hashlib
import json
from pathlib import Path
import shutil
import time
import traceback

import h5py
import numpy as np

from rpcl_batch_orchestrator import Ledger, STAGES, admit_frozen, advance_frozen, fingerprint
from rpcl_generation_v2 import sha256, verify_source
from rpcl_v2_artifacts import metadata

base=Path('/data/rpcl')
scope=base/'v2_orchestrator_smokes_20261104'
stage=base/'v2_orchestrator_staging_20261104'
code=Path(__file__).resolve().parent
r4=Path('/workspace/data_construction/rpcl_v2_physical_20261104_r4')
registry='/workspace/robocasa/robocasa/utils/dataset_registry.py'
catalog=r4/'readiness_live/engineering_source_catalog.json'
ledger=Ledger(scope/'ledger')
cases=[
 ('D1',base/'d1_composite/v2_kettle_single_20261104_seed42','KettleBoiling','counter_1_left_group_1_top_left_1',203),
 ('D2',base/'v2_d2_store_single_seed42_20261104','StoreLeftoversInBowl','island_island_group_top_2',170),
 ('D3',base/'d3_level1/v2_steam_single_20261104_seed42','SteamInMicrowave','counter_1_main_group_1_top_left_2',210),
 ('D4',base/'v2_d4_stack_single_seed42_20261104','StackBowlsCabinet',None,130),
]
runtime={str(p):sha256(p) for p in code.glob('*.py')}
for path in (code/'rpcl_v2_policy.json', Path('/workspace/data_construction/d3_streaming_io.py'),
             Path('/workspace/data_construction/d3_mesh_anchor_adapter_20261022/d3_collision_mesh_geometry.py')):
    runtime[str(path)]=sha256(path)
assert ledger.accepted_count()==0

def evidence(path):
    return dict(path=str(path),sha256=sha256(path))

for family,root,task,support,event in cases:
    t=time.monotonic()
    job=None
    phase='preflight'
    try:
        old=root/'test_contract.json'
        original=json.loads(old.read_text())
        cat=root/'source_catalog.json' if family=='D4' else catalog
        pin=verify_source(original['source_root'],0,cat,registry)
        assert pin['catalog_sha256']==original['catalog_sha256'] and pin['task']==task
        full=root/task/'episode_000000.hdf5'
        with h5py.File(full,'r') as h:
            md=metadata(h)
        v=md['generation_protocol_v2']
        assert v['test_contract_sha256']==sha256(old) and v['plan']['event_transition']==event
        assert v['plan']['family']==family and original['event_transition']==event
        source=dict(root=pin['root'],catalog=str(cat),registry=registry,
                    catalog_sha256=pin['catalog_sha256'],task=task)
        cfg=dict(worker=str(code/'rpcl_batch_worker.py'),worker_sha256=sha256(code/'rpcl_batch_worker.py'),
            runtime_files=runtime,max_frames=pin['episode_metadata']['length'],timeout_seconds=480,
            reserved_bytes=2*1024**3,low_watermark_bytes=10*1024**3,
            renderer='egl',camera='robot0_agentview_right',fps=20,pre=8,post=8,
            legacy_label_duration=16,max_event_source_state_l2=.09)
        with np.load(Path(pin['root'])/'extras/episode_000000/states.npz',allow_pickle=False) as data:
            state_sha=hashlib.sha256(data['states'][event].tobytes()).hexdigest()
        journal=full.with_suffix('.telemetry.jsonl')
        contract=dict(binding=dict(family=family,catalog_sha256=source['catalog_sha256'],root=pin['root'],
                       episode=0,event=event,seed=42,execution_sha256=fingerprint(cfg)),
                      evidence=[evidence(old),evidence(journal),evidence(root/'review/review_manifest.json')],
                      source_event_state_sha256=state_sha,mutation=original['mutation'],
                      role=original['physical_role'],object_bodies=original['object_bodies'],
                      subtask=v['plan']['official_subtask_name'])
        if family!='D4':
            actual=np.linalg.norm(np.asarray(md['event']['pre_qpos'][:3])-
                                  np.asarray(original['mutation']['absolute_position']))
            contract.update(support_geom=support,min_displacement_m=float(actual-.005),
                            max_displacement_m=float(actual+.005))
        if family=='D1':
            native=base/'d1_composite/v2_pretrain_native_scandir_20261104/source_bound_certificate.json'
            contract['native_certificate']=evidence(native)
        if family=='D2':
            contract.update(receiver='bowl',received_object='vegetable')
        if family=='D3':
            contract.update(obstacle='distr_counter_1',task_critical_objects=['bowl','vegetable'])
        if family=='D4':
            contract.update(access_joint=original['mutation']['joint_name'],held_object='bowl2',
                sweep_evidence=evidence(journal),online_gate=dict(axis=[0,0,1],initial_angle_min=1.4,
                    initial_angle_max=1.57,camera_rule=original['online_gate']['camera_rule']))
        execution_id=f'{family.lower()}_orchestrator_smoke_seed42_20261104'
        spec=dict(execution_id=execution_id,rollout_id=execution_id,output=str(ledger.root/family),
                  approved_archive=str(ledger.root/'approved'/family),family=family,event=event,
                  episode=0,seed=42,execution=cfg,source=source,physical_contract=contract)
        trust={fingerprint(contract)}
        # User's one-per-family engineering run scope; no independent QA authority.
        plan=admit_frozen(spec,trust)
        with (scope/f'{family}_frozen_job.json').open('x') as f:
            json.dump(dict(spec=spec,engineering_smoke_contract_sha256=next(iter(trust)),plan=plan),f,indent=2)
        job=ledger.register(spec,admit=lambda value:admit_frozen(value,trust))
        print(json.dumps(dict(family=family,job=job,status='START',event=event)),flush=True)
        for phase in STAGES:
            artifacts=advance_frozen(ledger,job,phase,trusted_contracts=trust,allow_real=True,max_attempts=1)
            print(json.dumps(dict(family=family,phase=phase,status='VERIFIED',artifacts=artifacts)),flush=True)
        print(json.dumps(dict(family=family,status='PENDING_INDEPENDENT_QA',seconds=time.monotonic()-t)),flush=True)
    except Exception as exc:
        print(json.dumps(dict(family=family,phase=phase,status='FAILED',error=str(exc),job=job,
                              attempts=ledger.attempts(job) if job else [])),flush=True)
        traceback.print_exc()
assert ledger.accepted_count()==0
print('SMOKES_FINISHED accepted=0',flush=True)
