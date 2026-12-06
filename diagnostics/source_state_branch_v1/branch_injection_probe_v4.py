"""Experimental direct-event restore; no historical prefix replay or production credit."""
import os,sys,json,copy,hashlib,random,time
from pathlib import Path
os.environ.update(CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
import numpy as np
RT='/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_restock_ep25_e694_v1_source_corrected_static_v1/continuous_prefix/prefix_runtime_v5'
sys.path[:0]=[RT,'/workspace/robocasa','/workspace/robosuite','/workspace/data_construction']
import robocasa_event_injection_streaming as E
from rpcl_native_cadence import cadence_plan,step_native_interval
P=Path('/data/rpcl/rpcl_source_state_branch_20261124_v1');sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
ident=sys.argv[1];bindings=[]
for v in (1,2):bindings+=json.loads(Path(f'/data/rpcl/rpcl_production_first_20261124_v1/SCREEN_BINDINGS.v{v}.json').read_text())
r=next(x for x in bindings if x['id']==ident);assert r['cpu_probe_admitted'];pin=r['source_pin'];root=Path(pin['root']);assert sha(r['candidate'])==r['candidate_sha256'];assert sha(r['canonical']['spec'])==r['spec_sha256']
for rel,h in pin['files'].items():assert sha(root/rel)==h
assert sha(pin['task_definition_path'])==pin['task_definition_sha256'];candidate=json.loads(Path(r['candidate']).read_text());ep=E._load_episode(root,r['episode']);states=ep['states'];event=r['event'];assert hashlib.sha256(states[event].tobytes()).hexdigest()==candidate['candidate_event']['source_state_sha256']
random.seed(47);np.random.seed(47);args=E._load_dataset_meta(root)['env_args'];kw=copy.deepcopy(args['env_kwargs']);kw.update(env_name=r['task'],has_renderer=False,has_offscreen_renderer=False,use_camera_obs=False,ignore_done=True,seed=47)
D=P/(ident+'_injection_probe_v4');D.mkdir(parents=True,exist_ok=False);env=E.robosuite.make(**kw)
try:
 E.reset_to(env,dict(states=states[event],model=ep['model_xml'],ep_meta=json.dumps(ep['episode_meta'])))
 sim=env.sim;model=sim.model;data=sim.data;initial=sim.get_state().flatten().copy();assert np.array_equal(initial,states[event]),'INITIAL_STATE_CHANGED';t=float(data.time);sim.forward();assert float(data.time)==t and np.array_equal(sim.get_state().flatten(),initial),'FORWARD_ADVANCED_STATE'
 controller_reinitialization=[]
 for robot in env.robots:
  composite=robot.composite_controller
  for name,controller in composite.part_controllers.items():
   controller.update(force=True);controller_reinitialization.append(dict(part=name,method='update(force=True) followed by composite.reset()'))
  composite.update_state();composite.reset()
 assert np.array_equal(sim.get_state().flatten(),initial),'CONTROLLER_REINIT_CHANGED_STATE'
 plan=cadence_plan(states[:,0],float(model.opt.timestep));horizon=16;assert event+horizon<len(states)
 npz=np.load(root/f'extras/episode_{r["episode"]:06d}/states.npz',allow_pickle=False)
 manifest=dict(experimental_only=True,contract='SOURCE_STATE_BRANCH_EXPERIMENT_V1_NOT_PRODUCTION',candidate_id=ident,parent=r['parent'],task=r['task'],family=r['family'],split=r['split'],episode=r['episode'],event=event,candidate_sha256=r['candidate_sha256'],spec_sha256=r['spec_sha256'],source_pin=pin,source_npz_fields=npz.files,state_layout=dict(nq=int(model.nq),nv=int(model.nv),na=int(model.na),nmocap=int(model.nmocap),flattened_length=len(initial)),restored_fields=['time','qpos','qvel'],unrecorded_fields=['act','ctrl','mocap_pos','mocap_quat','qacc_warmstart','controller_goals','gripper_current_action'],controller_initialization='official_current_pose_controller_reinitialization_not_source_history',controller_reinitialization=controller_reinitialization,historical_prefix_simulated=False,simulation_start_source_frame=event,rendered=False,source_model_xml_sha256=hashlib.sha256(ep['model_xml'].encode()).hexdigest(),code_sha256=sha(__file__),actuator_ctrlrange=np.asarray(model.actuator_ctrlrange).tolist(),actuator_ctrllimited=np.asarray(model.actuator_ctrllimited).tolist())
 assert (r['task'],r['episode'],event)==('PackIdenticalLunches',6,204)
 baseline_path=P/(ident+'_controller_reset_v2')/'RESULT.v1.json';baseline=json.loads(baseline_path.read_text());assert baseline['local_source_fidelity']=='PASS' and baseline['continuation_transitions']==16
 CODE=Path('/data/rpcl/RPCL_D1_D4_DELIVERABLES/releases/native_cadence_v2/code');sys.path[:0]=[str(CODE),'/workspace/data_construction/d3_mesh_anchor_adapter_20261022','/workspace/data_construction/d1_native_contact_20261026']
 assert sha(CODE/'rpcl_batch_worker.py')=='5a9b35b143b31128b45886c6bd2b823765fc18431b772929a2b0082144df9fed'
 from rpcl_batch_worker import validate_pose
 from rpcl_runtime_evidence import RuntimeEvidence
 from types import SimpleNamespace
 identity=candidate['object_identity'];it=candidate['candidate_intervention'];body=model.body_name2id(identity['body']);joint=model.joint_name2id(identity['joint']);qadr=int(model.jnt_qposadr[joint]);target=np.array([*it['target_xyz'],*it['target_quaternion_wxyz']]);before=sim.get_state().flatten().copy()
 assert np.allclose(target[:3]-data.qpos[qadr:qadr+3],it['delta_xyz'],atol=1e-8,rtol=0)
 fake=SimpleNamespace(sim=sim,obj_body_id={identity['name']:body},robots=[SimpleNamespace(eef_site_id={'right':model.site_name2id('gripper0_right_grip_site')})])
 contract={'family':'D2','physical_contract':{'mutation':{'object_name':identity['name'],'absolute_position':it['target_xyz'],'absolute_quat_wxyz':it['target_quaternion_wxyz']},'support_geom':it['coarse_geometry']['support_geom'],'min_displacement_m':.115,'max_displacement_m':.125}}
 logs=[];evidence=object.__new__(RuntimeEvidence);evidence.plan={'family':'D2'};evidence.contract={'max_event_source_state_l2':.09};evidence.log=logs.append
 validate_pose(evidence,fake,0.,contract)
 data.qpos[qadr:qadr+7]=target;sim.forward();after=sim.get_state().flatten().copy();allowed=np.arange(1+qadr,1+qadr+7);mask=np.ones(len(before),dtype=bool);mask[allowed]=False
 assert np.array_equal(after[mask],before[mask]),'NON_TARGET_STATE_CHANGED';assert np.array_equal(data.qpos[qadr:qadr+7],target),'INJECTION_READBACK'
 manifest.update(intervention_probe=True,baseline_readback_path=str(baseline_path),baseline_sha256=sha(baseline_path),original_geometry_gate='PASS',original_geometry_logs=logs,actual_intervention=dict(target_qpos=target.tolist(),readback=data.qpos[qadr:qadr+7].tolist(),delta_xyz=(after[1+qadr:1+qadr+3]-before[1+qadr:1+qadr+3]).tolist(),time_advanced=float(after[0]-before[0]),non_target_state_unchanged=True),visibility='NOT_RUN_NO_RENDER',physical_admission='NOT_GRANTED_BY_EXPERIMENT')
 rows=[];body_prev=None
 with (D/'continuity.frames.jsonl').open('x')as f:
  for local in range(horizon+1):
   i=event+local;a=sim.get_state().flatten().copy();ref=states[i];d=a-ref;contacts=[]
   for k in range(data.ncon):
    c=data.contact[k];contacts.append(dict(geom1=model.geom_id2name(c.geom1),geom2=model.geom_id2name(c.geom2),distance=float(c.dist)))
   bodies=np.asarray(data.body_xpos).copy();row=dict(source_frame=i,local_frame=local,l2=float(np.linalg.norm(d)),qpos_l2=float(np.linalg.norm(d[1:1+model.nq])),qvel_l2=float(np.linalg.norm(d[1+model.nq:])),time_error=float(d[0]),actual=a.tolist(),source=ref.tolist(),ctrl=data.ctrl.tolist(),qacc=data.qacc.tolist(),contacts=contacts,body_positions=bodies.tolist(),max_body_step=None if body_prev is None else float(np.max(np.linalg.norm(bodies-body_prev,axis=1))))
   assert np.isfinite(a).all()and np.isfinite(data.ctrl).all()and np.isfinite(data.qacc).all(),'NONFINITE_DYNAMICS'
   rows.append(row);f.write(json.dumps(row,allow_nan=False)+'\n');body_prev=bodies
   if local<horizon:step_native_interval(env,ep['env_actions'][i],plan['interval_substeps'][i],plan['native_timestep'])
 maxerr=max(x['l2']for x in rows);cross=next((x['source_frame']for x in rows if x['l2']>.09),None)
 result=dict(manifest,restoration_l2=float(np.linalg.norm(initial-states[event])),forward_time_advance=0.,continuation_transitions=horizon,max_local_source_l2=maxerr,first_over_09=cross,local_source_fidelity='NOT_APPLICABLE_AFTER_INJECTION',post_injection_source_comparison='DESCRIPTIVE_COUNTERFACTUAL_ONLY',physical_continuity='REQUIRES_FULL_PHYSICAL_AND_MEDIA_GATES',max_body_step=max(x['max_body_step']or 0 for x in rows),max_abs_ctrl=max(abs(v)for x in rows for v in x['ctrl']),max_abs_qacc=max(abs(v)for x in rows for v in x['qacc']),min_contact_distance=min((c['distance']for x in rows for c in x['contacts']),default=None),frame_sha256=sha(D/'continuity.frames.jsonl'),injection='APPLIED_EXPERIMENTAL_ONLY',gpu_prefix='NOT_RUN',full='NOT_RUN',accepted=False,training_eligible=False,production_increment=0)
 with (D/'RESULT.v1.json').open('x')as f:json.dump(result,f,indent=2,allow_nan=False)
 print(json.dumps({k:v for k,v in result.items()if k not in('source_pin',)}),flush=True)
finally:env.close()
