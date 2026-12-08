"""Summarize historical faults and measured new-factory timings without changing old data."""
from pathlib import Path
import collections
import json
import sqlite3
import time

from .common import atomic,read,utc


def report(root):
    root=Path(root)
    old=Path('/data/rpcl/newest_disturbance_data')
    db=sqlite3.connect((old/'production_events_v1.sqlite3').as_uri()+'?mode=ro',uri=True)
    throughput={}
    for hours in (24,48):
        by_family=dict(db.execute("select family,count(distinct execution_id) from events "
            "where phase='injection' and status='SUCCESSFULLY_INJECTED' and recorded>=? group by family",
            (time.time()-hours*3600,)).fetchall())
        throughput[str(hours)+'h']=dict(by_family=by_family,total=sum(by_family.values()),per_hour=sum(by_family.values())/hours)
    failures=[dict(phase=p,status=s,count=n) for p,s,n in db.execute(
        'select phase,status,count(*) from events group by phase,status')]
    db.close()
    io=[]
    for row in read(old/'resident_v1/production_index.json')['samples']:
        p=Path(row['full_path']).with_suffix('.production_io.json')
        if p.exists():io.append(dict(family=row['family'],task=row['source_task'],episode=row['source_episode'],**read(p)))
    new=[]
    for p in root.glob('samples/*/*/RESULT.json'):
        r=read(p);new.append(dict(family=r['family'],task=r['task'],wall_seconds=r['wall_seconds'],timings=r['timings'],status=r['status']))
    faults=[
        dict(issue='OSC_WORLD_BASE_FRAME_MISMATCH',confirmed=True,repair='Scoped corrected base-relative goal initialization',
             original_eef_max_m=1.0518705973971811,corrected_direct_event_eef_max_m=.0003970244823146198,
             attribution='Installed robosuite reset_goal plus missing adapter; personal authorship not established'),
        dict(issue='QUALIFICATION_AND_FULL_INITIALIZER_DIFFERED',confirmed=True,repair='One common initializer in new generation and control branches'),
        dict(issue='LEGACY_MIXED_STATE_L2_MISREAD_AS_METRES',confirmed=True,repair='Separate eef/body position, qpos, qvel and contact metrics; retain original .09 gate'),
        dict(issue='ONSET_FIELDS_LEFT_UNKNOWN_AND_NO_VALID_TRAINING_RELEASE',confirmed=True,
             repair='Online atomic injection/physical/per-camera visible onset; target-local paired-counterfactual evidence; explicit validity masks'),
        dict(issue='WRIST_CAPTURE_ONLY_SUPPORTED_SPARSELY',confirmed=True,repair='Agent and wrist captured at every simulated source frame, same-state hash and timestamps'),
        dict(issue='EVERT_READER_IGNORED_GENERATED_SUPERVISION_VALIDITY',confirmed=True,
             repair='Schema-specific reader, individual head masks, no loss for unlabelled verification'),
        dict(issue='SOURCE_PREFIX_SUFFIX_SEAM_IN_MODEL_CONTEXT',confirmed=True,
             repair='Continuous eight-transition warmup before event; seam windows excluded, no real-history frames dropped'),
        dict(issue='STALE_RUNNING_STATUS_AFTER_CONTAINER_RESTART',confirmed=True,repair='New status queries /proc instead of trusting saved RUNNING'),
        dict(issue='EMPTY_FULL_CANDIDATE_BUFFER_AND_BROAD_PARENT_CLAIM_FILTER',confirmed=True,
             repair='New isolated queue does not treat old student parents as consumed; bounded failures cached; final task/split/parent accounting'),
        dict(issue='D4_FUTURE_CONTACT_CAN_PENETRATE_DESPITE_INITIAL_SWEEP_PASS',confirmed=True,
             repair='Independent full saved-state readback; 1 mm protected-penetration ceiling; suspect sample excluded'),
        dict(issue='MUJOCO_DEFAULT_RENDERER_DISPLAYS_COLLISION_MESHES',confirmed=True,
             repair='New renderer explicitly matches RoboSuite visual/collision mesh visibility; initial prototype artifacts are diagnostics only'),
    ]
    result=dict(at_utc=utc(),old_ledger_throughput=throughput,old_attempt_counters=failures,
                old_io_examples=io[-8:],new_complete_timings=new,issues=faults,
                audit_scope='Production entry, queue accounting, 217 indexed legacy artifacts from earlier audit, four newly simulated families, CPU/GPU loader and gradient tests; not a claim to exhaustively prove all historical source trajectories',
                old_student_data_untouched=True)
    atomic(root/'AUDIT.json',result)
    return result
