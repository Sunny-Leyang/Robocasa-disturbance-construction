"""Pinned v11 interfaces; no replacement scientific factory or GPU engine."""
from __future__ import annotations
import json,os,sqlite3,subprocess,sys,time,traceback
from pathlib import Path
from orchestrator import need,pinned,load,load_package,package_path_context,read,sha,digest,tail,atomic
from factory_packet_protocol_v2 import parse_factory_packet

def stage_id(row,stage,*,claimed):
 attempt=int(row.get('attempts',0))+(0 if claimed else 1)
 return row['id']+'.'+stage+'.'+row['spec_sha'][:12]+'.a'+str(attempt)

def preflight(config):
 need(config['schema']=='RPCL_AUTONOMOUS_CONFIG/1','CONFIG_SCHEMA')
 for key in('resident','original_broker','external_manifest','cpu_environment'):pinned(config[key])
 for pin in config.get('components',[]):pinned(pin)
 need(config.get('bulk_dispatch_enabled')is False,'BULK_MUST_STAY_PAUSED')
 need(config.get('gpu_workers')==1 and config.get('physical_gpu_index')==0,'GPU0_SINGLE_WORKER_REQUIRED')
 return dict(status='AUTONOMOUS_CONFIG_CPU_PREFLIGHT_PASS',gpu_used=False,resident_sha256=config['resident']['sha256'],manifest_sha256=config['external_manifest']['sha256'])

