"""Durable Task-first continuation around the pinned original v11 resident.

No new simulator, scientific admission rule, Full factory, or publisher. The
only GPU launch routes are the original broker and explicitly frozen external
brokers. All execution remains opt-in at deployment; CPU tests use fake ports.
"""
from __future__ import annotations
import argparse, contextlib, fcntl, hashlib, importlib.util, json, os
from pathlib import Path
import re, signal, sqlite3, subprocess, sys, threading, time, traceback

VERSION='RPCL_AUTONOMOUS_TASKFIRST/1'
STAGES=('static','prefix','full')
TERMINAL={'PUBLISHED','PHYSICAL_REJECTED','BLOCKED_CODE','BLOCKED_RECONCILIATION','BLOCKED_CONFIGURATION','ISOLATED_VAL_PROBE','ADAPTER_REQUIRED','STAGE_COMPLETED','RESOURCE_WAIT','TASK_ADMISSION_REQUIRED'}
CODE_TYPES=('NameError','AttributeError','TypeError','ImportError','ModuleNotFoundError','SyntaxError','IndentationError','UnboundLocalError','IndexError')
PHYSICAL_TAGS={'STATIC_VISIBILITY_GATE','OPEN_LOOP_EVENT_STATE_DRIFT','D4_LIVE_SWEEP_REJECTED','D4_CAMERA_INTERIOR_CHANGE_REJECTED','LIVE_POSE_GEOMETRY_REJECTED','LIVE_DISPLACEMENT_OUTSIDE_CONTRACT','LIVE_SUPPORT_NOT_HORIZONTAL_BOX','D4_INSTANT_QPOS_WRITE_EXCEEDS_ORIGINAL_1MM_PENETRATION_GATE','D4_NONFINITE_NATIVE_STATE','D4_MUJOCO_NATIVE_INTEGRITY_WARNING'}
RESOURCE_TAGS={'GPU0_UNAVAILABLE_OR_UNATTESTED','GPU0_UNAVAILABLE','ACTIVE_PHYSICAL_WORKER','ADMISSION_IDLE_BOUNDARY_LOST','DISK_BELOW_ADMISSION_WATERMARK','DISK_RESOURCE_GUARD_REJECTED'}
def read(path):return json.loads(Path(path).read_text())
def sha(path):
 with Path(path).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def need(value,message):
 if not value:raise ValueError(message)
