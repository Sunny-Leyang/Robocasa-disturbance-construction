"""Enumerate official parents and derive conservative task-grounded proposals.

Only the fixed Q9 Pretrain tasks are considered. Missing assets or ambiguous
object roles produce explicit skips; they never create substitute tasks.
"""
from pathlib import Path
import hashlib
import inspect
import json
import time

from .common import atomic,fingerprint,read,sha,utc


def inventory(root):
    from rpcl_generation_v2 import official_composite_registry
    root=Path(root)
    registry=official_composite_registry('/workspace/robocasa/robocasa/utils/dataset_registry.py')
    import pyarrow.parquet as pq
    rows=[]
    for owner in read(root/'TASK_SPLIT.json')['owners']:
        relative=registry[owner['task']]['pretrain']['human_path']
        source=Path('/data/robocasa')/relative/'lerobot'
        episodes=[];missing=[];unannotated=[];annotation_rejected=[]
        qa_path=source/'subtask_annotation_qa_20261109.json'
        # New annotations are eligible only when official rules have no hard
        # issues or unresolved review notes. Missing QA retains the historical
        # source policy; this does not retroactively relabel accepted data.
        blocked={row['episode'] for row in read(qa_path).get('episodes',[])
                 if row.get('issues') or row.get('review')} if qa_path.exists() else set()
        metadata=source/'meta/episodes.jsonl'
        if metadata.exists():
            records=[json.loads(line) for line in metadata.read_text().splitlines() if line.strip()]
            for record in records:
                ep=int(record['episode_index']);stem=f'episode_{ep:06d}'
                if ep in blocked:
                    annotation_rejected.append(ep);continue
                parquet=next((source/'data').glob(f'*/{stem}.parquet'),None)
                required=[source/f'extras/{stem}/states.npz',source/f'extras/{stem}/model.xml.gz',
                          source/f'extras/{stem}/ep_meta.json']
                videos=[next((source/'videos').glob(f'*/observation.images.{camera}/{stem}.mp4'),None)
                        for camera in ('robot0_agentview_right','robot0_eye_in_hand')]
                if parquet and all(p.is_file() for p in required) and all(v is not None for v in videos):
                    names=set(pq.ParquetFile(parquet).schema_arrow.names)
                    if not {'annotation.human.subtask_stage','annotation.human.subtask_name','subtask_idx'}.issubset(names):
                        unannotated.append(ep);continue
                    episodes.append(dict(episode=ep,frames=int(record['length'])))
                else:missing.append(ep)
        rows.append(dict(**owner,source_root=str(source),official_registry_path=relative,
            parents=episodes,available_parents=len(episodes),incomplete_parents=missing,unannotated_parents=unannotated,
            official_annotation_review_or_flagged=annotation_rejected,
            status='AVAILABLE' if episodes else 'MISSING_REQUIRED_OFFICIAL_ANNOTATIONS' if unannotated
            else 'OFFICIAL_ANNOTATIONS_REQUIRE_REVIEW' if annotation_rejected else 'MISSING_SOURCE_OR_MODALITIES'))
    result=dict(at_utc=utc(),domain='pretrain',tasks=rows,
        total_available_parents=sum(r['available_parents'] for r in rows),
        available_tasks=sum(bool(r['parents']) for r in rows),
        task_count=24,target_test_not_included=True)
    atomic(root/'PARENT_INVENTORY.json',result)
    return result


def source_pin(dep,source,task,episode):
    root=source['root'];registry=dep.official_composite_registry('/workspace/robocasa/robocasa/utils/dataset_registry.py')
    from robosuite.environments.base import REGISTERED_ENVS
    definition=Path(inspect.getfile(REGISTERED_ENVS[task]))
    records=[json.loads(s) for s in (root/'meta/episodes.jsonl').read_text().splitlines() if s.strip()]
    record,=[r for r in records if int(r['episode_index'])==episode]
    relatives=['extras/dataset_meta.json','meta/info.json','meta/tasks.jsonl','meta/episodes.jsonl',
        f'extras/episode_{episode:06d}/ep_meta.json',f'extras/episode_{episode:06d}/states.npz',
        f'extras/episode_{episode:06d}/model.xml.gz',str(Path(source['parquet_path']).relative_to(root))]
    return dict(root=str(root),task=task,episode_index=episode,domain='pretrain',kind='composite',
        official_registry_path=registry[task]['pretrain']['human_path'],parquet=relatives[-1],
        files={p:sha(root/p) for p in relatives},episode_metadata=record,
        task_definition_path=str(definition),task_definition_sha256=sha(definition))


