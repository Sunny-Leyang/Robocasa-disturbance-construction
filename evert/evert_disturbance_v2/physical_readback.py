"""Independent recorded-state audit with native-pair contact references and bounded D4 collision."""
from pathlib import Path
import json,time
from .common import atomic,read,sha,utc,fingerprint


def readback(path):
    import h5py
    import numpy as np
    from .worker import dependencies,load_source,make_env,geometric_gate,body_geoms,fidelity,native_step,assert_fidelity
    from .quality import contact_limit
    path=Path(path);root=path.parents[3];config=read(root/'CONFIG.json');started=time.monotonic()
    with h5py.File(path) as h:
        meta=json.loads(h['metadata_json'][()]);job=meta['job'];saved=h['simulator_state'][:];event=meta['onset']['injection']['transition']
    progress=path.parent/'READBACK_STATUS.json'
    def update(stage,frame=None):atomic(progress,dict(stage=stage,frame=frame,updated_utc=utc()))
    update('LOADING');dep=dependencies(False,3);source=load_source(dep,job)
    # One restored environment supplies both no-intervention replay and static
    # geometry. It is never shared across independent source XMLs/controllers.
    update('INITIALIZING');env,_=make_env(dep,source,meta['first_simulated_frame'])
    try:
        trace=[];nominal_error=None;cadence=dep.cadence_plan(source['states'][:,0],env.model_timestep)
        stop=min(len(saved),event+config['nominal_check_transitions']+1)
        for frame in range(meta['first_simulated_frame'],stop):
            update('NOMINAL_CONTINUITY',frame);metrics=fidelity(env,source['states'][frame],dep);trace.append(dict(frame=frame,**metrics))
            try:assert_fidelity(metrics,config)
            except ValueError as error:nominal_error=str(error);break
            if frame+1<stop:native_step(env,source,frame,cadence,dep)
        env.sim.set_state_from_flattened(saved[event]);env.sim.forward();before=env.sim.get_state().flatten().copy()
        geometry=geometric_gate(env,job,dep)
        if job['family']=='D4':
            from .geometry import access_interference
            interference=access_interference(env,job,source,dep)
            if not interference['verified']:nominal_error='NO_PROVEN_ACCESS_INTERFERENCE'
            geometry['access_interference']=interference
        assert np.array_equal(before,env.sim.get_state().flatten())
        model=env.sim.model;targets=set(geometry['target_geom_ids'])
        protected={g for g,b in enumerate(model.geom_bodyid) if (model.body_id2name(int(b)) or '').startswith(('robot','gripper'))}
        for body in env.obj_body_id.values():protected.update(body_geoms(model,body))
        protected-=targets;soft=set()
        for obj in source['episode_meta'].get('object_cfgs',[]):
            if obj.get('info',{}).get('cat','').lower() in config['d4_soft_categories'] and obj['name'] in env.obj_body_id:
                soft.update(body_geoms(model,env.obj_body_id[obj['name']]))
        fk=dep.mujoco.MjData(model._model)
        def restore(state):
            fk.qpos[:]=state[1:1+model.nq];fk.qvel[:]=state[1+model.nq:];fk.time=state[0];dep.mujoco.mj_forward(model._model,fk)
        def relevant():
            for c in fk.contact[:fk.ncon]:
                if not ((c.geom1 in targets and c.geom2 in protected) or (c.geom2 in targets and c.geom1 in protected)):continue
                names=sorted((model.geom_id2name(int(c.geom1)),model.geom_id2name(int(c.geom2))))
                yield c,names,'|'.join(names)
        key=fingerprint(dict(source=job['source_pin']['files'],targets=sorted(targets),protected=sorted(protected),revision=2))
        cache=root/'cache'/'native_contact'/(key+'.json')
        if cache.exists():native=read(cache)
        else:
            peaks={}
            for frame,state in enumerate(source['states']):
                if frame%50==0:update('OFFICIAL_CONTACT_BASELINE',frame)
                restore(state)
                for c,names,pair in relevant():peaks[pair]=max(peaks.get(pair,0),max(0.,-float(c.dist)))
            native=dict(at_utc=utc(),source_signature=key,frames=len(source['states']),pair_peak_depth_m=peaks)
            atomic(cache,native)
        eef=env.robots[0].eef_site_id;ids=list(eef.values()) if isinstance(eef,dict) else [eef]
        peak_depth=peak_step=0.;worst=None;previous=None;violations=[];contact_frames=0;pair_stats={};run=longest=0
        for frame in range(event,len(saved)):
            if (frame-event)%50==0:update('RECORDED_PHYSICS',frame)
            restore(saved[frame]);current=fk.site_xpos[ids].copy()
            if previous is not None:peak_step=max(peak_step,float(np.linalg.norm(current-previous,axis=1).max()))
            previous=current;contact_frame=False
            for c,names,pair in relevant():
                depth=max(0.,-float(c.dist));other=int(c.geom2 if c.geom1 in targets else c.geom1)
                reference=native['pair_peak_depth_m'].get(pair,0.)
                if job['family']=='D4':
                    # Later collision is the intended access-blocking effect;
                    # the injection and its complete sweep already passed strict
                    # collision/clearance checks. Bound solver overlap separately.
                    limit=config['d4_post_collision_max_m']
                    category='D4_EXPECTED_POST_INJECTION_CONTACT'
                else:
                    limit=contact_limit(names,reference,config,soft=False);category='NATIVE_REFERENCED_CONTACT'
                stats=pair_stats.setdefault(pair,dict(peak_m=0.,allowed_m=limit,native_peak_m=reference,frames=0,category=category))
                stats['peak_m']=max(stats['peak_m'],depth)
                if depth>.001:stats['frames']+=1;contact_frame=True
                if depth>limit and len(violations)<40:
                    violations.append(dict(frame=frame,pair=pair,depth_m=depth,allowed_m=limit,native_peak_m=reference))
                if depth>peak_depth:peak_depth=depth;worst=dict(frame=frame,geom1=names[0],geom2=names[1],penetration_m=depth)
            if contact_frame:contact_frames+=1;run+=1;longest=max(longest,run)
            else:run=0
        passed=not violations and peak_step<=.25 and nominal_error is None
        report=dict(at_utc=utc(),path=str(path),artifact_sha256=sha(path),status='PHYSICAL_READBACK_PASS' if passed else 'REQUIRES_PHYSICAL_REVIEW',
            policy='native_referenced_contacts_and_d4_expected_collision_v2',quality_policy=config['fidelity_policy'],
            geometry=geometry,frames_checked=len(saved)-event,max_affected_vs_robot_object_penetration_m=peak_depth,worst_contact=worst,
            max_eef_displacement_per_50ms_m=peak_step,nominal_control_error=nominal_error,nominal_control_trace=trace,
            policy_violations=violations,contact_pairs=pair_stats,native_contact_reference_path=str(cache),native_contact_reference_sha256=sha(cache),
            contact_over_1mm_frames=contact_frames,longest_contact_over_1mm_frames=longest,
            max_allowed_d4_post_collision_m=config['d4_post_collision_max_m'],wall_seconds=time.monotonic()-started,
            note='D4 may physically collide after a safe injection; >5mm overlap remains review. Contact force is not inferred from penetration alone.')
        atomic(path.parent/'PHYSICAL_READBACK.json',report);update('COMPLETE');return report
    finally:env.close()