def atomic(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.tmp.'+str(os.getpid())+'.'+str(threading.get_ident()))
 with temp.open('x')as f:json.dump(value,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
 os.replace(temp,path)
def pinned(record):
 p=Path(record['path']).resolve(strict=True);need(sha(p)==record['sha256'],'INPUT_SHA_CHANGED:'+str(p));return p
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
@contextlib.contextmanager
def package_path_context(path):
 previous=list(sys.path);sys.path.insert(0,str(Path(path).resolve().parent))
 try:yield
 finally:sys.path[:]=previous
def load_package(path,name):
 # Only the new self-contained publication package needs a sibling import
 # context. Original resident/physics module import side effects stay intact.
 previous=list(sys.path);sys.path.insert(0,str(Path(path).resolve().parent))
 try:return load(path,name)
 finally:sys.path[:]=previous
def tail(path,limit=128*1024):
 p=Path(path)
 if not p.is_file():return ''
 with p.open('rb')as f:f.seek(max(0,p.stat().st_size-limit));return f.read().decode(errors='replace')

class Store:
 def __init__(self,path):
  self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.db=sqlite3.connect(self.path,timeout=15);self.db.row_factory=sqlite3.Row
  self.db.executescript('PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,origin TEXT NOT NULL,family TEXT NOT NULL,task TEXT NOT NULL,parent TEXT,config TEXT,phase TEXT NOT NULL,spec TEXT NOT NULL,spec_sha TEXT NOT NULL,state TEXT NOT NULL,payload TEXT NOT NULL,updated REAL NOT NULL);CREATE TABLE IF NOT EXISTS events(key TEXT PRIMARY KEY,at REAL NOT NULL,job TEXT,kind TEXT NOT NULL,payload TEXT NOT NULL);CREATE TABLE IF NOT EXISTS circuits(scope TEXT PRIMARY KEY,signature TEXT,count INTEGER NOT NULL,opened INTEGER NOT NULL,last_job TEXT);')
  self.db.commit()
 def event(self,key,job,kind,payload):
  with self.db:return self.db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?)',(key,time.time(),job,kind,json.dumps(payload,sort_keys=True))).rowcount==1
 def add(self,job,origin='external',state='READY'):
  need(job['family']in('D1','D2','D3','D4')and job['phase']in STAGES,'EXACT_FAMILY_STAGE_REQUIRED')
  need(len(job['parent'])==len(job['configuration_sha256'])==64,'CANONICAL_PARENT_AND_CONFIG_REQUIRED')
  prior=self.db.execute('SELECT * FROM jobs WHERE family=? AND task=? AND parent=? AND config=? AND phase=? ORDER BY updated DESC LIMIT 1',(job['family'],job['task'],job['parent'],job['configuration_sha256'],job['phase'])).fetchone()
  if prior and prior['id']!=job['id']:
   old=json.loads(prior['payload'])
   resource_retry=(prior['state']=='RESOURCE_WAIT'and job.get('retry_of')==prior['id']and old.get('phase_started')is False and prior['spec_sha']==job['spec']['sha256'])
   need(resource_retry or(job.get('supersedes')==prior['id']and prior['state']=='BLOCKED_CODE'and old.get('physical_complete')is False and not old.get('no_gpu_repeat')and prior['spec_sha']!=job['spec']['sha256']),'EXPLICIT_INCOMPLETE_CODE_FAILURE_SUPERSESSION_REQUIRED')
  try:
   with self.db:self.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(job['id'],origin,job['family'],job['task'],job['parent'],job['configuration_sha256'],job['phase'],job['spec']['path'],job['spec']['sha256'],state,json.dumps(job),time.time()))
  except sqlite3.IntegrityError:
   row=self.get(job['id']);need(row is not None and row['spec']==job['spec']['path']and row['spec_sha']==job['spec']['sha256']and row['config']==job['configuration_sha256'],'DUPLICATE_PHYSICAL_CONFIG_OR_MUTATED_JOB_ID')
 def get(self,ident):return self.db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
 def rows(self):return self.db.execute('SELECT * FROM jobs ORDER BY updated,id').fetchall()
 def update(self,ident,state,**payload):
  row=self.get(ident);v=json.loads(row['payload']);v.update(payload)
  with self.db:self.db.execute('UPDATE jobs SET state=?,payload=?,updated=? WHERE id=?',(state,json.dumps(v),time.time(),ident))
 def scopes(self,row):return ('TASK:'+row['family']+':'+row['task'],'FAMILY:'+row['family'])
 def circuit_open(self,row):return any(self.db.execute('SELECT opened FROM circuits WHERE scope=?',(s,)).fetchone()[0]for s in self.scopes(row)if self.db.execute('SELECT opened FROM circuits WHERE scope=?',(s,)).fetchone())
 def code_error(self,row,signature):
  opened=[]
  with self.db:
   for scope in self.scopes(row):
    old=self.db.execute('SELECT * FROM circuits WHERE scope=?',(scope,)).fetchone()
    if old and old['last_job']==row['id']:continue
    count=old['count']+1 if old and old['signature']==signature else 1
    value=bool(old and old['opened'])or count>=3
    self.db.execute('INSERT OR REPLACE INTO circuits VALUES(?,?,?,?,?)',(scope,signature,count,int(value),row['id']))
    if value:opened.append(scope)
  return opened
 def noncode_terminal(self,row):
  with self.db:
   for scope in self.scopes(row):self.db.execute('UPDATE circuits SET count=0,signature=NULL,last_job=? WHERE scope=? AND opened=0',(row['id'],scope))
 def close(self):self.db.close()

