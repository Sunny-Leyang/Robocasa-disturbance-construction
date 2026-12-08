"""New simulation only: warm a continuous pre-event history, inject, capture both views."""
from pathlib import Path
from types import SimpleNamespace
import copy
import hashlib
import inspect
import json
import os
import time

from .common import CAMERAS, SCHEMA, append, atomic, configure_runtime_imports, fingerprint, read, registry_path, sha, utc


class Rejected(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


FRAME_HELPER = Path(__file__).resolve().parents[1] / 'rpcl_branch_controller_frame_fix.py'


def frame_transform():
    from rpcl_branch_controller_frame_fix import rebase_current_pose_goals
    require(sha(inspect.getfile(rebase_current_pose_goals)) == sha(FRAME_HELPER),
            'FRAME_TRANSFORM_DIFFERS_FROM_RECORDED_SOURCE')
    return rebase_current_pose_goals


def dependencies(render, gpu):
    # Set EGL before importing MuJoCo/OpenGL. CPU checks never create a renderer.
    os.environ.update(MUJOCO_GL='egl' if render else 'disable', OMP_NUM_THREADS='1',
                      OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    if render:
        os.environ.update(MUJOCO_EGL_DEVICE_ID=str(gpu), PYOPENGL_PLATFORM='egl')
    configure_runtime_imports(['/workspace/robocasa', '/workspace/robosuite', '/workspace/data_construction',
        '/data/rpcl/rpcl_task_admission_20261117_v1/cases/restock11_source_state_branch_continuous_v1/runtime',
        '/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_restock_ep25_e694_v1_source_corrected_static_v1/continuous_prefix/prefix_runtime_v5'])
    import numpy as np
    import mujoco
    import h5py
    import robocasa_event_injection_streaming as engine
    from rpcl_native_cadence import cadence_plan, step_native_interval
    from current_pose_gripper_cache_v2 import initialize as initialize_gripper
    rebase_current_pose_goals = frame_transform()
    from robocasa_lerobot_to_rpcl import build_embodied_state_26d
    from rpcl_generation_v2 import annotations, subtask_span, official_composite_registry
    return SimpleNamespace(**locals())


def initialize(env, dep):
    before = env.sim.get_state().flatten().copy()
    env.sim.forward()
    for robot in env.robots:
        composite = robot.composite_controller
        for controller in composite.part_controllers.values():
            controller.update(force=True)
        composite.update_state()
        composite.reset()
    arms = dep.rebase_current_pose_goals(env)
    gripper = dep.initialize_gripper(env)
    require(dep.np.array_equal(before, env.sim.get_state().flatten()), 'INITIALIZER_CHANGED_PHYSICS')
    return dict(arms=arms, gripper=gripper)


def make_env(dep, source, start):
    import random
    random.seed(47)
    dep.np.random.seed(47)
    meta = dep.engine._load_dataset_meta(source['root'])['env_args']
    options = copy.deepcopy(meta['env_kwargs'])
    options.update(env_name=meta['env_name'], has_renderer=False, has_offscreen_renderer=False,
                   use_camera_obs=False, ignore_done=True, seed=47)
    env = dep.engine.robosuite.make(**options)
    dep.engine.reset_to(env, dict(states=source['states'][start], model=source['model_xml'],
                                 ep_meta=json.dumps(source['episode_meta'])))
    require(dep.np.array_equal(env.sim.get_state().flatten(), source['states'][start]), 'RESTORE_NOT_EXACT')
    record = initialize(env, dep)
    return env, record


def load_source(dep, job):
    root = Path(job['source_pin']['root']).resolve()
    pin = job['source_pin']
    require((pin['domain'], pin['kind'], pin['task']) == ('pretrain','composite',job['task']), 'SOURCE_DOMAIN_MISMATCH')
    registry = dep.official_composite_registry(registry_path())
    require(registry[job['task']]['pretrain']['human_path'] == pin['official_registry_path'], 'OFFICIAL_REGISTRY_MISMATCH')
    for relative, expected in pin['files'].items():
        p = (root / relative).resolve()
        require(p.is_relative_to(root) and sha(p) == expected, 'SOURCE_HASH_CHANGED:' + relative)
    require(sha(pin['task_definition_path']) == pin['task_definition_sha256'], 'TASK_DEFINITION_CHANGED')
    source = dep.engine._load_episode(root, job['episode'])
    source['root'] = root
    require(len(source['states']) == pin['episode_metadata']['length'], 'SOURCE_LENGTH_CHANGED')
    stages, names, ids = dep.annotations(root, source['dataframe'])
    event = job['event']
    allowed = {'D1': {'pick'}, 'D2': {'place'}, 'D3': {'place'}, 'D4': {'pick','place'}}
    require(stages[event] in allowed[job['family']], 'FAMILY_STAGE_MISMATCH')
    source['stages'], source['names'], source['subtask_ids'] = stages, names, ids
    source['span'] = dep.subtask_span(stages, names, ids, event)
    import subprocess
    info = read(root/'meta/info.json')
    source['videos'] = {}
    expected_times = source['dataframe']['timestamp'].to_numpy(dtype='float64')
    for view,camera in CAMERAS.items():
        relative = info['video_path'].format(episode_chunk=job['episode']//info['chunks_size'],
            video_key='observation.images.'+camera,episode_index=job['episode'])
        video = root/relative
        require(video.is_file(),'MISSING_OFFICIAL_CAMERA:'+view)
        video_sha=sha(video)
        cache_root=Path(__import__('os').environ.get('EVERT_V2_CACHE_ROOT','/data/rpcl/evert_disturbance_20261203/v2/cache'))
        key=fingerprint(dict(video=video_sha,times=hashlib.sha256(expected_times.tobytes()).hexdigest()))
        cache=cache_root/'video_pts'/(key+'.json')
        if cache.exists():
            proof=read(cache)
            require(proof['video_sha256']==video_sha and proof['frames']==len(expected_times),'INVALID_SOURCE_VIDEO_CACHE')
        else:
            probe=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_frames',
                '-show_entries','frame=best_effort_timestamp_time','-of','json',str(video)],
                capture_output=True,text=True,check=True,timeout=60)
            pts=dep.np.asarray([float(v['best_effort_timestamp_time']) for v in json.loads(probe.stdout)['frames']])
            require(len(pts)==len(expected_times) and dep.np.allclose(pts,expected_times,rtol=0,atol=1e-5),
                'SOURCE_CAMERA_TIMESTAMPS_NOT_ALIGNED:'+view)
            proof=dict(path=str(video),video_sha256=video_sha,frames=len(pts),
                max_timestamp_error_s=float(dep.np.abs(pts-expected_times).max()))
            atomic(cache,proof)
        source['videos'][view]=dict(path=str(video),sha256=video_sha,frames=proof['frames'],
            max_timestamp_error_s=proof['max_timestamp_error_s'])
    if job['family'] == 'D1':
        cert = job['native_contact']
        require(cert and cert.get('status') == 'NATIVE_PRECONTACT_CERTIFIED', 'D1_MISSING_NATIVE_PRECONTACT_PROOF')
        require(cert['intervention_frame'] == event and cert['first_native_contact_frame'] > event,
                'D1_EVENT_NOT_PRECONTACT')
        require(cert['target_object']==job['mutation']['object_name']
                and cert['source_root']==str(root) and cert['source_episode_index']==job['episode']
                and cert['source_event_state_sha256']==hashlib.sha256(source['states'][event].tobytes()).hexdigest()
                and cert['source_parquet_sha256']==sha(source['parquet_path']),
                'D1_NATIVE_CERTIFICATE_SOURCE_OR_TARGET_MISMATCH')
    return source