def object_geometry(env,dep):
    from .worker import body_geoms
    model=env.sim.model
    physical={g for g in range(model.ngeom) if model.geom_contype[g] or model.geom_conaffinity[g]}
    objects={name:body_geoms(model,body)&physical for name,body in env.obj_body_id.items()}
    fingers={g for g,b in enumerate(model.geom_bodyid)
        if 'gripper' in (model.body_id2name(int(b)) or '') and g in physical}
    return objects,fingers


def touching(data,objects,fingers):
    found={}
    for contact in data.contact[:data.ncon]:
        if contact.dist>0:continue
        for name,geoms in objects.items():
            if ((contact.geom1 in geoms and contact.geom2 in fingers) or
                (contact.geom2 in geoms and contact.geom1 in fingers)):
                found[name]=found.get(name,0)+1
    return found


def spans(source,dep):
    stages,names,ids=dep.annotations(source['root'],source['dataframe'])
    result=[];i=0
    while i<len(stages):
        a,b=dep.subtask_span(stages,names,ids,i) if i<len(stages)-1 and int(ids[i])>=0 else (i,i+1)
        if b-a>=30 and stages[a] in ('pick','place'):
            result.append((a,b,stages[a],names[a]))
        i=b
    return stages,names,ids,result


def access_subtask_is_grounded(task,name,episode_meta):
    """Resolve fixture-local task names without inventing an access operation.

    The pinned official StackCans labeler calls its cabinet-local operation
    StackCan. Its fixture and original episode instruction must also identify
    the cabinet; the later geometric obstruction proof remains mandatory.
    """
    if any(term in name.lower() for term in ('cabinet','fridge','drawer')):
        return True
    if task!='StackCans' or name!='StackCan':return False
    refs=episode_meta.get('fixture_refs',{})
    cabinet=refs.get('cab')
    return bool(isinstance(cabinet,str) and cabinet and
                'cabinet' in episode_meta.get('lang','').lower())


def contact_scan(env,source,a,b,objects,fingers,dep,status_path):
    from .worker import require
    cache_root=Path(__import__('os').environ.get('EVERT_V2_CACHE_ROOT','/data/rpcl/evert_disturbance_20261203/v2/cache'))
    key=fingerprint(dict(states_sha=sha(source['root']/f'extras/episode_{source["episode_index"]:06d}/states.npz') if 'episode_index' in source else hashlib.sha256(source['states'][a:b].tobytes()).hexdigest(),
        start=a,end=b,model_sha256=hashlib.sha256(source['model_xml'].encode()).hexdigest(),objects={k:sorted(v) for k,v in objects.items()},fingers=sorted(fingers),revision=2))
    cache=cache_root/'native_grasp'/(key+'.json')
    if cache.exists():return [(int(i),contacts) for i,contacts in read(cache)['rows']]
    rows=[]
    for i in range(a,b):
        env.sim.set_state_from_flattened(source['states'][i]);env.sim.forward()
        rows.append((i,touching(env.sim.data,objects,fingers)))
        if (i-a)%100==0:atomic(status_path,dict(stage='NATIVE_CONTACT_SCAN',frame=i,updated_utc=utc()))
    atomic(cache,dict(rows=rows))
    return rows