def bound_failed_static_result(receipt):
 """Read only the exact phase result bound by its original completed lease.

 This is a classifier, not a new physical validator. Missing or inconsistent
 evidence must stay blocked; no unknown error becomes a physical rejection.
 """
 spec_path=Path(receipt['spec']).resolve(strict=True)
 need(sha(spec_path)==receipt['spec_sha256'],'CLASSIFIER_FROZEN_SPEC_SHA_MISMATCH')
 spec=read(spec_path);phases=spec['phases'];attempts=receipt['attempts']
 need(len(phases)==len(attempts)==1,'CLASSIFIER_ONE_STATIC_PHASE_REQUIRED')
 phase,attempt=phases[0],attempts[0]
 need(receipt['phase']==phase['phase']==attempt['phase']=='static'and receipt['phase_started']is True,'CLASSIFIER_STARTED_STATIC_REQUIRED')
 proof=attempt['receipt'];need(isinstance(proof,dict),'CLASSIFIER_STAGE_RESULT_REF_REQUIRED')
 relative=Path(phase['receipt']);need(not relative.is_absolute()and '..'not in relative.parts,'CLASSIFIER_RESULT_PATH_ESCAPE')
 expected=(spec_path.parent/relative).resolve(strict=True);path=Path(proof['path']).resolve(strict=True)
 need(path==expected and path.is_relative_to(spec_path.parent),'CLASSIFIER_RESULT_PATH_NOT_FROZEN_PHASE')
 need(sha(path)==proof['sha256'],'CLASSIFIER_STAGE_RESULT_SHA_MISMATCH')
 result=read(path);need(isinstance(result,dict),'CLASSIFIER_RESULT_OBJECT_REQUIRED')
 need(proof['expected']==phase['pass_status']and proof['actual']==result['status'],'CLASSIFIER_STAGE_STATUS_BINDING')
 for key in('family','task','episode'):
  need(key in result and result[key]==spec[key]==receipt[key],'CLASSIFIER_RESULT_IDENTITY:'+key)
 for key in('event','discovery_event'):
  if key in result:need(result[key]==spec['event']==receipt['event'],'CLASSIFIER_RESULT_EVENT_IDENTITY')
 if 'spec'in result:
  declared=result['spec'];declared=declared['path']if isinstance(declared,dict)else declared
  need(Path(declared).resolve(strict=True)==spec_path,'CLASSIFIER_RESULT_DECLARED_SPEC_PATH')
 if 'spec_sha256'in result:need(result['spec_sha256']==receipt['spec_sha256'],'CLASSIFIER_RESULT_DECLARED_SPEC_SHA')
 args=phase.get('args',[])
 if '--candidate'in args:
  candidate_path=Path(args[args.index('--candidate')+1]).resolve(strict=True)
  need(candidate_path.is_relative_to(spec_path.parent),'CLASSIFIER_CANDIDATE_PATH_ESCAPE')
  name=str(candidate_path.relative_to(spec_path.parent));need(spec['file_sha256'][name]==sha(candidate_path),'CLASSIFIER_CANDIDATE_SHA_CHANGED')
  candidate=read(candidate_path)
  if 'parent_source_id'in result:need(result['parent_source_id']==candidate['parent_source_id'],'CLASSIFIER_RESULT_CANONICAL_PARENT')
  if 'original_candidate_sha256'in result:need(result['original_candidate_sha256']==spec['file_sha256'][name],'CLASSIFIER_RESULT_ORIGINAL_CANDIDATE_SHA')
 return result