def fidelity(env, reference, dep):
    np, mujoco = dep.np, dep.mujoco
    actual = env.sim.get_state().flatten().copy()
    model = env.sim.model
    workspace=getattr(env,'_evert_fidelity_workspace',None)
    if workspace is None or workspace[0] is not model._model:
        workspace=(model._model,mujoco.MjData(model._model),mujoco.MjData(model._model))
        env._evert_fidelity_workspace=workspace
    expected=workspace[1]
    expected.qpos[:] = reference[1:1+model.nq]
    expected.qvel[:] = reference[1+model.nq:]
    expected.time = reference[0]
    mujoco.mj_forward(model._model, expected)
    actual_fk=workspace[2]
    actual_fk.qpos[:] = actual[1:1+model.nq]
    actual_fk.qvel[:] = actual[1+model.nq:]
    mujoco.mj_forward(model._model, actual_fk)
    ids = env.robots[0].eef_site_id
    ids = list(ids.values()) if isinstance(ids, dict) else [ids]
    from .quality import additional_metrics
    return dict(**additional_metrics(model,actual,reference,actual_fk,expected),state_l2=float(np.linalg.norm(actual-reference)),
                max_body_position_error_m=float(np.linalg.norm(actual_fk.xpos-expected.xpos,axis=1).max()),
                max_eef_position_error_m=max(float(np.linalg.norm(actual_fk.site_xpos[i]-expected.site_xpos[i])) for i in ids),
                qpos_l2=float(np.linalg.norm(actual[1:1+model.nq]-reference[1:1+model.nq])),
                qvel_l2=float(np.linalg.norm(actual[1+model.nq:]-reference[1+model.nq:])))


def assert_fidelity(metrics,config):
    from .quality import fidelity_failures
    failures=fidelity_failures(metrics,config)
    require(not failures, '|'.join(failures))


def native_step(env, source, i, cadence, dep):
    dep.step_native_interval(env, source['env_actions'][i], cadence['interval_substeps'][i], cadence['native_timestep'])
    require(dep.np.isfinite(env.sim.get_state().flatten()).all(), 'NONFINITE_SIMULATION_STATE')
    require(not any(w.number for w in env.sim.data._data.warning), 'MUJOCO_DYNAMICS_WARNING')


def body_geoms(model, root_body):
    bodies = {int(root_body)}
    for i, parent in enumerate(model.body_parentid):
        if int(parent) in bodies:
            bodies.add(i)
    return {g for g, b in enumerate(model.geom_bodyid) if int(b) in bodies}


