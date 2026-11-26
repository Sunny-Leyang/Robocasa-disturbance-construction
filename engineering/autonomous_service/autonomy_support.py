"""Operational retry policy only; does not confer any scientific PASS."""
from pathlib import Path
import json,time,hashlib,os,signal,subprocess

RESOURCE_ERRORS={'GPU0_UNAVAILABLE_OR_UNATTESTED','GPU0_UNAVAILABLE','ACTIVE_PHYSICAL_WORKER','ADMISSION_IDLE_BOUNDARY_LOST','DISK_BELOW_ADMISSION_WATERMARK','DISK_RESOURCE_GUARD_REJECTED'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def global_hold(config):
 service=Path(config.get('autonomy',{}).get('service_root','/data/rpcl/newest_disturbance_data/resident_v1'))
 for name in ('DISK_PAUSE_2400_HOLD.json','DISK_PAUSE_2400.json'):
  p=service/name
  if p.exists():return {'status':'GLOBAL_RESOURCE_HOLD','evidence_path':str(p),'automatic_clear_allowed':False}
 return None

def retry_resources(store,config,now=None):
 """Only retry a completed, bound broker denial with zero physical attempts."""
 if global_hold(config):return []
 now=time.time()if now is None else now;policy=config.get('autonomy',{});maximum=policy.get('resource_retry_limit',3);base=policy.get('resource_retry_backoff_s',60);changed=[]
 for raw in store.rows():
  r=dict(raw)
  if r['origin']!='external'or r['state']!='RESOURCE_WAIT':continue
  p=json.loads(r['payload']);count=int(p.get('admission_retry',0))
  if count>=maximum:
   if not p.get('admission_retry_exhausted'):
    store.update(r['id'],'RESOURCE_WAIT',admission_retry_exhausted=True);store.event('admission-retry-exhausted:'+r['id'],r['id'],'RESOURCE_RETRY_BUDGET_EXHAUSTED',dict(retries=count,phase_started=False))
   continue
  if now<float(r['updated'])+base*2**count:continue
  path=Path(p['lease_path'])/'RESULT.json';v=json.loads(path.read_text())
  if not(v.get('finished')and v.get('phase_started')is False and not v.get('attempts')):continue
  if(v.get('spec'),v.get('spec_sha256'),v.get('family'),v.get('task'),v.get('phase'))!=(r['spec'],r['spec_sha'],r['family'],r['task'],r['phase']):continue
  if v.get('error')not in RESOURCE_ERRORS and not str(v.get('error','')).startswith('blocked by active dispatch lock: '):continue
  if sha(r['spec'])!=r['spec_sha']:continue
  evidence={'path':str(path),'sha256':sha(path),'phase_started':False,'attempts':[],'previous_admission_retry':count}
  history=list(p.get('admission_history',[]));history.append(evidence)
  store.update(r['id'],'READY',admission_retry=count+1,admission_history=history,lease_path=None,pid=None,process_start_time=None,launch_epoch=None,no_gpu_repeat=False)
  store.event('admission-retry:'+r['id']+':'+str(count+1),r['id'],'BEFORE_START_RESOURCE_RETRY',evidence);changed.append(r['id'])
 return changed

def cpu_child(command,*,env,stdout,timeout,grace=10):
 """Own a CPU-only process group, including descendants, across timeout."""
 if env.get('CUDA_VISIBLE_DEVICES')!=''or env.get('MUJOCO_GL')!='disable':raise ValueError('CPU_CHILD_ENV_REQUIRED')
 proc=subprocess.Popen(command,env=env,stdout=stdout,stderr=subprocess.STDOUT,start_new_session=True)
 try:return proc.wait(timeout=timeout)
 except subprocess.TimeoutExpired:
  # The group was created exclusively for this CPU-only helper; no physical
  # worker, shared container, or unrelated training process is targeted.
  import psutil
  try:descendants=[(p.pid,p.create_time())for p in psutil.Process(proc.pid).children(recursive=True)]
  except psutil.NoSuchProcess:descendants=[]
  try:os.killpg(proc.pid,signal.SIGTERM)
  except ProcessLookupError:pass
  try:proc.wait(timeout=grace)
  except subprocess.TimeoutExpired:
   os.killpg(proc.pid,signal.SIGKILL);proc.wait()
  # Reap any descendant that ignored TERM after its parent exited. Authenticate
  # creation time and original group instead of probing arbitrary process IDs.
  for pid,created in descendants:
   try:
    child=psutil.Process(pid)
    if child.create_time()==created and child.status()!=psutil.STATUS_ZOMBIE and os.getpgid(pid)==proc.pid:child.kill()
   except(psutil.NoSuchProcess,ProcessLookupError):pass
  return 124

def external_owns_candidate(store,candidate):
 """Do not dispatch a native duplicate of an exact external claim or failed Parent."""
 for raw in store.rows():
  r=dict(raw)
  if r['origin']!='external'or(r['family'],r['task'])!=(candidate['family'],candidate['task']):continue
  if(r['spec'],r['spec_sha'])==(candidate['spec'],candidate['spec_sha']):return True
  if r['parent']!=candidate.get('canonical_parent',candidate.get('parent')):continue
  p=json.loads(r['payload'])
  if r['phase']=='full'and r['state']in('READY','RUNNING','ADOPTING','DISPATCH_INTENT','POSTPROCESS_ONLY','PUBLISHED'):return True
  if r['state']in('PHYSICAL_REJECTED','BLOCKED_CODE','BLOCKED_RECONCILIATION')and p.get('no_gpu_repeat')is True:return True
 return False