def classify(receipt,log_text=''):
 """Exact existing gates, including SHA-bound legacy Static JSON summaries."""
 if not receipt.get('finished'):return 'RUNNING_OR_RECONCILE'
 if receipt.get('status')in('STATIC_PASS','PREFIX_PASS','FULL_PASS'):return 'STAGE_PASS'
 text='\n'.join(str(receipt.get(k,''))for k in('error_type','error'))+'\n'+log_text
 if any(re.search(r'\b'+re.escape(t)+r'\b',text)for t in CODE_TYPES):return 'BLOCKED_CODE'
 # Preserve the original before-start resource classification without requiring
 # a child result that cannot exist before a Worker actually starts.
 if receipt.get('phase_started')is False:
  return 'RESOURCE_WAIT'if receipt.get('error')in RESOURCE_TAGS or str(receipt.get('error','')).startswith('blocked by active dispatch lock: ')else'BLOCKED_CODE'
 structured=None
 if receipt.get('phase')=='static'and 'attempts'in receipt:
  try:structured=bound_failed_static_result(receipt)
  except(OSError,ValueError,TypeError,KeyError,IndexError):return 'BLOCKED_RECONCILIATION'
  details='\n'.join(str(structured.get(k,''))for k in('failure','geometry_failure','traceback'))
  if any(re.search(r'\b'+re.escape(t)+r'\b',details)for t in CODE_TYPES):return 'BLOCKED_CODE'
  if structured['status']not in('FAILED_STATIC','FAILED_STATIC_GATE'):return 'BLOCKED_RECONCILIATION'
  # Legacy workers catch original gate exceptions and print a compact JSON
  # summary instead of an exception line. Only existing exact tags are used.
  from static_visibility_rejection_v1 import measured_d4_visibility_rejection
  if measured_d4_visibility_rejection(structured):return 'PHYSICAL_REJECTED'
  gate=structured.get('geometry_failure')
  tags={gate}if isinstance(gate,str)and gate in PHYSICAL_TAGS else set()
  failure=structured.get('failure')
  if isinstance(failure,str):
   match=re.fullmatch(r'(?:ValueError|RuntimeError):\s*([A-Z][A-Z0-9_]+)',failure.strip())
   if match and match.group(1)in PHYSICAL_TAGS:tags.add(match.group(1))
  tags.update(re.findall(r'(?:^|\n)(?:ValueError|RuntimeError): ([A-Z][A-Z0-9_]+)(?=\s*(?:\n|$))',str(structured.get('traceback',''))))
  if tags & PHYSICAL_TAGS:return 'PHYSICAL_REJECTED'
 # Original exact exception handling remains for other phases and older
 # outer-scope exceptions. Unknown diagnostics never manufacture a new gate.
 tags=set(re.findall(r'(?:^|\n)(?:ValueError|RuntimeError): ([A-Z][A-Z0-9_]+)(?=\s*(?:\n|$))',text))
 if str(receipt.get('error',''))in PHYSICAL_TAGS:tags.add(receipt['error'])
 if tags & PHYSICAL_TAGS:return 'PHYSICAL_REJECTED'
 if receipt.get('phase')=='full':return 'FULL_LIFECYCLE_RECONCILE'
 return 'BLOCKED_CODE'