class ResidentPort:
 def __init__(self,config,readonly=False):
  self.config=config;self.root=Path(config['root']);self.children={}
  p=pinned(config['resident']);sys.path.insert(0,str(p.parent));self.r=load(p,'original_v11_autonomous_adapter')
  for path,d in self.r.code_pins().items():need(sha(path)==d,'ORIGINAL_RESIDENT_EXECUTABLE_DRIFT:'+str(path))
  self.r.export_scope.enable_export_adapters() # raises on failure; returns None
  self.db=sqlite3.connect('file:'+config['core_db']+'?mode=ro',uri=True,timeout=15)if readonly else sqlite3.connect(config['core_db'],timeout=15);self.db.row_factory=sqlite3.Row
  self.env=dict(os.environ);self.env.update(read(pinned(config['cpu_environment']))['env']);self.env.update(CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable')
  # Proven workflow-only bug: approved Static/Prefix should not require an
  # already-enabled Full producer. All original Source/Q9/spec gates remain.
  original_capacity=self.r.qualification_capacity
  def capacity(db,row,parents=None,context=None,quota=None):
   stage=self.r.export_scope.stage_of(row)
   quota=self.r.read(self.r.SERVICE/'quota.json')if quota is None else quota
   if stage in('static','prefix')and row['task']in quota['approved_tasks'].get(row['family'],{}):
    pair=self.r.controlled_train.identity(dict(row),self.r.q9_guard.owners())
    current=context or self.r.controlled_context.build_context(self.r.read(self.r.SERVICE/'production_index.json'),self.r.q9_guard.owners())
    count=current['formal_counts'].get(pair)
    return type(count)is int and 0<=count<100 and self.r.export_scope.gpu_row_allowed(row,self.r.task_first)
   return original_capacity(db,row,parents,context,quota)
  self.r.qualification_capacity=capacity
  import selection_audit_fix_v1
  self.r=selection_audit_fix_v1.attach(self.r)
  if config.get('runtime_adapter'):
   adapter=load(pinned(config['runtime_adapter']),'autonomous_exact_runtime_successor');self.r=adapter.attach_resident(self.r,config)
 def dbrow(self,ident):return self.db.execute('SELECT * FROM candidate WHERE id=?',(ident,)).fetchone()
 def validate_external(self,job):
  spec_path=pinned(job['spec']);spec=read(spec_path)
  if not job.get('metadata_only'):pinned(job['broker'])
  need((job['family'],job['task'],job['episode'],job['event'])==tuple(spec[k]for k in('family','task','episode','event')),'EXTERNAL_FROZEN_IDENTITY_CHANGED')
  need(len(spec['phases'])==1 and spec['phases'][0]['phase']==job['phase'],'EXTERNAL_PHASE_CAPABILITY_CHANGED')
  need(self.r.q9_guard.identity(spec)==(job['family'],job['task'],'TRAIN'),'EXTERNAL_Q9_TRAIN_REQUIRED')
  need(self.r.task_first.task_allowed(spec),'EXTERNAL_TASK_FIRST_SCOPE')
  if job.get('lease_path'):
   # Adopt existing evidence, not the fresh-execution preflight, which must
   # correctly reject existing partial/output directories.
   result=Path(job['lease_path'])/'RESULT.json'
   need(result.is_file(),'ADOPTED_LEASE_RESULT_REQUIRED');r=read(result)
   need(r.get('spec')==str(spec_path)and r.get('spec_sha256')==job['spec']['sha256'],'ADOPTED_LEASE_INPUT_SHA_CHANGED')
   return
  need(not job.get('metadata_only'),'METADATA_ONLY_JOB_CANNOT_LAUNCH_GPU')
  command=[sys.executable,'-B',str(pinned(job['broker'])),'--preflight']
  if job.get('broker_style')=='positional_spec':command += [str(spec_path),job['spec']['sha256']]
  result=subprocess.run(command,env=self.env,text=True,capture_output=True,timeout=180)
  need(result.returncode==0,'EXTERNAL_ORIGINAL_GUARD_CPU_PREFLIGHT_FAILED:'+result.stderr[-4096:])
  evidence=parse_factory_packet(result.stdout);need(evidence.get('gpu_used')is False and 'PREFLIGHT_PASS'in evidence.get('status',''),'EXTERNAL_GUARD_DID_NOT_ATTEST_CPU_PREFLIGHT')
 def _context(self):
  owners=self.r.q9_guard.owners();quota=self.r.read(self.r.SERVICE/'quota.json');index=self.r.read(self.r.SERVICE/'production_index.json')
  return owners,quota,self.r.controlled_context.build_context(index,owners)
 def choose_one(self,store,external):
  owners,quota,ctx=self._context();now=time.time()
  if not self.r.reduced_health()or(self.r.SERVICE/'PAUSE').exists():return None
  self.r.task_first.verify_entry();dispatch=self.r.read(self.r.SERVICE/'dispatch.json')
  if dispatch['stage']!=self.r.task_first.BULK_PAUSED_STAGE or dispatch.get('attempt_id'):return None
  candidates=[]
  for original in self.db.execute("SELECT * FROM candidate WHERE earliest<=? AND status IN ('READY_STATIC','READY_PREFIX','READY_FULL','WAIT_PHYSICAL_LOCK') ORDER BY updated,id",(now,)):
   row=dict(original);core_id=row['id']
   from autonomy_support import external_owns_candidate
   if self.config.get('autonomy')and external_owns_candidate(store,row):continue
   if row['task']in self.config.get('autonomy',{}).get('blocked_tasks',{}):continue
   try:
    stage=self.r.export_scope.stage_of(row);row['core_candidate_id']=core_id;row['id']=stage_id(row,stage,claimed=False)
    if store.get(row['id'])and store.get(row['id'])['state']in('PHYSICAL_REJECTED','BLOCKED_CODE','BLOCKED_RECONCILIATION','PUBLISHED'):continue
    if store.circuit_open(row):continue
    if row['family']=='D3'and stage=='full':continue # old v4 remains blocked
    if self.r.export_gpu_eligible(row)and self.r.qualification_capacity(self.db,row,context=ctx,quota=quota):row['origin']='core';candidates.append(row)
   except Exception as error:
    proof=dict(status='BLOCKED_CODE',candidate=dict(original),error=str(error),traceback=traceback.format_exc(),gpu_used=False)
    atomic(self.root/'BLOCKED'/('core_'+core_id+'_'+digest(proof)[:12]+'.json'),proof)
    with self.db:self.db.execute("UPDATE candidate SET status='BLOCKED_CODE',updated=? WHERE id=? AND spec_sha=?",(time.time(),core_id,original['spec_sha']))
    store.event('core-invalid:'+core_id+':'+original['spec_sha'],None,'BLOCKED_CODE',proof)
  for old in external:
   row=dict(old);payload=json.loads(row['payload'])
   if row['task']in self.config.get('autonomy',{}).get('blocked_tasks',{}):continue
   try:self.validate_external(payload)
   except Exception as error:
    store.update(row['id'],'BLOCKED_CODE',physical_complete=False,no_gpu_repeat=True,validation_error=str(error));store.event('external-preflight-blocked:'+row['id'],row['id'],'EXTERNAL_CANDIDATE_PREFLIGHT_BLOCKED',dict(error=str(error),gpu_used=False));continue
   row.update(parent=row['parent'],canonical_parent=row['parent'],config_fingerprint=row['config'],stage=row['phase'],origin='external');candidates.append(row)
  normalized,failures=self.r.controlled_context.normalize_eligible_rows(candidates,owners)
  history=list(self.db.execute('SELECT * FROM candidate ORDER BY updated DESC LIMIT 1000'))
  self.r.controlled_context.include_completed_probe_parents(ctx,history,owners)
  selected,audit=self.r.controlled_train.select_one(normalized,owners,quota['approved_tasks'],ctx['formal_counts'],ctx['native_evidence'],ctx['completed_parent_configs'],digest([ctx['snapshot_id'],now,[(r['id'],r['spec_sha'])for r in normalized]]))
  store.event('selection:'+audit.get('decision_fingerprint',digest(audit)),None,'N1_SELECTION',dict(audit,normalization_failures=failures))
  return dict(selected)if selected is not None else None
 def launch_core_one(self,store,chosen):
  # Re-evaluate through original select_gpu; force at most the already selected
  # identity, so a concurrent change cannot dispatch a different fallback Job.
  original=self.r.controlled_train.select_one
  if store.get(chosen['id']) is None:
   job=dict(id=chosen['id'],core_candidate_id=chosen['core_candidate_id'],family=chosen['family'],task=chosen['task'],episode=chosen['episode'],event=chosen['event'],parent=chosen['canonical_parent'],configuration_sha256=chosen['config_fingerprint'],phase=chosen['stage'],spec=dict(path=chosen['spec'],sha256=chosen['spec_sha']),intent_epoch=time.time())
   store.add(job,'core','DISPATCH_INTENT')
  def exact(rows,*args,**kwargs):
   row,audit=original([r for r in rows if r['id']==chosen['core_candidate_id']],*args,**kwargs)
   return row,audit
  self.r.controlled_train.select_one=exact
  try:child=self.r.select_gpu(self.db,external_missing_ready=[])
  finally:self.r.controlled_train.select_one=original
  if child is None:return False
  self.children[chosen['id']]=child
  import psutil
  store.update(chosen['id'],'DISPATCH_INTENT',pid=child.pid,process_start_time=psutil.Process(child.pid).create_time())
  self.adopt_core(store)
  row=store.get(chosen['id']);payload=json.loads(row['payload'])
  store.event('dispatch:'+row['id']+':'+payload['lease_path'],row['id'],'DISPATCHED',dict(launch_epoch=time.time(),spec_sha256=row['spec_sha'],lease_path=payload['lease_path'],adopted=False,pid=child.pid))
  return True
 def launch_external(self,row):
  job=json.loads(row['payload']);self.validate_external(job)
  need(job.get('lease_root'),'ORIGINAL_BROKER_ALLOWED_LEASE_ROOT_REQUIRED')
  suffix=('.admission_retry_'+str(job['admission_retry']))if job.get('admission_retry')else''
  log=Path(job['lease_root'])/(row['id']+suffix+'_'+row['spec_sha'][:12]);log.parent.mkdir(parents=True,exist_ok=True)
  need(not log.exists(),'EXTERNAL_LEASE_ALREADY_EXISTS_NO_REPEAT')
  argv=[sys.executable,'-B',str(pinned(job['broker']))]
  if job.get('broker_style')=='positional_spec':argv += [row['spec'],row['spec_sha'],str(log)]
  else:argv += ['--log-root',str(log)]
  # The original broker owns GPU attestation, reservation, locks and resources.
  with log.with_suffix('.launcher.log').open('xb')as output:
   child=subprocess.Popen(argv,env=self.env,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
  self.children[row['id']]=child
  import psutil
  return dict(lease_path=str(log),pid=child.pid,process_start_time=psutil.Process(child.pid).create_time(),launch_epoch=time.time(),adopted=False)
 def adopt_core(self,store):
  for r in self.db.execute("SELECT * FROM candidate WHERE status='LEASE_IN_FLIGHT'").fetchall():
   row=dict(r);core_id=row['id']
   normalized,_=self.r.controlled_context.normalize_eligible_rows([row],self.r.q9_guard.owners());need(len(normalized)==1,'INFLIGHT_ORIGINAL_PARENT_UNRESOLVED')
   n=normalized[0];ident=stage_id(row,n['stage'],claimed=True)
   existing=store.get(ident)
   if existing:
    need(existing['spec']==row['spec']and existing['spec_sha']==row['spec_sha'],'CLAIM_INTENT_INPUT_CHANGED')
    if existing['state']=='DISPATCH_INTENT':store.update(ident,'ADOPTING',lease_path=row['lease'],adopted=ident not in self.children)
    continue
   job=dict(id=ident,core_candidate_id=core_id,family=row['family'],task=row['task'],episode=row['episode'],event=row['event'],parent=n['canonical_parent'],configuration_sha256=n['config_fingerprint'],phase=n['stage'],spec=dict(path=row['spec'],sha256=row['spec_sha']),lease_path=row['lease'],adopted=ident not in self.children)
   prior=store.db.execute('SELECT id,payload,state FROM jobs WHERE origin=? AND family=? AND task=? AND parent=? AND config=? AND phase=? ORDER BY updated DESC LIMIT 1',('core',job['family'],job['task'],job['parent'],job['configuration_sha256'],job['phase'])).fetchone()
   if prior and prior['state']=='RESOURCE_WAIT':job['retry_of']=prior['id']
   route=self.config.get('lifecycle_jobs',{}).get(core_id)
   if route:job['lifecycle_config']=route
   store.add(job,'core','ADOPTING');store.event('adopt:'+ident+':'+str(row['lease']),ident,'ADOPTED_EXISTING_LEASE',dict(spec_sha256=row['spec_sha'],lease_path=row['lease'],adopted=job['adopted']))
 def lease_alive(self,job):
  import psutil
  child=self.children.get(job['id'])
  if child is not None:return child.poll()is None
  # A recovered broker can still be in its preflight before PAUSE/RESULT exists.
  # Authenticate the exact frozen broker, unique lease path and UID; never
  # borrow another process or clear its device/mutex ownership.
  lease=str(job.get('lease_path',''))
  broker=(job.get('broker')or self.config['original_broker'])['path']
  if lease:
   for proc in psutil.process_iter(['cmdline','uids','create_time','status']):
    args=proc.info.get('cmdline')or[];uids=proc.info.get('uids')
    if broker in args and lease in args and uids and uids.real==os.getuid() and proc.info.get('status')!=psutil.STATUS_ZOMBIE:
     if job.get('intent_epoch',0)and proc.info['create_time']+2<job['intent_epoch']:continue
     return True
  marker=self.r.SERVICE/'PAUSE'
  if marker.is_file():
   try:
    value=read(marker);pid=value['lease_pid'];proc=psutil.Process(pid)
    return value.get('purpose')=='RESIDENT_TASK_ADMISSION'and value.get('spec_sha256')==job['spec']['sha256']and proc.is_running()and any('lease'in str(v)or'guarded'in str(v)for v in proc.cmdline())
   except (OSError,ValueError,KeyError,psutil.Error):return False
  return False
 def worker_log(self,receipt):
  paths=[a.get('log')for a in receipt.get('attempts',[])if a.get('log')]
  return tail(paths[-1])if paths else''
 def settle_core(self,row,receipt):
  if row['origin']=='core':self.r.settle_gpu(self.db,self.children.get(row['id']))
 def block_core(self,row,status):
  if row['origin']=='core':
   core_id=json.loads(row['payload'])['core_candidate_id']
   with self.db:self.db.execute('UPDATE candidate SET status=?,updated=? WHERE id=? AND spec_sha=?',(status,time.time(),core_id,row['spec_sha']))
 def advance_original_adapters(self,store):
  # Original adapters are stage-specific and pinned by resident.code_pins().
  return self.r.prepare_next_stage(self.db)
 def has_lifecycle(self,job):
  return bool(job.get('lifecycle_config') or job.get('id') in self.config.get('cpu_recovery_jobs',{}) or (job.get('phase')=='full' and self.config.get('publication_router')))
 def lifecycle_revision(self,job):
  router=self.config.get('publication_router')
  return digest(dict(router=router,orchestrator=self.config.get('orchestrator'),native_context=self.config.get('native_context_adapter'),runtime_adapter=self.config.get('runtime_adapter'))) if router and job.get('phase')=='full' else None
 def lifecycle(self,job,apply=False):
  router=self.config.get('publication_router')
  if router and job.get('phase')=='full':
   factory=load(pinned(router['factory']),'frozen_publication_descriptor_factory')
   resolved=factory.resolve(job,router['control'])
   if resolved.get('status')=='PUBLICATION_DESCRIPTOR_READY':
    backend_path=pinned(router['backend'])
    with package_path_context(backend_path):
     backend=load_package(backend_path,'frozen_family_publication_backend')
     result=backend.reconcile(job,resolved['record'],apply=apply)
    if apply and result.get('status')in('COMMITTED','ALREADY_REGISTERED','PUBLISHED')and router.get('candidate_reconciler'):
     try:
      helper=load(pinned(router['candidate_reconciler']),'frozen_published_candidate_bookkeeping')
      reconciled=helper.reconcile_published(resolved['record'],apply=True)
      need(reconciled.get('status')in('FORMAL_FULL_BOOKKEEPING_RECONCILED','ALREADY_RECONCILED','NO_ORIGINAL_CANDIDATE_ROW'),'PUBLISHED_CANDIDATE_BOOKKEEPING_PENDING')
      result=dict(result,candidate_reconciliation=reconciled)
     except Exception as error:
      return dict(status='BLOCKED',reason='PUBLISHED_FULL_CPU_BOOKKEEPING_REQUIRED',error=str(error),traceback=traceback.format_exc(),publication=result,ledger_already_published=True,physical_complete=True,gpu_replay=False)
    if apply and result.get('status')in('COMMITTED','ALREADY_REGISTERED','PUBLISHED')and self.config.get('native_context_adapter'):
     try:
      native_context=load(pinned(self.config['native_context_adapter']),'frozen_native_binding_registration')
      registration=native_context.register_after_publication(resolved['record'])
      result=dict(result,native_context_registration=registration)
     except Exception as error:
      return dict(status='BLOCKED',reason='PUBLISHED_FULL_NATIVE_CONTEXT_REGISTRATION_REQUIRED',error=str(error),traceback=traceback.format_exc(),publication=result,ledger_already_published=True,physical_complete=True,gpu_replay=False)
    return result
   if resolved.get('status')!='POSTPROCESS_REQUIRED' or job.get('id')not in self.config.get('cpu_recovery_jobs',{}):return resolved
  recovery=self.config.get('cpu_recovery_jobs',{}).get(job['id'])
  if recovery:
   adapter=load(pinned(recovery['adapter']),'frozen_complete_raw_cpu_recovery')
   return adapter.recover(job,recovery,apply=apply)
  helper=pinned(self.config['lifecycle']);config=pinned(job['lifecycle_config'])
  argv=[sys.executable,'-B',str(helper),'reconcile',str(config)]+(['--apply']if apply else[])
  result=subprocess.run(argv,env=self.env,text=True,capture_output=True,timeout=600)
  need(result.returncode==0,'LIFECYCLE_CPU_CHILD_FAILED:'+result.stderr[-8192:]);return parse_factory_packet(result.stdout)
 def write_status(self,summary):
  if self.config.get('status_helper'):
   p=pinned(self.config['status_helper']);sys.path.insert(0,str(p.parent));module=load(p,'autonomous_status_callback');module.write_status(self.root,control_state=summary)
