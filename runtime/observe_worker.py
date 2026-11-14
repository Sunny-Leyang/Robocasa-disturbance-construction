"""Pin-scoped native contact observer around the unchanged production Worker."""
import copy
import gzip
import json
from pathlib import Path
import sys

import mujoco
import numpy as np

import rpcl_batch_worker as worker
import rpcl_native_cadence as cadence
from rpcl_runtime_evidence import RuntimeEvidence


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
    prefix=spec['execution']['prefix_only']
    (out.parent/('PREFIX_USED_v5' if prefix else 'FULL_USED_v5')).open('x').close()
    frame=0
    watched=None
    checked=False
    original=RuntimeEvidence.injection
    advance=cadence.step_native_interval
    support=spec['physical_contract'].get('support_geom')
    native=None
    if family=='D1':
        native=json.loads(Path(spec['physical_contract']['native_certificate']['path']).read_text())
    original_pose=worker.validate_pose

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
            nonlocal frame,watched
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
                samples.append(pending)
                pending=None
            try:
                sim.step1,sim.step2=step1,step2
                result=advance(env,action,count,dt)
                if pending is not None or len(samples)!=count:raise ValueError('NATIVE_COVERAGE_MISMATCH')
                frame+=1
                return result
            finally:
                sim.step1,sim.step2=one,two
                for s in samples:stream.write(json.dumps(s,separators=(',',':'),allow_nan=False)+'\n')
                stream.flush()

        RuntimeEvidence.injection=injected
        cadence.step_native_interval=stepped
        worker.validate_pose=validate_live
        worker.main()


if __name__=='__main__':
    main()