def support_geometry(model, snapshot, affected, physical, dep):
    """Check a real collision-mesh footprint against a horizontal box support.

    A few submillimetres of separation may have no active MuJoCo contact yet;
    that is not evidence of an unsupported floating object.
    """
    np,mujoco=dep.np,dep.mujoco
    parts=[]
    for g in affected:
        kind=int(model.geom_type[g]);rotation=snapshot.geom_xmat[g].reshape(3,3)
        if kind==int(mujoco.mjtGeom.mjGEOM_MESH):
            mesh=int(model.geom_dataid[g]);a=int(model.mesh_vertadr[mesh]);n=int(model.mesh_vertnum[mesh])
            local=np.asarray(model.mesh_vert[a:a+n])
        elif kind==int(mujoco.mjtGeom.mjGEOM_BOX):
            import itertools
            local=np.asarray(list(itertools.product((-1,1),repeat=3)))*model.geom_size[g]
        else:
            # Unsupported shapes need a dedicated exact footprint implementation.
            return None
        parts.append(local@rotation.T+snapshot.geom_xpos[g])
    points=np.concatenate(parts);bottom=float(points[:,2].min())
    for g in physical-affected:
        if int(model.geom_type[g])!=int(mujoco.mjtGeom.mjGEOM_BOX):continue
        rotation=snapshot.geom_xmat[g].reshape(3,3)
        if rotation[2,2]<.999999:continue
        hx,hy,hz=model.geom_size[g];top=snapshot.geom_xpos[g]+rotation[:,2]*hz
        gap=bottom-float(top[2])
        if not -.001<=gap<=.003:continue
        local=(points-top)@rotation
        margins=np.r_[hx-np.abs(local[:,0]),hy-np.abs(local[:,1])]
        if float(margins.min())>=.025:
            return dict(support_geom_id=g,support_geom_name=model.geom_id2name(g),
                        bottom_gap_m=gap,footprint_margin_m=float(margins.min()),
                        proof='ALL_COLLISION_MESH_VERTICES_ON_HORIZONTAL_BOX')
    from .geometry import support_union
    return support_union(model,snapshot,affected,physical,dep)


def geometric_gate(env, job, dep):
    np, mujoco = dep.np, dep.mujoco
    model, data = env.sim.model, env.sim.data
    mutation = job['mutation']
    trial = copy.copy(data._data)
    if mutation.get('object_name'):
        name = mutation['object_name']
        joint, qpos, body = dep.engine._object_pose(env, name)
        changed = qpos.copy()
        changed[:3] += np.asarray(mutation['delta_xyz'])
        displacement = float(np.linalg.norm(changed[:3]-qpos[:3]))
        require(.02 <= displacement <= 1., 'OBJECT_DISPLACEMENT_OUT_OF_RANGE')
        jid = model.joint_name2id(joint)
        q = int(model.jnt_qposadr[jid])
        trial.qpos[q:q+7] = changed
        targets = body_geoms(model, body)
    else:
        joint = mutation['joint_name']
        jid = model.joint_name2id(joint)
        require(int(model.jnt_type[jid]) == int(mujoco.mjtJoint.mjJNT_HINGE), 'D4_TARGET_NOT_HINGE')
        q = int(model.jnt_qposadr[jid])
        target = float(mutation['post_qpos'][0])
        require(model.jnt_range[jid,0] <= target <= model.jnt_range[jid,1], 'D4_OUTSIDE_JOINT_LIMITS')
        start = float(data.qpos[q])
        require(abs(target-start) >= .05, 'D4_NO_MEANINGFUL_HINGE_CHANGE')
        require(abs(target) < abs(start), 'D4_NOT_CLOSING_PRECONDITION_DOOR')
        targets = body_geoms(model, int(model.jnt_bodyid[jid]))
        trial.qpos[q] = target
    robot = {g for g,b in enumerate(model.geom_bodyid)
             if (model.body_id2name(int(b)) or '').startswith(('robot','gripper'))}
    physical = {g for g in range(model.ngeom) if model.geom_contype[g] or model.geom_conaffinity[g]}
    affected = targets & physical
    require(bool(affected), 'NO_TARGET_COLLISION_GEOMETRY')
    def contacts(snapshot):
        mujoco.mj_forward(model._model,snapshot)
        depths={}
        for c in snapshot.contact[:snapshot.ncon]:
            if c.dist<-.001 and ((c.geom1 in targets)!=(c.geom2 in targets)):
                pair=(min(int(c.geom1),int(c.geom2)),max(int(c.geom1),int(c.geom2)))
                depths[pair]=max(depths.get(pair,0.),-float(c.dist))
        return depths
    def introduced(proposed,baseline):
        return {pair for pair,depth in proposed.items() if depth>max(.001,baseline.get(pair,0.)+.0005)}
    baseline = contacts(copy.copy(data._data))
    proposed = contacts(trial)
    require(not introduced(proposed,baseline),'MUTATION_INTRODUCES_OR_WORSENS_PENETRATION')
    robot_clearance = min(min(.1,float(mujoco.mj_geomDistance(model._model,trial,g,r,.1,None)))
                          for g in affected for r in robot & physical)
    require(robot_clearance >= .025, 'MUTATION_ROBOT_CLEARANCE_LT_25MM')
    supports=[]
    if mutation.get('object_name'):
        for contact in trial.contact[:trial.ncon]:
            if ((contact.geom1 in targets) != (contact.geom2 in targets)
                and contact.geom1 not in robot and contact.geom2 not in robot
                and contact.dist <= .002 and abs(float(contact.frame[2])) >= .9):
                supports.append(dict(geom1=int(contact.geom1),geom2=int(contact.geom2),
                                     gap_m=float(contact.dist),vertical_normal=float(contact.frame[2])))
        support_certificate = None if supports else support_geometry(model,trial,affected,physical,dep)
        require(bool(supports) or support_certificate is not None,'MOVED_OBJECT_HAS_NO_PHYSICAL_VERTICAL_SUPPORT')
    if not mutation.get('object_name'):
        # Collision-check the entire hinge sweep, not just the final angle.
        sweep_clearance = .1
        protected = set(robot & physical)
        for name,body in getattr(env,'obj_body_id',{}).items():
            protected.update(body_geoms(model,body) & physical)
        protected -= targets
        radius=max(float(np.linalg.norm(data.geom_xpos[g]-data.xanchor[jid])+model.geom_rbound[g]) for g in affected)
        angles=np.linspace(start,target,65)
        for angle in angles:
            trial.qpos[q] = angle
            require(not introduced(contacts(trial),baseline),'D4_SWEEP_PENETRATION')
            sweep_clearance=min(sweep_clearance,min(min(.1,float(mujoco.mj_geomDistance(
                model._model,trial,g,r,.1,None))) for g in affected for r in protected))
        conservative=sweep_clearance-radius*abs(float(angles[1]-angles[0]))/2
        require(conservative>=.025,'D4_SWEEP_PROTECTED_CLEARANCE_LT_25MM')
        trial.qpos[q] = target
    return dict(version=3,target_geom_ids=sorted(targets), robot_clearance_lower_bound_m=robot_clearance,
                support_contacts=supports,conservative_sweep_clearance_m=conservative if job['family']=='D4' else None,
                support_certificate=support_certificate if mutation.get('object_name') else None,
                introduced_penetration_pairs=sorted(introduced(proposed,baseline)), sweep_samples=65 if job['family']=='D4' else 1)


