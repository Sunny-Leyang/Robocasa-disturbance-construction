"""Continue previously verified D3 source inventory, one new Parent per CPU cycle."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import time

HOME=Path('/data/rpcl/rpcl_task_admission_resident_20261117_v1')
CODE=Path('/data/rpcl/rpcl_task_admission_20261117_v1/code')
CASES=CODE.parent/'cases'
OUT=HOME/'first_task_saved_supply_v3'


def feed():
    sys.path[:0]=[str(HOME),str(CODE)]
    import lease_ticket_task_first_v1_10_load53 as lease
    import task_first_policy as policy
    policy.verify_entry()
    split=json.loads((policy.HOME/'split_draft_v4/SPLIT_ASSIGNMENT_DRAFT.taskfirst_v1.json').read_bytes())
    quota=json.loads((lease.SERVICE/'quota.json').read_bytes())
    if 'AlcoholServingPrep' in quota['approved_tasks']['D3'] or split['global_task_assignments'].get('AlcoholServingPrep')!='train':
        return dict(status='NO_MISSING_ALCOHOL_TRAIN_TASK')
    OUT.mkdir(exist_ok=True)
    with sqlite3.connect(HOME/'admission.sqlite3',timeout=4) as db:
        capacity_full=db.execute("SELECT count(*) FROM candidate WHERE family='D3' AND task='AlcoholServingPrep' AND status IN ('READY_STATIC','READY_PREFIX','READY_FULL','LEASE_IN_FLIGHT')").fetchone()[0]>=2
        seen={row[0] for row in db.execute("SELECT episode FROM candidate WHERE task='AlcoholServingPrep'")}
    loader=importlib.util.spec_from_file_location('existing_mesh_revision',CODE/'revise_d3_mesh_height_taskfirst_v1.py')
    revision=importlib.util.module_from_spec(loader);loader.loader.exec_module(revision)
    with sqlite3.connect(HOME/'admission.sqlite3',timeout=4) as db:
        failed=db.execute("""SELECT spec,lease FROM candidate
            WHERE task='AlcoholServingPrep' AND status='STATIC_REJECTED_OR_INTERRUPTED'
            ORDER BY updated DESC""").fetchall()
    for spec_path,lease_path in failed:
        case=Path(spec_path).parent
        outcome=OUT/(case.name+'.revision.json')
        if outcome.exists() or 'meshheight_v1' in case.name:
            continue
        try:
            packet=revision.prepare(case,Path(lease_path)/'RESULT.json',False)
            request=Path(packet['path'])
            _,spec,phase=lease.verify(request,packet['sha256'])
            ident=spec['resident_proposal_fingerprint']
            with sqlite3.connect(HOME/'admission.sqlite3',timeout=5) as db:
                db.execute('BEGIN IMMEDIATE')
                exists=db.execute('SELECT 1 FROM candidate WHERE id=?',(ident,)).fetchone()
                if not exists:
                    db.execute("""INSERT INTO candidate(id,family,task,parent,episode,event,status,spec,spec_sha,updated)
                     VALUES(?,?,?,?,?,?,?,?,?,?)""",(ident,'D3','AlcoholServingPrep',packet['parent'],spec['episode'],
                     spec['event'],'READY_STATIC',str(request),packet['sha256'],time.time()))
            result=dict(status='MEASURED_HEIGHT_REVISION_FROZEN',episode=spec['episode'],event=spec['event'],
                        source_result=str(case/'static/result.json'),id=ident,already_enqueued=bool(exists),
                        threshold_changes=False,world_z_correction_m=packet['world_z_correction_m'])
        except (ValueError,AssertionError,KeyError,OSError) as error:
            result=dict(status='NO_SAFE_MEASURED_HEIGHT_REVISION',case=str(case),reason=str(error))
        with outcome.open('x') as stream:json.dump(result,stream,indent=2)
        if result['status']=='MEASURED_HEIGHT_REVISION_FROZEN' and not result['already_enqueued']:
            return result
    if capacity_full:
        return dict(status='QUALITY_BUFFER_FULL')
    proposals=[]
    for path in sorted((HOME/'scan').glob('D3_AlcoholServingPrep_*_8628c1df.json')):
        for row in json.loads(path.read_bytes()).get('candidates',[]):
            episode=row['source_episode']
            if episode in seen or (OUT/f'parent_{episode:06d}.json').exists():
                continue
            proposals.append((row['candidate_event']['frame'],row['estimated_rollout_length'],episode,path,row))
    if not proposals:
        return dict(status='SAVED_PARENT_INVENTORY_EXHAUSTED')
    _,_,episode,scan,candidate=min(proposals,key=lambda x:x[:3])
    loader=importlib.util.spec_from_file_location('original_alcohol_preparer',CODE/'prepare_alcohol_static_taskfirst_v1.py')
    module=importlib.util.module_from_spec(loader);loader.loader.exec_module(module)
    case=CASES/f"firsttask_alcohol_ep{episode}_e{candidate['candidate_event']['frame']}_v1"
    try:
        packet=module.prepare(scan,candidate['proposal_fingerprint'],case)
        spec=json.loads(Path(packet['path']).read_bytes())
        lease.verify(Path(packet['path']),packet['sha256'])
        assert policy.task_allowed(spec)
        ident=spec['resident_proposal_fingerprint']
        with sqlite3.connect(HOME/'admission.sqlite3',timeout=5) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("""INSERT OR IGNORE INTO candidate
              (id,family,task,parent,episode,event,status,spec,spec_sha,updated)
              VALUES(?,?,?,?,?,?,?,?,?,?)""",(ident,'D3','AlcoholServingPrep',packet['parent'],episode,
              spec['event'],'READY_STATIC',packet['path'],packet['sha256'],time.time()))
        result=dict(status='FIRST_TASK_CANDIDATE_FROZEN',id=ident,episode=episode,event=spec['event'],
                    spec=packet['path'],spec_sha256=packet['sha256'],source_scan=str(scan))
    except (ValueError,AssertionError,KeyError) as error:
        result=dict(status='SOURCE_PREPARATION_REJECTED',episode=episode,reason=str(error),source_scan=str(scan))
    result['at_unix']=time.time()
    with (OUT/f'parent_{episode:06d}.json').open('x') as f:json.dump(result,f,indent=2)
    return result


if __name__=='__main__':
    print(json.dumps(feed()))
