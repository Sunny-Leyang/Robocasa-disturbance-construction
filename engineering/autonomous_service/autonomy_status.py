"""Read-only operational/accounting snapshot; portable export contains no HPC paths."""
from pathlib import Path
import json,sqlite3,time,collections,datetime,subprocess,os,psutil
from orchestrator import atomic,read
from autonomy_support import global_hold

def _time(value):
 if isinstance(value,(int,float)):return float(value)
 try:
  dt=datetime.datetime.fromisoformat(str(value).replace('Z','+00:00'));return (dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)).timestamp()
 except(ValueError,TypeError):return None

def inspect(config):
 root=Path(config['root']);service=Path(config['autonomy']['service_root']);now=time.time();rows=read(service/'production_index.json')['samples'];ledger=service.parent/'production_events_v1.sqlite3'
 with sqlite3.connect('file:'+str(root/'orchestrator.sqlite3')+'?mode=ro',uri=True)as db:
  db.row_factory=sqlite3.Row;jobs=[dict(r)for r in db.execute('select *from jobs')];events=db.execute("select job,max(at) from events where kind='PUBLISHED'group by job").fetchall()
 with sqlite3.connect('file:'+str(ledger)+'?mode=ro',uri=True)as db:
  db.row_factory=sqlite3.Row;injections=[dict(r)for r in db.execute("select *from events where phase='injection'and status='SUCCESSFULLY_INJECTED'")];readbacks={r[0]for r in db.execute("select distinct execution_id from events where phase='full'and status='INDEPENDENT_READBACK_PASS'")}
 indexed={r['execution_id']:r for r in rows};confirmed={r['execution_id']for r in injections if r['execution_id']in indexed and indexed[r['execution_id']].get('successful_injection')is True};families={}
 for f in ('D1','D2','D3','D4'):
  subset=[r for r in rows if r['family']==f];families[f]=dict(target_successful_injections=600,verified_successful_injections=sum(r['execution_id']in confirmed for r in subset),historical_injection_unknown=sum(r.get('successful_injection')is not True for r in subset),engineering_full_indexed=sum(r.get('engineering')=='AUTO_ENGINEERING_PASS'for r in subset),independent_readback_ledger=sum(r['execution_id']in readbacks for r in subset),accepted_set_status=dict(collections.Counter(r.get('formal_admission','UNKNOWN')for r in subset)),pi_labels=dict(collections.Counter(r.get('pi_label','UNKNOWN')for r in subset)),training_eligibility=dict(collections.Counter(str(r.get('training_eligible','UNKNOWN'))for r in subset)))
 iq=[]
 for r in injections:
  if r['execution_id']not in confirmed:continue
  value=next((r[k]for k in ('recorded','at','at_utc','created_at','timestamp','created','time','ts','utc')if k in r),None);t=_time(value)
  if t is not None:iq.append((r['execution_id'],t))
 lease_active=[r for r in jobs if r['state']in ('RUNNING','ADOPTING')];supervisor=read(root/'SUPERVISOR_STATUS.json');pid=supervisor.get('pid');alive=False
 try:proc=psutil.Process(pid);alive=proc.status()!=psutil.STATUS_ZOMBIE and str(Path(config['orchestrator']['path']).with_name('supervisor.py'))in proc.cmdline()
 except(psutil.Error,TypeError):pass
 owners=read(config['autonomy']['q9_owners']['path'])['rows'];covered={(r['family'],r['source_task'])for r in rows if r.get('engineering')=='AUTO_ENGINEERING_PASS'};missing=[x for x in owners if(x['family'],x['task'])not in covered]
 gpu=dict(host_index=0,broker_admission='BLOCKED_GLOBAL_RESOURCE_HOLD'if global_hold(config)else'REQUIRES_ORIGINAL_BROKER_FRESH_ADMISSION')
 try:
  n=subprocess.run(['nvidia-smi','--id=0','--query-gpu=utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=4)
  gpu.update(telemetry_status='AVAILABLE'if n.returncode==0 else'UNAVAILABLE',telemetry=n.stdout.strip()if n.returncode==0 else n.stderr[-250:])
 except(OSError,subprocess.TimeoutExpired):gpu.update(telemetry_status='UNKNOWN')
 state=read(root/'STATUS.json')if(root/'STATUS.json').exists()else{};supply=read(Path(config['autonomy']['continuation_root'])/'AUTOMATIC_SUPPLY_STATUS.v1.json')
 result=dict(schema='RPCL_AUTONOMOUS_OPERATIONAL_STATUS/1',at_unix=now,supervisor_alive=alive,supervisor_pid=pid,phase=state.get('phase','UNKNOWN'),global_hold=global_hold(config),gpu_dispatch_armed='--enable-gpu-dispatch'in supervisor.get('command',[]),active_tasks=[dict(task=r['task'],family=r['family'],phase=r['phase'],job=r['id'])for r in lease_active],queue=dict(collections.Counter((r['phase']+':'+r['state'])for r in jobs)),resource_retry_exhausted=sum(bool(json.loads(r['payload']).get('admission_retry_exhausted'))for r in jobs),rejections=dict(collections.Counter(r['state']for r in jobs if r['state']in('PHYSICAL_REJECTED','BLOCKED_CODE','BLOCKED_RECONCILIATION','RESOURCE_WAIT'))),families=families,q9_engineering_covered=sum((x['family'],x['task'])in covered for x in owners),q9_target=24,q9_missing=missing,gpu=gpu,last_successful_publication_at=max((r[1]for r in events),default=None),last_successful_injection_at=max((t for _,t in iq),default=None),throughput=dict(successful_injections_last_hour=len({e for e,t in iq if t>=now-3600})if iq or not confirmed else None,published_jobs_last_hour=sum(t>=now-3600 for _,t in events),basis='Canonical injection timestamps; published-job rate is a separate operational measure'),cpu_supply=supply,github_sync=dict(status='LOCAL_SANITIZED_STATUS_READY_REMOTE_AUTH_NOT_CONFIGURED',llm_required=False),stage_b_training='NOT_STARTED_BY_THIS_SERVICE')
 return result

def write_status(root,control_state=None):
 # Called by the existing orchestrator heartbeat, not an extra scheduler.
 config=read(Path(__file__).with_name('CONFIG.service.v1.json'));v=inspect(config);atomic(Path(root)/'AUTONOMOUS_STATUS.json',v)
 portable=dict(v);portable.pop('supervisor_pid',None);portable['global_hold']=bool(v['global_hold']);portable['cpu_supply']={k:v['cpu_supply'][k]for k in ('status','at_unix','gpu_used')if k in v['cpu_supply']};portable['gpu']={k:v['gpu'][k]for k in ('host_index','broker_admission','telemetry_status')if k in v['gpu']}
 for r in portable['active_tasks']:r.pop('job',None)
 public=Path(__file__).with_name('PUBLIC_STATUS.json');atomic(public,portable)
 from progress_git_sync import sync
 v['github_sync']=sync(config,public);atomic(Path(root)/'AUTONOMOUS_STATUS.json',v)
 return v
