"""Pinned single-rollout worker for the durable batch adapter."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys

import numpy as np

from rpcl_generation_v2 import sha256
from rpcl_runtime_evidence import RuntimeEvidence, write_json


def validate_pose(self, env, distance, spec):
    import mujoco
    from d3_collision_mesh_geometry import collision_vertices, plane, support_certificate

    contract = spec["physical_contract"]
    name = contract["mutation"]["object_name"]
    xyz = contract["mutation"]["absolute_position"]
    quat = contract["mutation"]["absolute_quat_wxyz"]
    RuntimeEvidence.before_injection(self,env,distance)
    model, data = env.sim.model, env.sim.data
    raw_model = model._model
    trial = copy.copy(data._data)
    joint = model.joint_name2id(name+'_joint0')
    jadr = int(model.jnt_qposadr[joint])
    offset=float(np.linalg.norm(np.asarray(xyz)-trial.qpos[jadr:jadr+3]))
    self.log({'actual_displacement_m':offset})
    if not contract['min_displacement_m']<=offset<=contract['max_displacement_m']:
        raise ValueError('LIVE_DISPLACEMENT_OUTSIDE_CONTRACT')
    trial.qpos[jadr:jadr+7] = [*xyz, *quat]
    mujoco.mj_forward(raw_model,trial)
    support = model.geom_name2id(contract['support_geom'])
    rot = trial.geom_xmat[support].reshape(3,3)
    if support<0 or int(model.geom_type[support])!=6 or rot[2,2]<.999:
        raise ValueError("LIVE_SUPPORT_NOT_HORIZONTAL_BOX")
    sx,sy,sz = model.geom_size[support]
    top = trial.geom_xpos[support]+rot[:,2]*sz
    bodies = {int(env.obj_body_id[name])}
    for i,b in enumerate(model.body_parentid):
        if int(b) in bodies:
            bodies.add(i)
    colliding = {g for g in range(model.ngeom) if model.geom_contype[g] or model.geom_conaffinity[g]}
    gids = {g for g in colliding if int(model.geom_bodyid[g]) in bodies}
    parts = [collision_vertices(model,trial,g) for g in gids]
    coverage = support_certificate(parts,plane(top,rot),
        [[[-sx,-sy],[sx,-sy],[sx,sy],[-sx,sy]]],.025)
    clearance = min(min(.03,float(mujoco.mj_geomDistance(raw_model,trial,g,k,.03,None)))
                    for g in gids for k in colliding-gids-{support})
    height = min(np.min((part-top)@rot[:,2]) for part in parts)
    site = env.robots[0].eef_site_id
    site = site['right'] if isinstance(site,dict) else site
    arm = float(np.linalg.norm(trial.site_xpos[site]-np.asarray(xyz)))
    self.log(dict(live_geometry=coverage, clearance_lower_bound_m=clearance,
                  support_bottom_offset_m=float(height), arm_distance_m=arm))
    if (coverage['status']!='GEOMETRY_COVERED' or clearance<.025
            or not -.001 <= height <= .001 or (spec["family"]=="D3" and arm>.30)):
        raise ValueError('LIVE_POSE_GEOMETRY_REJECTED')

def descendants(model,body):
    bodies={int(body)}
    for i,parent in enumerate(model.body_parentid):
        if int(parent) in bodies:
            bodies.add(i)
    return bodies

def geometry_ids(model,bodies,collision=True):
    return {i for i,b in enumerate(model.geom_bodyid) if int(b) in bodies and
            (not collision or model.geom_contype[i] or model.geom_conaffinity[i])}

def validate_door(self,env,distance,spec,root):
    import mujoco
    from PIL import Image

    contract=spec['physical_contract']
    joint=contract['access_joint']
    target=contract['mutation']['joint_value']
    camera=spec['execution']['camera']
    gate=contract['online_gate']
    RuntimeEvidence.before_injection(self,env,distance)
    model,data=env.sim.model,env.sim.data
    raw_model=model._model
    jid=model.joint_name2id(joint)
    if int(model.jnt_type[jid])!=3 or not np.allclose(model.jnt_axis[jid],gate['axis']):
        raise ValueError('D4_NATIVE_HINGE_MISMATCH')
    start=float(data.get_joint_qpos(joint))
    if not gate['initial_angle_min']<=start<=gate['initial_angle_max'] or not model.jnt_range[jid][0]<=target<start<=model.jnt_range[jid][1]:
        raise ValueError('D4_LIVE_OPEN_STATE_MISMATCH')
    before=copy.copy(data._data)
    trial=copy.copy(data._data)
    bodies=descendants(model,model.jnt_bodyid[jid])
    door=geometry_ids(model,bodies)
    visual=geometry_ids(model,bodies,False)
    robot=geometry_ids(model,descendants(model,model.body_name2id(env.robots[0].robot_model.root_body)))
    bowl=geometry_ids(model,descendants(model,env.obj_body_id[contract['held_object']]))
    if not door or not robot or not bowl:
        raise ValueError('D4_COLLIDERS_UNRESOLVED')
    def penetrations(snapshot):
        return {(min(int(c.geom1),int(c.geom2)),max(int(c.geom1),int(c.geom2)))
                for c in snapshot.contact[:snapshot.ncon] if c.dist<-.001
                and ((int(c.geom1) in door)!=(int(c.geom2) in door))}
    baseline=penetrations(before)
    jadr=int(model.jnt_qposadr[jid])
    dadr=int(model.jnt_dofadr[jid])
    anchor=np.asarray(trial.xanchor[jid]).copy()
    radius=max(float(np.linalg.norm(trial.geom_xpos[g]-anchor)+raw_model.geom_rbound[g]) for g in door)
    minimum=.1
    novel=set()
    angles=np.linspace(start,target,65)
    for value in angles:
        trial.qpos[jadr]=value
        trial.qvel[dadr]=0.
        mujoco.mj_forward(raw_model,trial)
        minimum=min(minimum,min(float(mujoco.mj_geomDistance(raw_model,trial,g,k,.1,None))
                   for g in door for k in robot|bowl))
        novel.update(penetrations(trial)-baseline)
    lower=minimum-radius*abs(float(angles[1]-angles[0]))/2
    geometry=dict(joint=joint,start=start,target=target,joint_range=model.jnt_range[jid].tolist(),
                  qpos_index=jadr,angle_samples=len(angles),sample_min_m=minimum,
                  conservative_arm_bowl_clearance_m=lower,new_sampled_penetrations=sorted(novel))
    self.log({'live_d4_sweep':geometry})
    if lower<.025 or novel:
        raise ValueError('D4_LIVE_SWEEP_REJECTED')
    # Both RGB and segmentation are rendered from copies; the live simulator is untouched.
    with mujoco.Renderer(raw_model,height=368,width=640) as renderer:
        def render(snapshot,name):
            renderer.update_scene(snapshot,camera=camera)
            img=renderer.render().copy()
            path=root/f'door_event_{name}.png'
            with path.open('xb') as output:
                Image.fromarray(img).save(output,format='PNG')
            renderer.enable_segmentation_rendering()
            renderer.update_scene(snapshot,camera=camera)
            seg=renderer.render().copy()
            renderer.disable_segmentation_rendering()
            return (np.isin(seg[...,0],list(visual)) &
                    (seg[...,1]==int(mujoco.mjtObj.mjOBJ_GEOM))),sha256(path)
        old,old_sha=render(before,'before')
        new,new_sha=render(trial,'proposed')
    visible=int(new.sum())
    interior=int((old^new)[16:-16,16:-16].sum())
    occupied=np.argwhere(new)
    edge=None
    if len(occupied):
        y0,x0=occupied.min(axis=0)
        y1,x1=occupied.max(axis=0)
        edge=int(min(y0,x0,367-y1,639-x1))
    self.log(dict(live_d4_camera=dict(camera=camera,visible_door_pixels=visible,
        whole_door_edge_px=edge,interior_changed_door_pixels=interior,before_sha256=old_sha,
        proposed_sha256=new_sha,rule=gate['camera_rule'])))
    if visible<64 or interior<64:
        raise ValueError('D4_CAMERA_INTERIOR_CHANGE_REJECTED')


def main():
    from robocasa_event_injection_streaming import replay_and_inject

    spec=json.loads(Path(sys.argv[1]).read_text())
    directory=Path(sys.argv[2]).resolve()
    cfg,physical=spec['execution'],spec['physical_contract']
    source=spec['source']
    catalog=Path(source['catalog']).resolve()
    if sha256(catalog)!=source['catalog_sha256']:
        raise ValueError('FROZEN_CATALOG_CHANGED')
    from rpcl_generation_v2 import verify_source, FAMILIES
    pin=verify_source(source['root'],spec['episode'],catalog,source['registry'])
    kind,=(name for name,(code,_) in FAMILIES.items() if code==spec['family'])
    mutation=physical['mutation']
    if mutation['disturbance_type']!=kind:
        raise ValueError('FROZEN_MUTATION_FAMILY')
    episode=spec['episode']
    output=directory/pin['task']/f'episode_{episode:06d}.hdf5'
    contract=dict(catalog_sha256=source['catalog_sha256'],source_root=pin['root'],
        episode_index=episode,family=spec['family'],event_transition=spec['event'],
        output_path=str(output),max_frames=cfg['max_frames'],execution_id=spec['execution_id'],
        physical_role=physical['role'],mutation=mutation,object_bodies=physical['object_bodies'],
        low_watermark_bytes=cfg['low_watermark_bytes'],reserved_bytes=cfg['reserved_bytes'],
        max_seconds=cfg['timeout_seconds'],simulation_seed=spec['seed'],
        max_event_source_state_l2=cfg['max_event_source_state_l2'],
        execution_cadence=cfg.get('execution_cadence'),
        prefix_only=cfg.get('prefix_only',False))
    if spec['rollout_id']!=spec['execution_id']:
        raise ValueError('WORKER_ROLLOUT_ID_MISMATCH')
    if spec['family']=='D1':
        native=physical['native_certificate']
        os.environ['RPCL_V2_NATIVE_CONTACT']=native['path']
        contract['native_certificate_sha256']=native['sha256']
    os.environ.update(RPCL_V2_REGISTRY=source['registry'],RPCL_V2_SOURCE_CATALOG=str(catalog),
                      RPCL_V2_PRE=str(cfg['pre']),RPCL_V2_POST=str(cfg['post']))
    cp=directory/'runtime_contract.json'
    write_json(cp,contract)
    os.environ.update(RPCL_V2_SINGLE_TEST_CONTRACT=str(cp),
                      RPCL_V2_SINGLE_TEST_CONTRACT_SHA256=sha256(cp))
    args=argparse.Namespace(output_dir=directory,video_dir=None,overwrite=False,no_rgb=False,
          before_contact=False,intervention_frame=spec['event'],label_duration=cfg['legacy_label_duration'],
          render_gpu_device_id=None,output_height=368,output_width=640,camera=cfg['camera'],
          source='official_pretrain_composite',verification_label=0.,allow_missing_object=False,
          verification_protocol=cfg.get('verification_protocol'),**mutation)
    args.execution_cadence=cfg.get('execution_cadence')
    args.prefix_only=cfg.get('prefix_only',False)
    if not args.prefix_only:
        from rpcl_native256_media_v1 import bind_args_from_job
        bind_args_from_job(args,spec)

    class BoundEvidence(RuntimeEvidence):
        def before_injection(self,env,distance):
            if self.recorder.samples[-1]['interaction']['frame'] != self.plan['event_transition']:
                raise ValueError('LIVE_INJECTION_FRAME_MISMATCH')
            if spec['family']=='D4':
                validate_door(self,env,distance,spec,directory)
            else:
                validate_pose(self,env,distance,spec)
    import rpcl_runtime_evidence
    rpcl_runtime_evidence.RuntimeEvidence=BoundEvidence
    try:
        result=replay_and_inject(Path(pin['root']),episode,args,'disturbance')
        if args.prefix_only:
            journal=output.with_suffix('.telemetry.jsonl')
            partial=output.with_suffix(output.suffix+'.partial')
            write_json(directory/'prefix_receipt.json',dict(
                result=result,journal=dict(path=str(journal),sha256=sha256(journal)),
                rgb_partial=dict(path=str(partial),sha256=sha256(partial)),
                execution_id=spec['execution_id'],event_transition=spec['event'],
                contract_sha256=sha256(cp),qa_status='PENDING_INDEPENDENT_QA'))
    finally:
        rpcl_runtime_evidence.RuntimeEvidence=RuntimeEvidence


if __name__=='__main__':
    main()