def apply_mutation(env, job, dep):
    mutation = job['mutation']
    if mutation.get('object_name'):
        args = SimpleNamespace(object_name=mutation['object_name'], remove_object=False,
            absolute_position=None, delta_xyz=mutation['delta_xyz'], absolute_quat_wxyz=None,
            absolute_quat_xyzw=None, delta_rpy_rad=[0.,0.,0.])
        return dep.engine._apply_free_object_pose(env,args)
    return dep.engine._apply_articulated_joint_event(env,SimpleNamespace(
        joint_name=mutation['joint_name'],joint_value=float(mutation['post_qpos'][0]),joint_delta=None))


def render_views(renderer, env, dep):
    before = env.sim.get_state().flatten().copy()
    frames = {}
    visual_options = dep.mujoco.MjvOption()
    visual_options.geomgroup[0] = 0  # Match RoboSuite: hide collision meshes.
    visual_options.geomgroup[1] = 1
    for name, camera in CAMERAS.items():
        renderer.update_scene(env.sim.data._data,camera=camera,scene_option=visual_options)
        frames[name] = renderer.render().copy()
    require(dep.np.array_equal(before,env.sim.get_state().flatten()), 'RENDER_CHANGED_PHYSICS')
    return frames


def target_mask(renderer,env,target_geoms,dep):
    """Decode a fresh ID render with explicit lookup and exception-safe flags.

    A render exception in upstream MuJoCo previously left segmentation flags
    enabled. This implementation never indexes an unvalidated ID into a LUT.
    """
    np=dep.np;mujoco=dep.mujoco
    from OpenGL import GL
    bodies={int(env.sim.model.geom_bodyid[g]) for g in target_geoms}
    visible_ids={g for g,b in enumerate(env.sim.model.geom_bodyid) if int(b) in bodies}
    options=mujoco.MjvOption();options.geomgroup[0]=0;options.geomgroup[1]=1;masks={}
    renderer._gl_context.make_current()
    for view,camera in CAMERAS.items():
        renderer.update_scene(env.sim.data._data,camera=camera,scene_option=options)
        scene=renderer.scene;flags=scene.flags.copy();multisample=bool(GL.glIsEnabled(GL.GL_MULTISAMPLE))
        try:
            scene.flags[int(mujoco.mjtRndFlag.mjRND_SEGMENT)]=1
            scene.flags[int(mujoco.mjtRndFlag.mjRND_IDCOLOR)]=1
            scene.flags[int(mujoco.mjtRndFlag.mjRND_REFLECTION)]=0
            scene.flags[int(mujoco.mjtRndFlag.mjRND_FOG)]=0
            GL.glDisable(GL.GL_MULTISAMPLE)
            lut=np.zeros(scene.ngeom+1,dtype=bool)
            for i,g in enumerate(scene.geoms[:scene.ngeom]):
                g.segid=i
                lut[i+1]=int(g.objtype)==int(mujoco.mjtObj.mjOBJ_GEOM) and int(g.objid) in visible_ids
            mujoco.mjr_render(renderer._rect,scene,renderer._mjr_context)
            rgb=np.empty((256,256,3),dtype='uint8')
            mujoco.mjr_readPixels(rgb,None,renderer._rect,renderer._mjr_context)
            pixels=rgb.astype('uint32');ids=pixels[:,:,0]+256*pixels[:,:,1]+65536*pixels[:,:,2]
            valid=ids<len(lut)
            require(float(np.mean(~valid))<=.001,'SEGMENTATION_ID_RENDER_CORRUPT')
            mask=np.zeros(ids.shape,dtype=bool);mask[valid]=lut[ids[valid]]
            masks[view]=np.flipud(mask).copy()
        finally:
            scene.flags[:]=flags
            if multisample:GL.glEnable(GL.GL_MULTISAMPLE)
            else:GL.glDisable(GL.GL_MULTISAMPLE)
    return masks


