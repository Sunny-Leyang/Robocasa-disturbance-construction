"""Ep30-only task-aware D4 1.1 observer around a frozen original Worker copy."""
import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'taskaware_runtime_v12'))
import rpcl_batch_worker as worker
import rpcl_native_cadence as cadence
from rpcl_runtime_evidence import RuntimeEvidence
from rpcl_runtime_evidence import check_articulated_target
from d4_task_predicates_v11 import measure, assess, summarize


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    spec = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    family, event = spec['family'], spec['event']
    policy = json.loads(Path(worker.__file__).with_name('rpcl_v2_policy.json').read_text())
    release = policy['isolated_release']
    if (release['family'],release['episode'],release['event']) != (family,spec['episode'],event):
        raise ValueError('SCOPE_MISMATCH')
    if release['mutation']!=spec['physical_contract']['mutation'] or release['max_full_attempts']!=1:
        raise ValueError('MUTATION_SCOPE_MISMATCH')
    task=release['task_aware']
    if (task['proposal_sha256']!='70097ef028568ed8f9fcbaa4932513513139470cde93fb75d2b9445c473d42e6'
            or sha(task['proposal_path'])!=task['proposal_sha256']
            or sha(task['approval_path'])!=task['approval_sha256']
            or sha(Path(__file__).with_name('d4_task_predicates_v11.py'))!=task['predicate_sha256']):
        raise ValueError('D4_TASK_CONTRACT_OR_IMPLEMENTATION_HASH')
    approval=json.loads(Path(task['approval_path']).read_text())
    if (approval.get('status')!='USER_PROJECT_EXECUTION_AUTHORIZED'
            or approval.get('contract_sha256')!=task['proposal_sha256']
            or approval.get('scope',{}).get('episode')!=30
            or approval.get('scope',{}).get('event')!=591):
        raise ValueError('D4_TASK_RESEARCH_APPROVAL_UNBOUND')
    prefix=spec['execution']['prefix_only']
    (out.parent/('PREFIX_USED' if prefix else 'FULL_USED')).open('x').close()
    frame=0
    watched=None
    task_geom_groups=None
    last_pre_interval=None
    prev_boundary_snapshot=None
    checked=False
    original=RuntimeEvidence.injection
    advance=cadence.step_native_interval
    support=spec['physical_contract'].get('support_geom')
    native=None
    if family=='D1':
        native=json.loads(Path(spec['physical_contract']['native_certificate']['path']).read_text())
    original_pose=worker.validate_pose
    original_door=worker.validate_door

    binding=dict(execution_id=spec['execution_id'],episode=spec['episode'],event=event,
                 source_states_sha256=spec['physical_contract']['source_event_state_sha256'],
                 proposal_sha256=task['proposal_sha256'],predicate_sha256=task['predicate_sha256'])

    def diagnostic_before(evidence,env,distance):
        evidence.log({'pre_injection_source_state_l2':distance,
                      'legacy_source_l2_threshold':.09,
                      'legacy_source_l2_verdict':'PASS' if distance<=.09 else 'FAIL_PRESERVED'})
        if not np.isfinite(distance):raise ValueError('D4_NONFINITE_SOURCE_DRIFT')
        check_articulated_target(env,evidence.contract['mutation'])

    def task_gate(evidence,env,distance):
        if last_pre_interval is None:raise ValueError('D4_PRECEDING_NATIVE_INTERVAL_MISSING')
        joint=spec['physical_contract']['access_joint']
        angle=float(env.sim.data.get_joint_qpos(joint))
        gate=spec['physical_contract']['online_gate']
        opened=gate['initial_angle_min']<=angle<=gate['initial_angle_max']
        if prev_boundary_snapshot is None:raise ValueError('D4_PREVIOUS_BOUNDARY_MISSING')
        snapshot=measure(env,stage='place',opened=opened)
        snapshot['access_joint']=joint
        snapshot['access_angle_rad']=angle
        snapshot['binding']=binding
        derived=summarize(last_pre_interval,task_geom_groups)
        result=assess(prev_boundary_snapshot,snapshot,derived,binding=binding,
                      expected_substeps=last_pre_interval['expected_native_substeps'],legacy_l2=distance)
        record=dict(binding=binding,previous_boundary=prev_boundary_snapshot,event_boundary=snapshot,
                    decision=result,preceding_native_contact_sha256=sha(out/'d4_task_native_preevent.json'),
                    online_sweep_and_roi='PASS_BEFORE_TASK_GATE')
        with (out/'d4_task_event.json').open('x') as f:json.dump(record,f,indent=2,allow_nan=False)
        evidence.log({'d4_task_fidelity':dict(status=result['status'],checks=result['checks'],
            legacy_l2=result['legacy_full_state_l2'],record_sha256=sha(out/'d4_task_event.json'))})
        if result['status']!='PASS_TASK_1_1':raise ValueError('D4_TASK_1_1_REJECTED')

    def task_aware_door(evidence,env,distance,job,root):
        from d4_roi_runtime import check_live
        check_live(evidence,env,distance,job,root,original_door)
        task_gate(evidence,env,distance)

    def validate_live(evidence,env,distance,job):
        original_pose(evidence,env,distance,job)
        if family=='D4':return
        from PIL import Image
        name=spec['physical_contract']['mutation']['object_name']
        m=spec['physical_contract']['mutation']
        sim=env.sim
        model,data=sim.model,sim.data
        old=data._data
        trial=copy.copy(old)
        a=int(model.jnt_qposadr[model.joint_name2id(name+'_joint0')])
        trial.qpos[a:a+7]=[*m['absolute_position'],*m['absolute_quat_wxyz']]
        mujoco.mj_forward(model._model,trial)
        geoms=worker.geometry_ids(model,worker.descendants(model,env.obj_body_id[name]),False)
        ctx=sim._render_context_offscreen
        groups=ctx.vopt.geomgroup.copy()
        rgba=model.site_rgba.copy()
        try:
            ctx.vopt.geomgroup[0],ctx.vopt.geomgroup[1]=0,1
            model.site_rgba[:,3]=0
            for label,state in [('before',old),('target',trial)]:
                data._data=state
                kw=dict(width=640,height=368,camera_name=spec['execution']['camera'])
                seg=np.asarray(sim.render(**kw,segmentation=True)[::-1])
                y,x=np.where((seg[:,:,0]==int(mujoco.mjtObj.mjOBJ_GEOM)) & np.isin(seg[:,:,1],list(geoms)))
                edge=int(min(x.min(),y.min(),639-x.max(),367-y.max())) if len(x) else -1
                evidence.log({'d1_event_visibility':dict(state=label,pixels=len(x),edge_margin_px=edge)})
                Image.fromarray(sim.render(**kw)[::-1]).save(out/(label+'.png'))
                if len(x)<64 or edge<16:raise ValueError('D1_ACTUAL_EVENT_VISIBILITY_REJECTED')
        finally:
            data._data=old
            ctx.vopt.geomgroup[:]=groups
            model.site_rgba[:]=rgba

    with gzip.open(out/'native_substeps.jsonl.gz','xt',compresslevel=1) as stream:
        def injected(evidence,mutation,env):
            nonlocal checked
            original(evidence,mutation,env)
            if frame!=event:raise ValueError('EVENT_FRAME_MISMATCH')
            checked=True

        def stepped(env,action,count,dt):
            nonlocal frame,watched,task_geom_groups,last_pre_interval,prev_boundary_snapshot
            model,data=env.sim.model,env.sim.data
            if not env.lite_physics:raise ValueError('NATIVE_SPLIT_STEP_REQUIRED')
            if watched is None:
                if family=='D4':
                    hinge=model.joint_name2id(spec['physical_contract']['access_joint'])
                    bodies=worker.descendants(model,model.jnt_bodyid[hinge])
                else:
                    name=spec['physical_contract']['mutation']['object_name']
                    bodies=worker.descendants(model,env.obj_body_id[name])
                watched=worker.geometry_ids(model,bodies)
                if not watched:raise ValueError('NATIVE_TARGET_GEOMS_MISSING')
            if not prefix and frame>=event and not checked:raise ValueError('INJECTION_NOT_READ_BACK')
            if family=='D4' and frame==event-1 and task_geom_groups is None:
                gripper=env.robots[0].gripper['right']
                task_geom_groups={name:sorted(worker.geometry_ids(model,
                    worker.descendants(model,env.obj_body_id[name]))) for name in ('bowl1','bowl2')}
                cabinet_geoms=worker.geometry_ids(model,
                    worker.descendants(model,model.body_name2id(env.cabinet.root_body)))
                task_geom_groups['cabinet_support']=sorted(g for g in cabinet_geoms if
                    any(word in model.geom_id2name(g).lower() for word in ('shelf','bottom')))
                task_geom_groups['right_gripper']=sorted(model.geom_name2id(n) for n in gripper.contact_geoms)
                if any(not ids for ids in task_geom_groups.values()):
                    raise ValueError('D4_TASK_CONTACT_GEOMS_UNRESOLVED')
                angle=float(data.get_joint_qpos(spec['physical_contract']['access_joint']))
                gate=spec['physical_contract']['online_gate']
                prev_boundary_snapshot=measure(env,stage='place',opened=(gate['initial_angle_min']<=angle<=gate['initial_angle_max']))
                prev_boundary_snapshot['binding']=binding
                prev_boundary_snapshot['access_joint']=spec['physical_contract']['access_joint']
                prev_boundary_snapshot['access_angle_rad']=angle
            sim=env.sim
            one,two=sim.step1,sim.step2
            samples=[]
            pending=None

            def collect(force):
                rows=[]
                for i in range(data.ncon):
                    c=data.contact[i]
                    g1,g2=int(c.geom1),int(c.geom2)
                    pair={g1,g2}
                    if not pair & watched:continue
                    names=[model.geom_id2name(g) for g in (g1,g2)]
                    active=float(c.dist)<=0 and int(c.exclude)==0
                    hit=dict(geom_ids=[g1,g2],geom_names=names,signed_distance_m=float(c.dist),
                             active=active,support=support in names)
                    if force and active and c.efc_address>=0:
                        f=np.zeros(6)
                        mujoco.mj_contactForce(model._model,data._data,i,f)
                        hit['force_contact_frame']=f.tolist()
                    rows.append(hit)
                return rows

            def step1():
                nonlocal pending
                t=float(data.time)
                one()
                joint=(spec['physical_contract']['access_joint'] if family=='D4' else
                       spec['physical_contract']['mutation']['object_name']+'_joint0')
                pending=dict(frame=frame,native_substep=len(samples)+1,evaluation_time=t,
                             qpos=np.asarray(data.get_joint_qpos(joint)).tolist(),
                             qvel=np.asarray(data.get_joint_qvel(joint)).tolist(),contacts_at_step1=collect(False))
                if native and frame<event:
                    target=set(native['target_collision_geom_ids'])
                    grip=set(native['gripper_collision_geom_ids'])
                    if any(c['active'] and set(c['geom_ids']) & target and set(c['geom_ids']) & grip
                           for c in pending['contacts_at_step1']):
                        stream.write(json.dumps({'early_contact':pending})+'\n')
                        raise ValueError('D1_EARLY_NATIVE_SUBSTEP_CONTACT')

            def step2():
                nonlocal pending
                two()
                pending.update(post_time=float(data.time),contacts_with_forces=collect(True))
                if family=='D4' and frame==event-1:
                    raw=[]
                    relevant=set().union(*(set(v) for v in task_geom_groups.values()))
                    for i in range(data.ncon):
                        c=data.contact[i]
                        g1,g2=int(c.geom1),int(c.geom2)
                        if not ({g1,g2}&relevant):continue
                        force=None
                        if c.efc_address>=0:
                            force=np.zeros(6)
                            mujoco.mj_contactForce(model._model,data._data,i,force)
                        raw.append(dict(geom1=g1,geom2=g2,signed_distance_m=float(c.dist),
                                        normal_force_n=float(force[0]) if force is not None else None,
                                        excluded=int(c.exclude)))
                    pending['task_raw_contacts']=raw
                samples.append(pending)
                pending=None
            try:
                sim.step1,sim.step2=step1,step2
                result=advance(env,action,count,dt)
                if pending is not None or len(samples)!=count:raise ValueError('NATIVE_COVERAGE_MISMATCH')
                if family=='D4' and frame==event-1:
                    last_pre_interval=dict(binding=binding,expected_native_substeps=count,
                        geom_groups=task_geom_groups,native_substeps=[dict(substep=s['native_substep'],
                        sim_time_s=s['post_time'],contacts=s['task_raw_contacts']) for s in samples])
                    with (out/'d4_task_native_preevent.json').open('x') as f:
                        json.dump(last_pre_interval,f,indent=2,allow_nan=False)
                frame+=1
                return result
            finally:
                sim.step1,sim.step2=one,two
                for s in samples:stream.write(json.dumps(s,separators=(',',':'),allow_nan=False)+'\n')
                stream.flush()

        RuntimeEvidence.injection=injected
        RuntimeEvidence.before_injection=diagnostic_before
        cadence.step_native_interval=stepped
        worker.validate_pose=validate_live
        if family=='D4':
            worker.validate_door=task_aware_door
        worker.main()


if __name__=='__main__':
    main()