class Driver:
 def __init__(self,store,port,root,*,enable_gpu=False):
  self.store,self.port,self.root=store,port,Path(root);self.enable_gpu=enable_gpu;self.stopping=False
 def blocked(self,row,reason,exception=None,log_text='',physical_complete=None):
  row=dict(row)
  row.setdefault('phase',row.get('stage','UNKNOWN'))
  if self.store.get(row['id']) is None:
   parent=row.get('parent')or row.get('canonical_parent');cfg=row.get('config')or row.get('config_fingerprint')
   if parent and cfg and row['phase'] in STAGES:
    spec=row['spec']if isinstance(row['spec'],dict)else dict(path=row['spec'],sha256=row['spec_sha'])
    self.store.add(dict(id=row['id'],family=row['family'],task=row['task'],parent=parent,configuration_sha256=cfg,phase=row['phase'],spec=spec,core_candidate_id=row.get('core_candidate_id')),row.get('origin','external'),'DISPATCH_INTENT')
  evidence=dict(schema='RPCL_AUTONOMOUS_JOB_BLOCKED/1',at_unix=time.time(),job_id=row['id'],family=row['family'],task=row['task'],phase=row['phase'],input_spec=dict(path=row['spec'],sha256=row['spec_sha']),reason=reason,traceback=traceback.format_exc()if exception else log_text,traceback_origin='PYTHON_EXCEPTION'if exception else'ORIGINAL_WORKER_LOG_VERBATIM',gpu_retry_allowed=False)
  normalized=re.sub(r'/(?:[^\s\"\']+/)*[^\s\"\']+','<PATH>',log_text.strip().splitlines()[-1]if log_text.strip()else str(exception))
  normalized=re.sub(r'\b[0-9a-fA-F]{16,64}\b','<HASH>',normalized);normalized=re.sub(r'\b\d+\b','#',normalized)
  signature=digest([reason,type(exception).__name__ if exception else next((t for t in CODE_TYPES if t in log_text),'UNKNOWN_CODE_ERROR'),normalized])
  path=self.root/'BLOCKED'/(row['id']+'_'+signature[:16]+'.json');atomic(path,evidence)
  if self.store.event('blocked:'+row['id']+':'+signature,row['id'],reason,dict(evidence_path=str(path),evidence_sha256=sha(path),signature=signature)):
   if reason=='BLOCKED_CODE':self.store.code_error(row,signature)
  if self.store.get(row['id']) is not None:
   previous=json.loads(self.store.get(row['id'])['payload'])
   if physical_complete is None and previous.get('physical_complete')is True:physical_complete=True
   self.store.update(row['id'],reason,blocked_evidence=str(path),last_error=reason,physical_complete=physical_complete,no_gpu_repeat=physical_complete is not False)
 def ingest(self,manifest):
  for job in manifest['jobs']:
   try:
    pinned(job['spec'])
    if not job.get('metadata_only'):pinned(job['broker'])
    prior=self.store.get(job['id'])
    validation=dict(job)
    if prior:
     need(prior['spec']==job['spec']['path'] and prior['spec_sha']==job['spec']['sha256'] and prior['parent']==job['parent'] and prior['config']==job['configuration_sha256'],'EXISTING_JOB_INPUT_IDENTITY_CHANGED')
     prior_payload=json.loads(prior['payload'])
     if prior_payload.get('lease_path'):validation['lease_path']=prior_payload['lease_path']
    self.port.validate_external(validation)
    self.store.add(job,state='ADOPTING'if job.get('lease_path')else'READY')
   except Exception as error:
    record=dict(job=job,error=str(error),traceback=traceback.format_exc(),stage='MANIFEST_ENTRY_QUARANTINE',gpu_used=False)
    atomic(self.root/'QUARANTINE'/(digest(job)+'.json'),record);self.store.event('ingest:'+digest(job),job.get('id'),'QUARANTINED',record)
 def activate_cpu_successors(self):
  # A new frozen CPU route can resume a preserved completed result. Its exact
  # simulation identity never changes and it is never returned to GPU READY.
  holds={'AWAITING_LIFECYCLE_CONFIG','TASK_ADMISSION_REQUIRED','POSTPROCESS_ONLY','BLOCKED_RECONCILIATION','BLOCKED_CODE'}
  for row in self.store.rows():
   if row['phase']!='full' or row['state']not in holds:continue
   payload=json.loads(row['payload'])
   revision=getattr(self.port,'lifecycle_revision',lambda job:None)(payload)
   if not revision or payload.get('cpu_lifecycle_revision')==revision:continue
   if row['state']=='BLOCKED_CODE' and payload.get('physical_complete')is not True:
    if payload.get('physical_complete')is False:continue
    try:
     inspection=self.port.lifecycle(payload,apply=False)
     if inspection.get('physical_complete')is not True and inspection.get('status')not in('READY_TO_PUBLISH','ALREADY_REGISTERED','COMMITTED','PUBLISHED','PHYSICAL_COMPLETE_POSTPROCESS_REQUIRED'):continue
    except Exception as error:
     self.store.event('cpu-revalidation:'+row['id']+':'+revision,row['id'],'CPU_LIFECYCLE_REVALIDATION_BLOCKED',dict(error=str(error),traceback=traceback.format_exc(),gpu_replay=False));continue
    self.store.update(row['id'],row['state'],physical_complete=True,cpu_revalidation=inspection)
   self.store.event('cpu-successor:'+row['id']+':'+revision,row['id'],'CPU_LIFECYCLE_SUCCESSOR_REGISTERED',dict(previous_state=row['state'],revision=revision,spec_sha256=row['spec_sha'],gpu_replay=False))
   self.store.update(row['id'],'POSTPROCESS_ONLY',cpu_lifecycle_revision=revision,superseded_cpu_hold=row['state'],no_gpu_repeat=True)
 def lifecycle(self,row,receipt):
  payload=json.loads(row['payload'])
  if not payload.get('lifecycle_config') and not getattr(self.port,'has_lifecycle',lambda job:False)(payload):
   self.store.update(row['id'],'AWAITING_LIFECYCLE_CONFIG',no_gpu_repeat=True);return
  result=self.port.lifecycle(payload,apply=True)
  status=result['status']
  if status in('COMMITTED','ALREADY_REGISTERED','PUBLISHED','FORMAL_FULL_PUBLISHED','FORMAL_TASK_APPROVED'):
   self.store.noncode_terminal(row)
   self.store.update(row['id'],'PUBLISHED',publication=result,no_gpu_repeat=True);self.store.event('published:'+row['id'],row['id'],'PUBLISHED',result)
  elif status=='ISOLATED_VAL_PROBE_ROUTE':self.store.update(row['id'],'ISOLATED_VAL_PROBE',publication=result,no_gpu_repeat=True)
  elif status=='TASK_ADMISSION_REQUIRED':
   self.blocked(row,'TASK_ADMISSION_REQUIRED',log_text=json.dumps(result,sort_keys=True),physical_complete=True)
   self.store.update(row['id'],'TASK_ADMISSION_REQUIRED',publication=result,no_gpu_repeat=True)
  elif status in('WAITING_FOR_PHYSICAL_RESULT','PHYSICAL_PARTIAL','BLOCKED_PHYSICAL_INCOMPLETE','ENGINEERING_REPAIR_REQUIRED'):
   self.store.update(row['id'],'BLOCKED_RECONCILIATION',publication=result,no_gpu_repeat=True)
  elif status=='BLOCKED':
   self.blocked(row,'BLOCKED_RECONCILIATION',log_text=json.dumps(result,sort_keys=True),physical_complete=result.get('physical_complete'))
   self.store.update(row['id'],'BLOCKED_RECONCILIATION',publication=result,no_gpu_repeat=True)
  elif status in('READY_TO_PUBLISH','POSTPROCESS_REQUIRED','POSTPROCESS_COMPLETE','PHYSICAL_COMPLETE_POSTPROCESS_REQUIRED','WAIT_PUBLICATION_BOUNDARY'):
   self.store.update(row['id'],'POSTPROCESS_ONLY',publication=result,no_gpu_repeat=True)
  else:raise ValueError('UNSUPPORTED_LIFECYCLE_STATUS:'+str(status))
 def reconcile(self):
  active=False
  for row in self.store.rows():
   if row['state']in TERMINAL:continue
   payload=json.loads(row['payload']);lease=payload.get('lease_path')
   if row['state']in('POSTPROCESS_ONLY','TASK_ADMISSION_REQUIRED','AWAITING_LIFECYCLE_CONFIG'):
    if payload.get('lifecycle_config') or getattr(self.port,'has_lifecycle',lambda job:False)(payload):
     try:self.lifecycle(row,{})
     except Exception as error:self.blocked(row,'BLOCKED_CODE',error)
    continue
   if not lease:
    if row['state']=='DISPATCH_INTENT'and time.time()-row['updated']>300:self.blocked(row,'BLOCKED_RECONCILIATION',log_text='Stale dispatch intent without a bound lease; no automatic physical retry.')
    continue
   receipt_path=Path(lease)/'RESULT.json'
   if not receipt_path.is_file():
    if self.port.lease_alive(payload):active=True;continue
    self.blocked(row,'BLOCKED_RECONCILIATION',log_text='Lease intent has no completed receipt and no authenticated live process. No automatic physical retry.');continue
   try:
    receipt=read(receipt_path)
    need(receipt.get('spec')==row['spec']and receipt.get('spec_sha256')==row['spec_sha'],'LEASE_SPEC_IDENTITY_CHANGED')
    need(all(receipt.get(k)==row[k]for k in('family','task')),'LEASE_TASK_IDENTITY_CHANGED')
    classification=classify(receipt,self.port.worker_log(receipt))
    if classification=='RUNNING_OR_RECONCILE':
     if self.port.lease_alive(payload):active=True;self.store.update(row['id'],'RUNNING');continue
     self.blocked(row,'BLOCKED_RECONCILIATION',log_text='Unfinished lease; no authenticated owner. Preserve original lease and locks.');continue
    terminal_key='lease:'+row['id']+':'+sha(receipt_path)
    if not self.store.event(terminal_key,row['id'],classification,dict(receipt=str(receipt_path),sha256=sha(receipt_path),phase_started=receipt.get('phase_started'))):continue
    if classification=='BLOCKED_CODE':
     physical_complete=False if row['phase']!='full'else None
     if row['phase']=='full'and (payload.get('lifecycle_config')or getattr(self.port,'has_lifecycle',lambda job:False)(payload)):
      inspection=self.port.lifecycle(payload,apply=False)
      physical_complete=inspection.get('physical_complete')
      if physical_complete is True or inspection['status']in('READY_TO_PUBLISH','ALREADY_REGISTERED','PUBLISHED','PHYSICAL_COMPLETE_POSTPROCESS_REQUIRED'):
       self.store.update(row['id'],'POSTPROCESS_ONLY',no_gpu_repeat=True,physical_complete=True);self.lifecycle(self.store.get(row['id']),receipt);continue
     self.blocked(row,'BLOCKED_CODE',log_text=self.port.worker_log(receipt),physical_complete=physical_complete);self.port.block_core(row,'BLOCKED_CODE');continue
    if classification=='PHYSICAL_REJECTED':self.store.noncode_terminal(row);self.store.update(row['id'],'PHYSICAL_REJECTED',no_gpu_repeat=True);self.port.block_core(row,'PHYSICAL_REJECTED');continue
    if classification in('FULL_LIFECYCLE_RECONCILE','STAGE_PASS')and row['phase']=='full':
     self.store.update(row['id'],'POSTPROCESS_ONLY',no_gpu_repeat=True);self.lifecycle(self.store.get(row['id']),receipt);continue
    if classification=='STAGE_PASS':
     self.store.noncode_terminal(row);self.port.settle_core(row,receipt);self.store.update(row['id'],'STAGE_COMPLETED');continue
    if classification=='RESOURCE_WAIT':
     self.port.settle_core(row,receipt);self.store.update(row['id'],'RESOURCE_WAIT',phase_started=False,no_gpu_retry_of_started_phase=True);continue
    self.blocked(row,'BLOCKED_RECONCILIATION',log_text=self.port.worker_log(receipt));self.port.block_core(row,'BLOCKED_RECONCILIATION')
   except Exception as error:self.blocked(row,'BLOCKED_CODE',error)
  return active
 def cycle(self):
  self.port.adopt_core(self.store)
  active=self.reconcile()
  if active:return 'DRAINING'if self.stopping else'RUNNING'
  if self.stopping:return 'DRAINED'
  from autonomy_support import retry_resources,global_hold
  config=getattr(self.port,'config',{})
  if config.get('autonomy'):
   retry_resources(self.store,config)
   if global_hold(config):return 'GLOBAL_RESOURCE_HOLD'
  if any(r['state']=='POSTPROCESS_ONLY'and json.loads(r['payload']).get('publication',{}).get('status')=='WAIT_PUBLICATION_BOUNDARY'for r in self.store.rows()):return 'WAIT_PUBLICATION_BOUNDARY'
  try:self.port.advance_original_adapters(self.store)
  except Exception as error:
   self.store.event('adapter-error:'+digest([type(error).__name__,str(error)]),None,'CPU_ADAPTER_ERROR',dict(error=str(error),traceback=traceback.format_exc()))
  ready=[r for r in self.store.rows()if r['state']=='READY'and not self.store.circuit_open(r)]
  chosen=self.port.choose_one(self.store,ready)
  if chosen is not None:
   if not self.enable_gpu:return 'CPU_READY_VALIDATED_ONE_JOB'
   try:
    if chosen.get('origin')=='core':return 'RUNNING'if self.port.launch_core_one(self.store,chosen)else'IDLE_WAITING_ORIGINAL_GUARD'
    self.port.validate_external(json.loads(chosen['payload']));self.store.update(chosen['id'],'DISPATCH_INTENT')
    result=self.port.launch_external(chosen);self.store.update(chosen['id'],'RUNNING',**result)
    self.store.event('dispatch:'+chosen['id']+':'+result['lease_path'],chosen['id'],'DISPATCHED',dict(spec_sha256=chosen['spec_sha'],reason='ORIGINAL_N1_POLICY_RECHECKED',launch_epoch=result['launch_epoch'],lease_path=result['lease_path'],adopted=False));return 'RUNNING'
   except Exception as error:self.blocked(chosen,'BLOCKED_CODE',error);return 'BLOCKED_JOB_CONTINUE_OTHERS'
  if not self.enable_gpu:return 'CPU_READY_NO_GPU_DISPATCH'
  return 'IDLE_WAITING_LEGAL_CANDIDATE'