def visible_evidence(actual, nominal, config, dep, mask=None):
    diff = dep.np.abs(actual.astype('int16')-nominal.astype('int16')).max(axis=-1)
    changed=diff >= config['visible_min_delta_rgb']
    if mask is not None:changed &= mask
    count = int(changed.sum())
    needed = max(config['visible_min_pixels'], round(diff.size*config['visible_min_fraction']))
    return dict(changed_pixels=count, required_pixels=needed, max_delta_rgb=int(diff.max()),
                pass_threshold=count >= needed, paired_same_action_counterfactual=True)


def run(root, job_id, *, check_only=False, smoke_steps=None):
    root = Path(root)
    config = read(root/'CONFIG.json')
    job, = [j for j in read(root/'QUEUE.json')['jobs'] if j['id']==job_id]
    dest = root/'checks'/(job_id+'_'+fingerprint(config)[:10]) if check_only else root/('smoke' if smoke_steps else 'samples')/job['family']/job_id
    if not check_only and dest.exists() and not (dest/'RESULT.json').exists() and (dest/'STATUS.json').exists():
        # The caller holds the family generation lock. An interrupted attempt cannot still
        # be writing; preserve its partial and start the whole episode afresh.
        archive=root/'interrupted'/job['family']/(job_id+'_'+str(time.time_ns()))
        archive.parent.mkdir(parents=True,exist_ok=True)
        os.replace(dest,archive)
    previous = dest/'RESULT.json'
    if previous.exists():
        old = read(previous)
        require(old['status'] in ('ERROR','REJECTED') and old.get('worker_sha256') != sha(__file__)
                and not (dest/'episode.hdf5').exists(),
                'EXISTING_RESULT_REQUIRES_EXPLICIT_NEW_RECIPE_VERSION')
        previous.rename(dest/f'ERROR_PREVIOUS_{time.time_ns()}.json')
    dest.mkdir(parents=True,exist_ok=True)
    timings = {}
    started = phase = time.monotonic()
    env = nominal = renderer = nominal_renderer = file = None
    result = dict(job_id=job_id,family=job['family'],task=job['task'],split=job['split'],
                  parent=job['parent'],source_episode=job['episode'],status='RUNNING',
                  worker_sha256=sha(__file__),
                  training_eligible=False,full_official_horizon=smoke_steps is None)
    atomic(dest/'JOB.json',job)
    atomic(dest/'CONFIG.json',config)
    code=dest/'code';code.mkdir(exist_ok=True)
    package = Path(__file__).parent
    for source_file in (*package.rglob('*.py'), FRAME_HELPER):
        relative = source_file.name if source_file == FRAME_HELPER else source_file.relative_to(package)
        snapshot = code / relative
        if not snapshot.exists():
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            snapshot.write_bytes(source_file.read_bytes())
    atomic(dest/'STATUS.json',result)
    try:
        atomic(dest/'STATUS.json',dict(result,stage='LOADING_SOURCE'))
        dep = dependencies(not check_only,config['gpu'])
        source = load_source(dep,job)
        timings['source_verification_s'] = time.monotonic()-phase
        np = dep.np
        event = job['event']
        begin = event-config['warmup_transitions']
        require(begin >= source['span'][0] and event+config['onset_probe_transitions'] < source['span'][1],
                'INSUFFICIENT_SAME_SUBTASK_CONTEXT')
        count = len(source['states'])
        stop = count if smoke_steps is None else min(count,event+smoke_steps+1)
        phase = time.monotonic()
        atomic(dest/'STATUS.json',dict(result,stage='INITIALIZING_SIMULATOR'))
        env, initialization = make_env(dep,source,begin)
        cadence = dep.cadence_plan(source['states'][:,0],env.model_timestep)
        warmup = []
        warmup_history = {}
        if not check_only:
            renderer = dep.mujoco.Renderer(env.sim.model._model,height=256,width=256)
        for i in range(begin,event):
            report = fidelity(env,source['states'][i],dep)
            warmup.append(dict(frame=i,**report))
            atomic(dest/'NOMINAL_TRACE.json',warmup)
            assert_fidelity(report,config)
            if not check_only:
                poses = {}
                for view,camera in CAMERAS.items():
                    cid=env.sim.model.camera_name2id(camera);pose=np.eye(4)
                    pose[:3,:3]=np.asarray(env.sim.data.cam_xmat[cid]).reshape(3,3)
                    pose[:3,3]=env.sim.data.cam_xpos[cid];poses[view]=pose
                warmup_history[i] = dict(state=env.sim.get_state().flatten().copy(),
                    observation=dep.engine._observation_state(env._get_observations(force_update=True)),
                    frames=render_views(renderer,env,dep),poses=poses)
            native_step(env,source,i,cadence,dep)
        warmup.append(dict(frame=event,**fidelity(env,source['states'][event],dep)))
        atomic(dest/'NOMINAL_TRACE.json',warmup)
        assert_fidelity(warmup[-1],config)
        geometry = geometric_gate(env,job,dep)
        if job['family']=='D4':
            from .geometry import access_interference
            interference=access_interference(env,job,source,dep)
            require(interference['verified'],'NO_PROVEN_ACCESS_INTERFERENCE')
            geometry['access_interference']=interference
        timings['warmup_and_geometry_s'] = time.monotonic()-phase
        atomic(dest/'NOMINAL_CHECK.json',dict(initialization=initialization,warmup=warmup,geometry=geometry))
        if check_only:
            result.update(status='CPU_CONTINUITY_AND_GEOMETRY_PASS',warmup=warmup[-1],geometry=geometry)
            return result
        # A separately warmed control branch supplies actual same-action, same-camera
        # counterfactual observations. Ordinary robot movement cannot create onset.
        phase = time.monotonic()
        atomic(dest/'STATUS.json',dict(result,stage='INITIALIZING_NOMINAL_CONTROL'))
        nominal, _ = make_env(dep,source,begin)
        nominal_renderer=dep.mujoco.Renderer(nominal.sim.model._model,height=256,width=256)
        for i in range(begin,event):
            native_step(nominal,source,i,cadence,dep)
        require(np.allclose(env.sim.get_state().flatten(),nominal.sim.get_state().flatten(),rtol=0,atol=1e-10),
                'COUNTERFACTUAL_INITIAL_STATE_MISMATCH')
        before_frames = render_views(renderer,env,dep)
        nominal_before = render_views(nominal_renderer,nominal,dep)
        import imageio.v2 as imageio
        model_diff = {}
        for key in ('body_pos','body_quat','geom_pos','geom_quat','geom_rgba','cam_pos','cam_quat','site_pos','qpos0','dof_damping','body_mass'):
            a,b=np.asarray(getattr(env.sim.model,key)),np.asarray(getattr(nominal.sim.model,key))
            model_diff[key] = None if a.shape!=b.shape else float(np.max(np.abs(a-b),initial=0))
        atomic(dest/'COUNTERFACTUAL_BASELINE.json',dict(model_difference=model_diff,
            camera_difference={v:visible_evidence(before_frames[v],nominal_before[v],config,dep) for v in CAMERAS}))
        for view in CAMERAS:
            imageio.imwrite(dest/f'baseline_{view}_actual.png',before_frames[view])
            imageio.imwrite(dest/f'baseline_{view}_control.png',nominal_before[view])
        require(all(np.max(np.abs(before_frames[v].astype('int16')-nominal_before[v].astype('int16'))) <= 2 for v in CAMERAS),
                'COUNTERFACTUAL_PREINJECTION_IMAGE_MISMATCH')
        timings['counterfactual_initialization_s'] = time.monotonic()-phase
        # Keep the first rollout and its bounded history in memory. Recreating the
        # same primary environment a third time only wasted time and assets.
        event_state = env.sim.get_state().flatten().copy()
        partial = dest/'episode.hdf5.partial'
        file = dep.h5py.File(partial,'x')
        file.attrs.update(schema=SCHEMA,rgb_storage=SCHEMA,training_release_eligible=False,
                          primary_camera=CAMERAS['agent'],complete=False)
        sizes = stop-begin
        contact_values=file.create_dataset('contact_metrics_suffix',shape=(sizes,3),dtype='f8')
        contact_values.attrs['columns']='contact_count,max_depth_m,max_sampled_normal_force_N'
        contact_values.attrs['force_sampling']='observation_frame_end_of_interval_not_substep_peak'
        contact_valid=file.create_dataset('contact_metrics_suffix_valid',shape=(sizes,),dtype='bool')
        views = {v:file.create_dataset(f'camera_suffix/{v}/rgb_native256',shape=(sizes,256,256,3),
                 dtype='u1',chunks=(1,256,256,3),compression=config['compression']) for v in CAMERAS}
        for v in CAMERAS:
            file.create_dataset(f'camera_suffix/{v}/state_sha256',shape=(sizes,),dtype='S64')
            file.create_dataset(f'camera_suffix/{v}/world_from_gl',shape=(sizes,4,4),dtype='f8')
            cid = env.sim.model.camera_name2id(CAMERAS[v])
            f = 128./np.tan(np.deg2rad(float(env.sim.model.cam_fovy[cid]))/2.)
            file.create_dataset(f'camera_suffix/{v}/intrinsics_native256',data=[[f,0.,128.],[0.,f,128.],[0.,0.,1.]])
        actual_states = np.array(source['states'][:stop],copy=True)
        observations = np.stack(source['dataframe']['observation.state'].to_list())[:stop].astype('float32')
        times = source['dataframe']['timestamp'].to_numpy(dtype='float64')[:stop]
        require(np.allclose(np.diff(times),.05,rtol=0,atol=1e-4),'NONCONTINUOUS_20HZ_TIMELINE')
        evidence, onsets = {}, {v:None for v in CAMERAS}
        probe_end = min(stop,event+config['onset_probe_transitions']+1)
        live_onset=dict(injection=None,physical=None,visible_by_camera=onsets,visible_fused=None,
            visibility_status='INJECTION_NOT_YET_EXECUTED',probe_end_frame_exclusive=probe_end,
            positive_transitions=config['positive_transitions'])
        atomic(dest/'ONSET.json',live_onset)
        event_report = None
        nominal_post_trace=[]
        timings.update(render_s=0.,physics_s=0.,hdf5_write_s=0.,counterfactual_s=0.)
        for i in range(begin,stop):
            frame_started = time.monotonic()
            if i == event:
                require(np.allclose(env.sim.get_state().flatten(),event_state,rtol=0,atol=1e-10),'WARMUP_REPLAY_NOT_REPRODUCIBLE')
            cached = warmup_history.get(i)
            state = cached['state'] if cached is not None else env.sim.get_state().flatten().copy()
            actual_states[i] = state
            observations[i] = (cached['observation'] if cached is not None else
                dep.engine._observation_state(env._get_observations(force_update=True)))
            t = time.monotonic();frames = cached['frames'] if cached is not None else render_views(renderer,env,dep);timings['render_s'] += time.monotonic()-t
            t = time.monotonic()
            from .contact_metrics import snapshot
            contact=snapshot(env,geometry['target_geom_ids'],dep) if cached is None else dict(contact_count=0,max_depth_m=0.,max_sampled_normal_force_N=0.)
            contact_values[i-begin]=[contact['contact_count'],contact['max_depth_m'],contact['max_sampled_normal_force_N']]
            contact_valid[i-begin]=cached is None
            state_sha = hashlib.sha256(state.tobytes()).hexdigest()
            for view in CAMERAS:
                views[view][i-begin] = frames[view]
                file[f'camera_suffix/{view}/state_sha256'][i-begin] = state_sha
                if cached is not None:pose=cached['poses'][view]
                else:
                    cid = env.sim.model.camera_name2id(CAMERAS[view]);pose=np.eye(4)
                    pose[:3,:3]=np.asarray(env.sim.data.cam_xmat[cid]).reshape(3,3)
                    pose[:3,3]=env.sim.data.cam_xpos[cid]
                file[f'camera_suffix/{view}/world_from_gl'][i-begin]=pose
            timings['hdf5_write_s'] += time.monotonic()-t
            if event < i < probe_end:
                t = time.monotonic()
                measure=fidelity(nominal,source['states'][i],dep)
                nominal_post_trace.append(dict(frame=i,**measure))
                atomic(dest/'NOMINAL_POST_EVENT.json',nominal_post_trace)
                assert_fidelity(measure,config)
                nominal_frames = render_views(nominal_renderer,nominal,dep)
                actual_masks=target_mask(renderer,env,geometry['target_geom_ids'],dep)
                nominal_masks=target_mask(nominal_renderer,nominal,geometry['target_geom_ids'],dep)
                entry = {}
                for view in CAMERAS:
                    mask=actual_masks[view] | nominal_masks[view]
                    ev = visible_evidence(frames[view],nominal_frames[view],config,dep,mask)
                    ev.update(target_mask_pixels=int(mask.sum()),target_local_segmentation=True)
                    entry[view] = ev
                    if onsets[view] is None and ev['pass_threshold']:
                        onsets[view] = dict(frame=i,transition=i-1,observation_time_s=float(times[i]),
                                            simulated_time_s=float(state[0]),evidence=ev)
                        import imageio.v2 as imageio
                        imageio.imwrite(dest/f'onset_{view}_actual.png',frames[view])
                        imageio.imwrite(dest/f'onset_{view}_counterfactual.png',nominal_frames[view])
                        imageio.imwrite(dest/f'onset_{view}_target_mask.png',mask.astype('uint8')*255)
                        live_onset['visible_fused']=min((v for v in onsets.values() if v is not None),key=lambda v:v['frame'])
                        live_onset['visibility_status']='MEASURED_PAIRED_COUNTERFACTUAL'
                        atomic(dest/'ONSET.json',live_onset)
                evidence[str(i)] = entry
                timings['counterfactual_s'] += time.monotonic()-t
            if i == event:
                immediate_before = env.sim.get_state().flatten().copy()
                event_report = apply_mutation(env,job,dep)
                physical_after = env.sim.get_state().flatten().copy()
                require(np.linalg.norm(physical_after-immediate_before) > 1e-8,'INJECTION_DID_NOT_CHANGE_PHYSICS')
                physical_onset = dict(transition=i,simulated_time_s=float(state[0]),
                                      injection_wall_utc=utc(),
                                      observation_interval_s=[float(times[i]),float(times[i+1])],
                                      before_state_sha256=hashlib.sha256(immediate_before.tobytes()).hexdigest(),
                                      after_state_sha256=hashlib.sha256(physical_after.tobytes()).hexdigest(),
                                      qpos_delta_l2=float(np.linalg.norm(physical_after[1:1+env.sim.model.nq]-immediate_before[1:1+env.sim.model.nq])))
                live_onset.update(injection=dict(transition=i,simulated_time_s=float(state[0]),
                    wall_utc=physical_onset['injection_wall_utc'],sampling_phase='AFTER_FRAME_E_BEFORE_ACTION_E'),
                    physical=physical_onset,visibility_status='WAITING_FOR_VISIBLE_EVIDENCE')
                atomic(dest/'ONSET.json',live_onset)
            if i==probe_end-1 and not any(v is not None for v in onsets.values()):
                live_onset['visibility_status']='NOT_VISIBLE_WITHIN_PROBE_UNKNOWN'
                atomic(dest/'ONSET.json',live_onset)
                result['onset']=live_onset
                raise Rejected('NO_CONFIRMED_VISIBLE_ONSET_WITHIN_FIXED_PROBE_WINDOW')
            if event <= i < stop-1:
                t = time.monotonic();native_step(env,source,i,cadence,dep);timings['physics_s'] += time.monotonic()-t
                if event <= i < probe_end-1:
                    native_step(nominal,source,i,cadence,dep)
            if (i-begin)%25 == 0 or i==stop-1:
                atomic(dest/'STATUS.json',dict(result,frame=i,source_frames=count,frame_seconds=time.monotonic()-frame_started,
                                               elapsed_s=time.monotonic()-started,updated_utc=utc()))
                require(__import__('shutil').disk_usage(root).free > config['reserve_gib']*1024**3,'DISK_RESERVE_REACHED')
        # Assert source actions are unchanged; only observed state changes feed 26D.
        actions = source['lerobot_actions'][:stop-1].astype('float32')
        embodied, embodied_schema = dep.build_embodied_state_26d(observations,actions)
        combined = min((v for v in onsets.values() if v is not None),key=lambda v:v['frame'],default=None)
        labels = np.zeros(stop-1,'float32')
        valid = ((np.arange(stop-1) < event) & np.isin(source['stages'][:stop-1],
                 ['pick','place','articulate','open','close']))
        if combined is not None:
            first = combined['transition']; end = min(stop-1,first+config['positive_transitions'])
            labels[first:end] = 1.;valid[first:end] = True
        provenance_valid = np.ones(stop-1,bool)
        if begin>0:provenance_valid[begin-1] = False
        valid &= provenance_valid
        camera_labels={};camera_valid={}
        for view in CAMERAS:
            camera_labels[view]=np.zeros(stop-1,'float32')
            camera_valid[view]=(((np.arange(stop-1)<event) &
                np.isin(source['stages'][:stop-1],['pick','place','articulate','open','close'])) & provenance_valid)
            visible=onsets[view]
            if visible:
                first=visible['transition'];end=min(stop-1,first+config['positive_transitions'])
                camera_labels[view][first:end]=1.;camera_valid[view][first:end]=True
        videos = source['videos']
        onset = dict(injection=dict(transition=event,simulated_time_s=physical_onset['simulated_time_s'],
                     wall_utc=physical_onset['injection_wall_utc'],sampling_phase='AFTER_FRAME_E_BEFORE_ACTION_E'),
                     physical=physical_onset,visible_by_camera=onsets,visible_fused=combined,
                     visibility_status='MEASURED_PAIRED_COUNTERFACTUAL' if combined else 'NOT_VISIBLE_WITHIN_PROBE_UNKNOWN',
                     probe_end_frame_exclusive=probe_end,positive_transitions=config['positive_transitions'])
        metadata = dict(schema=SCHEMA,env_id=job['task'],source_dataset_root=str(source['root']),
            source_parquet_path=source['parquet_path'],source_episode_index=job['episode'],
            parent_source_id=job['parent'],task_split=job['split'],family=job['family'],
            official_prefix_videos=videos,first_simulated_frame=begin,source_frame_count=count,
            output_height=368,output_width=640,onset=onset,embodied_schema=embodied_schema,
            seam_transition=begin-1 if begin else None,initialization=initialization,
            nominal_continuity=warmup,geometry=geometry,full_official_horizon=smoke_steps is None,
            negative_supervision='ONLY_CONFIRMED_PRE_INJECTION_HISTORY',
            post_onset_unknown_masked=True,verification_supervision='UNKNOWN_MASKED',
            material_provenance='OFFICIAL_MODEL_XML_WITH_NATIVE_SIMULATOR_RENDER',
            job=job)
        fields = dict(state=observations,simulator_state=actual_states,action=actions,
            embodied_state=embodied,timestamps=times,runtime_sim_time=actual_states[:,0],
            frame_origin=(np.arange(stop)>=begin).astype('u1'),
            disturbance_labels=labels,verification_labels=np.zeros(stop-1,'float32'),
            disturbance_supervision_valid=valid,verification_supervision_valid=np.zeros(stop-1,bool),
            provenance_transition_valid=provenance_valid,subtask_idx=np.asarray(source['subtask_ids'][:stop]),
            source_frame_index=np.arange(stop),camera_timestamps_agent=times,camera_timestamps_wrist=times)
        for key, values in fields.items():file.create_dataset(key,data=values)
        for view in CAMERAS:
            file.create_dataset(f'disturbance_labels_{view}',data=camera_labels[view])
            file.create_dataset(f'disturbance_supervision_valid_{view}',data=camera_valid[view])
        file.create_dataset('metadata_json',data=json.dumps(metadata,default=lambda v:v.tolist() if hasattr(v,'tolist') else str(v)))
        file.attrs.update(complete=True,smoke_only=smoke_steps is not None,
                          training_release_eligible=False,onset_supervision_candidate=combined is not None,
                          agent_onset_known=onsets['agent'] is not None,dual_onset_known=combined is not None)
        file.flush();file.close();file=None
        final = dest/'episode.hdf5';os.replace(partial,final)
        atomic(dest/'ONSET.json',onset)
        result.update(status='SMOKE_COMPLETE' if smoke_steps else ('GENERATED_ONSET_VALID' if combined else 'GENERATED_ONSET_UNKNOWN'),
            training_eligible=False,onset_supervision_candidate=combined is not None,hdf5=str(final),
            hdf5_sha256=sha(final),onset=onset,frames=stop,simulated_frames=stop-begin,
            primary_views=list(CAMERAS),warmup=warmup[-1],geometry=geometry)
        return result
    except Exception as error:
        result.update(status='REJECTED' if isinstance(error,Rejected) else 'ERROR',
                      reason=str(error),error_type=type(error).__name__)
        raise
    finally:
        if file is not None:file.close()
        if renderer is not None:renderer.close()
        if nominal_renderer is not None:nominal_renderer.close()
        if env is not None:env.close()
        if nominal is not None:nominal.close()
        result.update(timings=timings,wall_seconds=time.monotonic()-started,finished_utc=utc())
        atomic(dest/'RESULT.json',result)
        atomic(dest/'STATUS.json',result)
        append(root/'EVENTS.jsonl',result)