def propose(root,task,episode,round_index):
    from .worker import dependencies,make_env,geometric_gate,Rejected,body_geoms,initialize,fidelity,assert_fidelity,native_step
    from .geometry import collision_points
    import copy
    root=Path(root);config=read(root/'CONFIG.json');dep=dependencies(False,3);np=dep.np
    entry,=[r for r in read(root/'PARENT_INVENTORY.json')['tasks'] if r['task']==task]
    folder=root/'proposals'/task/f'ep{episode:06d}_round{round_index:02d}'
    folder.mkdir(parents=True,exist_ok=True);out=folder/'PROPOSAL.json';status=folder/'STATUS.json'
    if out.exists():return read(out)
    atomic(status,dict(stage='LOADING_OFFICIAL_PARENT',updated_utc=utc()))
    source=dep.engine._load_episode(Path(entry['source_root']),episode);source['root']=Path(entry['source_root'])
    needed={'annotation.human.subtask_stage','annotation.human.subtask_name','subtask_idx'}
    if not needed.issubset(source['dataframe'].columns):
        result=dict(status='MISSING_REQUIRED_OFFICIAL_ANNOTATIONS',task=task,episode=episode,round=round_index,jobs=[],rejected=['MISSING_REQUIRED_OFFICIAL_ANNOTATIONS'])
        atomic(out,result);return result
    stages,names,ids,runs=spans(source,dep);family=entry['family']
    runs=[r for r in runs if r[2]==('pick' if family=='D1' else 'place')]
    if not runs:
        result=dict(status='NO_VALID_MANIPULATION_SPAN',task=task,episode=episode,round=round_index,jobs=[])
        atomic(out,result);return result
    offset=(round_index-1)%len(runs);runs=runs[offset:]+runs[:offset]
    historical=[]
    reference=Path(config['source_dataset_root'])/'QUEUE.json'
    if reference.exists():
        historical=[job for job in read(reference)['jobs'] if job['family']==family and job['task']==task and job['episode']==episode]
    env,_=make_env(dep,source,runs[0][0]);jobs=[];rejected=[];trials=[]
    try:
        pin=source_pin(dep,source,task,episode);objects,fingers=object_geometry(env,dep)
        cfgs={row['name']:row for row in source['episode_meta']['object_cfgs']}
        angle0=2*np.pi*((episode+round_index*3)%16)/16
        directions=[np.array([np.cos(angle0+k*np.pi/4),np.sin(angle0+k*np.pi/4),0.]) for k in range(8)]
        attempt=0;limit=config.get('search_max_trials',24);continuity_cache={}
        cadence=dep.cadence_plan(source['states'][:,0],env.model_timestep)
        for a,b,stage,name in runs[:4]:
            atomic(status,dict(stage='GROUNDING_ROLE',subtask_start=a,subtask_end=b,updated_utc=utc()))
            proposals=[];native=None
            if family=='D1':
                contacts=contact_scan(env,source,a,b,objects,fingers,dep,status)
                contact=next(((frame,max(found,key=found.get)) for frame,found in contacts if found),None)
                if contact is None:rejected.append('NO_NATIVE_GRIPPER_OBJECT_CONTACT');continue
                first,role=contact
                for margin in (5,8,12):
                    event=first-margin
                    if event<a+8 or event+16>=b:continue
                    cert=dict(status='NATIVE_PRECONTACT_CERTIFIED',version='evert-native-parent-scan/2',
                        target_object=role,target_collision_geom_ids=sorted(objects[role]),gripper_collision_geom_ids=sorted(fingers),
                        first_native_contact_frame=first,intervention_frame=event,margin_frames=margin,
                        source_root=str(source['root']),source_episode_index=episode,source_parquet_sha256=sha(source['parquet_path']),
                        source_event_state_sha256=hashlib.sha256(source['states'][event].tobytes()).hexdigest(),
                        contact_sampling='OFFICIAL_RECORDED_STATE_GEOMETRY_EVERY_NATIVE_OBSERVATION_FRAME')
                    for distance in (.10,.07,.14):
                        for direction in directions:proposals.append((event,role,dict(object_name=role,joint_name=None,delta_xyz=(distance*direction).tolist()),cert))
                if not proposals:rejected.append('CONTACT_HAS_NO_COMPLETE_CONTEXT');continue
            else:
                event=min(b-18,a+12+8*((round_index-1)%5))
                if event<a+8:continue
                rows=contact_scan(env,source,a,min(b,a+20),objects,fingers,dep,status);totals={}
                for _,found in rows:
                    for obj,count in found.items():totals[obj]=totals.get(obj,0)+count
                carried=max(totals,key=totals.get) if totals else None
                releases=[i for i in range(a+8,b-8) if source['env_actions'][i-1,6]>.1 and source['env_actions'][i,6]<-.1]
                release=releases[0] if releases else b-8
                env.sim.set_state_from_flattened(source['states'][release]);env.sim.forward()
                eef=env.robots[0].eef_site_id;sid=eef['right'] if isinstance(eef,dict) else eef
                destination=np.asarray(env.sim.data.site_xpos[sid]).copy()
                if family=='D2':
                    receivers=[]
                    for obj,cfg in cfgs.items():
                        groups=cfg.get('info',{}).get('groups_containing_sampled_obj',[])
                        if obj==carried or obj not in objects or 'receptacle' not in groups:continue
                        pos=env.sim.data.body_xpos[env.obj_body_id[obj]];distance=float(np.linalg.norm(pos[:2]-destination[:2]))
                        if distance<.20:receivers.append((distance,obj))
                    receivers.sort()
                    if not receivers or (len(receivers)>1 and receivers[1][0]-receivers[0][0]<.025):
                        rejected.append('AMBIGUOUS_OR_MISSING_MOVABLE_RECIPIENT');continue
                    role=receivers[0][1];event=min(event,release-8)
                    if event<a+8 or event+16>=b:continue
                    for distance in (.10,.07,.14):
                        for direction in directions:proposals.append((event,role,dict(object_name=role,joint_name=None,delta_xyz=(distance*direction).tolist()),None))
                elif family=='D3':
                    distractors=[obj for obj in cfgs if obj.startswith('distr') and obj in objects and obj!=carried]
                    if not distractors or carried is None:rejected.append('NO_INDEPENDENT_DISTRACTOR_OR_HELD_OBJECT_PROOF');continue
                    role=distractors[(round_index-1)%len(distractors)]
                    env.sim.set_state_from_flattened(source['states'][min(event+8,b-1)]);env.sim.forward();future=np.asarray(env.sim.data.site_xpos[sid]).copy()
                    env.sim.set_state_from_flattened(source['states'][event]);env.sim.forward()
                    _,pose,_=dep.engine._object_pose(env,role);points=collision_points(env.sim.model,env.sim.data,objects[role],dep.mujoco)
                    if points is None:rejected.append('UNSUPPORTED_DISTRACTOR_GEOMETRY');continue
                    bottom=float(points[:,2].min());model=env.sim.model;tops=[]
                    for g in range(model.ngeom):
                        if not (model.geom_contype[g] or model.geom_conaffinity[g]):continue
                        if int(model.geom_type[g])!=int(dep.mujoco.mjtGeom.mjGEOM_BOX):continue
                        if not any(t in (model.geom_id2name(g) or '') for t in ('counter','island','table')):continue
                        rot=env.sim.data.geom_xmat[g].reshape(3,3)
                        if rot[2,2]<.999999:continue
                        top=float(env.sim.data.geom_xpos[g,2]+model.geom_size[g,2]);tops.append(top)
                    tops=sorted(set(round(top,8) for top in tops),key=lambda z:abs(z-future[2]))
                    if not tops:rejected.append('NO_SUPPORTED_WORKSPACE_POINT');continue
                    # Each XY is evaluated against real physical support, including
                    # coplanar box unions. Visual bounding boxes never count.
                    for radius in (.06,.12,.18):
                        for direction in directions:
                            xy=future[:2]+radius*direction[:2]
                            for top in tops[:2]:
                                delta=np.r_[xy-pose[:2],top-bottom]
                                if .02<=np.linalg.norm(delta)<=1.:
                                    proposals.append((event,role,dict(object_name=role,joint_name=None,delta_xyz=delta.tolist()),None))
                else:
                    if not access_subtask_is_grounded(task,name,source['episode_meta']):
                        rejected.append('PLACE_NOT_GROUNDED_TO_ACCESS_FIXTURE');continue
                    refs=source['episode_meta'].get('fixture_refs',{})
                    cabinets=[value for key,value in refs.items() if any(t in key.lower() for t in ('cab','fridge','pantry'))]
                    for candidate_event in (event,min(b-18,event+8),min(b-18,event+16)):
                        env.sim.set_state_from_flattened(source['states'][candidate_event]);env.sim.forward();hinges=[]
                        for j in range(env.sim.model.njnt):
                            joint=env.sim.model.joint_id2name(j) or ''
                            if int(env.sim.model.jnt_type[j])!=int(dep.mujoco.mjtJoint.mjJNT_HINGE):continue
                            if not any(joint.startswith(cab+'_') for cab in cabinets) or 'door' not in joint:continue
                            value=float(env.sim.data.qpos[env.sim.model.jnt_qposadr[j]])
                            if abs(value)>.4:hinges.append((abs(value),joint,value))
                        for _,joint,value in sorted(hinges,reverse=True):
                            for fraction in (.35,.5,.65):
                                proposals.append((candidate_event,joint,dict(object_name=None,joint_name=joint,post_qpos=[value*fraction]),None))
                    if not proposals:rejected.append('NO_OPEN_RELEVANT_ACCESS_HINGE');continue
            # Historical recipes are optional proposal seeds only. All geometry
            # and current no-intervention continuity checks still run afresh;
            # no historical simulated frames are copied into generated suffixes.
            seeds=[]
            for old in historical:
                old_event=old['event'];old_role=old['mutation'].get('object_name') or old['mutation'].get('joint_name')
                if not a+8<=old_event<b-16:continue
                if family=='D3' and (old_role not in objects or not old_role.startswith('distr')):continue
                if family=='D1':continue
                seeds.append((old_event,old_role,old['mutation'],None))
            # Reserve room for newly searched geometry and grounded old seeds.
            if seeds:proposals=seeds[:2]+proposals
            if not proposals:rejected.append('NO_BOUNDED_ROLE_AND_DISPLACEMENT')
            # Round rotates the bounded proposal list, providing new physical
            # interventions instead of repeating an identical failed recipe.
            if proposals:
                shift=((round_index-1)*5)%len(proposals);proposals=proposals[shift:]+proposals[:shift]
                remaining=min(max(0,limit-attempt),max(6,limit//min(4,len(runs))))
                if len(proposals)>remaining and remaining>0:
                    indices=np.linspace(0,len(proposals)-1,remaining,dtype=int)
                    proposals=[proposals[int(i)] for i in indices]
            for event,role,mutation,native in proposals:
                if attempt>=limit:break
                if event in continuity_cache and not continuity_cache[event]['passed']:continue
                attempt+=1;atomic(status,dict(stage='GEOMETRY_SEARCH',frame=event,trial=attempt,subtask_start=a,updated_utc=utc()))
                job=dict(family=family,task=task,split=entry['split'],episode=episode,event=event,source_pin=pin,mutation=mutation,
                    native_contact=native,recipe_only=True,recipe_provenance=dict(type='BOUNDED_NATIVE_ROLE_GEOMETRY_SEARCH_V2',
                    source_root=str(source['root']),subtask=dict(start=a,end=b,stage=stage,name=name),role=role,round=round_index,carried_object=carried if family!='D1' else None),
                    parent=fingerprint(dict(task=task,episode=episode,source=str(source['root'].resolve()))),
                    generation_revision='bounded_search_v2',production_round=round_index)
                env.sim.set_state_from_flattened(source['states'][event]);env.sim.forward()
                try:
                    certificate=geometric_gate(env,job,dep)
                    if family=='D4':
                        from .geometry import access_interference
                        context=dict(source,span=(a,b));interference=access_interference(env,job,context,dep)
                        if not interference['verified']:raise Rejected('NO_PROVEN_ACCESS_INTERFERENCE')
                        certificate['access_interference']=interference
                except Rejected as error:
                    trials.append(dict(event=event,mutation=mutation,reason=str(error)));rejected.append(str(error));continue
                # Check a continuous no-intervention history before any RGB
                # rendering. Reuse this scene, but explicitly restore physics and
                # controller targets; never carry goals from the preceding trial.
                if event not in continuity_cache:
                    begin=event-config['warmup_transitions'];end=min(len(source['states']),event+config['nominal_check_transitions']+1)
                    env.sim.set_state_from_flattened(source['states'][begin]);env.sim.data.qacc_warmstart[:]=0;env.sim.forward();initialize(env,dep)
                    trace=[];failure=None
                    for frame in range(begin,end):
                        atomic(status,dict(stage='CONTINUITY_PREFLIGHT',frame=frame,trial=attempt,updated_utc=utc()))
                        metrics=fidelity(env,source['states'][frame],dep);trace.append(dict(frame=frame,**metrics))
                        try:assert_fidelity(metrics,config)
                        except Rejected as error:failure=str(error);break
                        if frame+1<end:native_step(env,source,frame,cadence,dep)
                    continuity_cache[event]=dict(passed=failure is None,reason=failure,trace=trace)
                    atomic(folder/'CONTINUITY_PREFLIGHT.json',continuity_cache)
                if not continuity_cache[event]['passed']:
                    rejected.append(continuity_cache[event]['reason']);trials.append(dict(event=event,reason=continuity_cache[event]['reason'],stage='CONTINUITY_PREFLIGHT'));continue
                job['search_trial']=attempt;job['discovery_geometry']=certificate;job['continuity_preflight']=dict(passed=True,frames=len(continuity_cache[event]['trace']));job['id']=fingerprint(job);jobs.append(job)
                break
            if jobs or attempt>=limit:break
        result=dict(status='PROPOSED' if jobs else 'NO_VERIFIED_ROLE_AND_GEOMETRY',task=task,episode=episode,round=round_index,
            jobs=jobs,rejected=rejected,search_trials=trials,search_attempts=attempt,updated_utc=utc())
        atomic(out,result);atomic(status,dict(stage='COMPLETE',status=result['status'],updated_utc=utc()));return result
    finally:env.close()