def status(store,phase,config):
 counts={r['state']:r['n']for r in store.db.execute('SELECT state,count(*)n FROM jobs GROUP BY state')}
 return dict(schema=VERSION,at_unix=time.time(),pid=os.getpid(),phase=phase,production_mode='TASK_FIRST',bulk_dispatch_enabled=False,jobs_by_state=counts,open_circuits=[dict(r)for r in store.db.execute('SELECT * FROM circuits WHERE opened=1')],config_sha256=digest(config),gpu_execution_via_original_guards_only=True)

def main():
 from resident_port import ResidentPort,preflight
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True);p.add_argument('--preflight',action='store_true');p.add_argument('--enable-gpu-dispatch',action='store_true');a=p.parse_args();config=read(a.config)
 result=preflight(config)
 if a.preflight:
  port=ResidentPort(config,readonly=True)
  result.update(original_v11_import_and_pins='PASS',core_queue={r['status']:r['n']for r in port.db.execute('SELECT status,count(*)n FROM candidate GROUP BY status')},static_prefix_capacity_fix='WORKFLOW_ONLY_FULL_GATES_UNCHANGED')
  print(json.dumps(result));return
 root=Path(config['root']);root.mkdir(parents=True,exist_ok=True)
 # Same physical admission controller lock as v11: no parallel coordinator.
 with Path(config['original_controller_lock']).open('a')as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  store=Store(root/'orchestrator.sqlite3');port=ResidentPort(config);driver=Driver(store,port,root,enable_gpu=a.enable_gpu_dispatch)
  for sig in(signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,lambda *_:setattr(driver,'stopping',True))
  driver.ingest(read(pinned(config['external_manifest'])));driver.activate_cpu_successors()
  phase='STARTING';heartbeat=0;heartbeat_stop=threading.Event();phase_ref={'value':phase}
  def heartbeat_worker():
   while not heartbeat_stop.wait(min(600,config.get('heartbeat_s',600))):
    try:
     with sqlite3.connect('file:'+str(root/'orchestrator.sqlite3')+'?mode=ro',uri=True,timeout=15)as db:
      db.row_factory=sqlite3.Row;summary=dict(schema=VERSION,pid=os.getpid(),phase=phase_ref['value'],at_unix=time.time(),bulk_dispatch_enabled=False,jobs_by_state={r['state']:r['n']for r in db.execute('SELECT state,count(*)n FROM jobs GROUP BY state')})
     atomic(root/'STATUS.json',summary);port.write_status(summary)
    except Exception as error:atomic(root/'STATUS_REFRESH_BLOCKED.json',dict(at_unix=time.time(),error=str(error),traceback=traceback.format_exc()))
  heartbeat_thread=threading.Thread(target=heartbeat_worker,name='taskfirst-status-600s',daemon=True);heartbeat_thread.start()
  try:
   while True:
    driver.stopping=driver.stopping or(root/'STOP').exists();phase=driver.cycle();phase_ref['value']=phase
    if time.monotonic()>=heartbeat:
     summary=status(store,phase,config);atomic(root/'STATUS.json',summary);port.write_status(summary);heartbeat=time.monotonic()+min(600,config.get('heartbeat_s',600))
    if phase=='DRAINED':break
    time.sleep(config.get('poll_s',5))
  finally:
   heartbeat_stop.set();heartbeat_thread.join(timeout=2);summary=status(store,'DRAINED'if driver.stopping else'EXITED',config);atomic(root/'STATUS.json',summary);port.write_status(summary);store.close()
if __name__=='__main__':main()
