"""Run the pinned StackCans rule on saved-state FK, without simulator imports.

This yields rule-resolved recipe inputs, not native-contact/Static qualification.
Raw official Parquets are never rewritten. Native-forward equivalence remains
explicitly pending; no result here grants production or training admission.
"""
import argparse,gzip,hashlib,importlib.util,json,os,sys,time,types
from pathlib import Path
import xml.etree.ElementTree as ET

def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def blob(p):
 b=Path(p).read_bytes();return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m

def main():
 p=argparse.ArgumentParser();p.add_argument('--limit',type=int,default=3);a=p.parse_args();assert 1<=a.limit<=3
 assert os.environ.get('CUDA_VISIBLE_DEVICES')==''and os.environ.get('MUJOCO_GL')=='disable'
 def prohibit(event,args):
  if event=='import'and args[0].split('.',1)[0]in('mujoco','robosuite'):raise RuntimeError('SAVED_FK_ANNOTATION_FORBIDS_SIMULATOR')
 sys.addaudithook(prohibit)
 import numpy as np
 import pyarrow.parquet as pq
 from scipy.spatial.transform import Rotation
 R=Path('/data/rpcl/rpcl_muse_recovery_20261123_v1');root=R/'source/StackCans/raw_official/lerobot';out=R/'stack_recipe_inputs_fk_v1';out.mkdir(exist_ok=False)
 snapshot=Path('/workspace/outputs/pretrain235_official_labelers_20261109');labelroot=snapshot/'robocasa/utils/subtask_labeling'
 receipt=read(snapshot/'receipt.json');assert receipt['revision']=='3443cdf3dd20f9ae8ed41adba442059b506891d0'
 entries={r['path']:r for r in receipt['files']};pins={}
 for rel in('base.py','subtask_bank.py','manual_overrides.py','arranging_cabinets/stack_cans.py'):
  f=labelroot/rel;key='robocasa/utils/subtask_labeling/'+rel;assert blob(f)==entries[key]['git_blob'];pins[rel]=dict(path=str(f),sha256=sha(f),git_blob=blob(f))
 assert pins['arranging_cabinets/stack_cans.py']['git_blob']=='1dba4d207eac19bbfe6cc967e13ed51d4d057645'
 for name,path in [('robocasa',snapshot/'robocasa'),('robocasa.utils',snapshot/'robocasa/utils'),('robocasa.utils.subtask_labeling',labelroot),('robocasa.utils.subtask_labeling.arranging_cabinets',labelroot/'arranging_cabinets')]:
  m=types.ModuleType(name);m.__path__=[str(path)];sys.modules[name]=m
 prefix='robocasa.utils.subtask_labeling.'
 load(prefix+'subtask_bank',labelroot/'subtask_bank.py');load(prefix+'base',labelroot/'base.py');overrides=load(prefix+'manual_overrides',labelroot/'manual_overrides.py');official=load(prefix+'arranging_cabinets.stack_cans',labelroot/'arranging_cabinets/stack_cans.py')
 scanner=Path('/data/rpcl/newest_disturbance_data/resident_v1/code_discovery_refill_v2/candidate_search.py');assert sha(scanner)=='b40606dc65799e12d04d1b478de10d0de524683a97ee47f93f12b15d160563f5';geometry=load('original_saved_fk_engine',scanner)
 inventory=[json.loads(s)for s in(root/'meta/episodes.jsonl').read_text().splitlines()];results=[]
 for entry in sorted(inventory,key=lambda r:(r['length'],r['episode_index']))[:a.limit]:
  ep=entry['episode_index'];start=time.monotonic();pqpath=root/f'data/chunk-{ep//1000:03d}/episode_{ep:06d}.parquet';epdir=root/f'extras/episode_{ep:06d}'
  item=dict(task='StackCans',episode=ep,raw_parquet_sha256=sha(pqpath),official_unchanged=True,gpu_used=False,physics_integrations=0,native_forward_equivalence='NOT_RUN',static_qualified=False,training_release_eligible=False)
  if overrides.get_lerobot_override('StackCans',ep):
   item['status']='OFFICIAL_OVERRIDE_REQUIRES_EXISTING_FULL_ANNOTATION_ROUTE'
  else:
   table=pq.read_table(pqpath,columns=['episode_index','observation.state'],use_threads=False);assert set(table['episode_index'].to_pylist())=={ep}
   with np.load(epdir/'states.npz',allow_pickle=False)as packed:native=packed['states']
   assert len(native)==entry['length']==table.num_rows and np.isfinite(native).all()
   fk=geometry.compute(ET.fromstring(gzip.decompress((epdir/'model.xml.gz').read_bytes())),native)
   eef=fk['sites']['gripper0_right_grip_site'][0];obs=np.stack(table['observation.state'].to_pylist());reference=obs[:,:3]+np.einsum('nij,nj->ni',Rotation.from_quat(obs[:,3:7]).as_matrix(),obs[:,7:10]);error=float(np.max(np.linalg.norm(eef-reference,axis=1)));assert error<1e-6,'SOURCE_EEF_FK_MISMATCH'
   cans=np.stack([fk['bodies'][name+'_main'][0]for name in official.StackCansLabeler.CANS],axis=1)
   history=[dict(cans=cans[t],grip=eef[t])for t in range(len(native))]
   labeler=official.StackCansLabeler();labeler.extra_subtasks={official.SUBTASK_STACK};labeler.ep_meta=read(epdir/'ep_meta.json');resolved=labeler.resolve(history);issues=labeler.validate(resolved)
   cuts=np.r_[0,np.flatnonzero(np.diff(resolved.subtask_idx))+1,len(native)]
   segments=[dict(start=int(a),end_exclusive=int(b),idx=int(resolved.subtask_idx[a]),name=str(resolved.subtask_name[a]),stage=str(resolved.subtask_stage[a]),lang=str(resolved.subtask_lang[a]))for a,b in zip(cuts,cuts[1:])]
   item.update(status='OFFICIAL_RESOLVER_ON_SAVED_FK_PASS'if not issues else'OFFICIAL_RESOLVER_FLAGGED',issues=issues,segments=segments,debug=resolved.debug,eef_fk_crosscheck_max_m=error,source_states_sha256=sha(epdir/'states.npz'),source_model_sha256=sha(epdir/'model.xml.gz'),per_frame=dict(subtask_idx=resolved.subtask_idx.tolist(),subtask_name=resolved.subtask_name.tolist(),subtask_stage=resolved.subtask_stage.tolist(),subtask_lang=resolved.subtask_lang.tolist()))
  item.update(code_pins=pins,saved_fk_code_sha256=sha(scanner),wall_s=time.monotonic()-start)
  with(out/f'ep{ep:06d}.json').open('x')as f:json.dump(item,f,indent=2,default=lambda v:v.tolist())
  results.append({k:v for k,v in item.items()if k not in('per_frame','code_pins','debug')})
 with(out/'SUMMARY.json').open('x')as f:json.dump(results,f,indent=2)
 print(json.dumps(results))
if __name__=='__main__':main()
