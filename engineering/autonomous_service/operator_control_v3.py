"""Same RPCL operator interface, current pinned release; no per-job human or LLM calls."""
from pathlib import Path
import argparse,fcntl,json,os,subprocess,sys,time,hashlib,psutil
HERE=Path(__file__).resolve().parent
CONFIG=HERE/'CONFIG.service.v1.json'
EXPECTED_CONFIG_SHA='fd3422ab0dde3a5e752fec15b1f03c117030db882ab50af8ae14aec28e305dc3'

def load_config():
 if hashlib.sha256(CONFIG.read_bytes()).hexdigest()!=EXPECTED_CONFIG_SHA:raise RuntimeError('FROZEN_SERVICE_CONFIG_CHANGED')
 return json.loads(CONFIG.read_text())
def existing(root):
 p=root/'SUPERVISOR_STATUS.json'
 if not p.exists():return None
 v=json.loads(p.read_text());pid=v.get('pid')
 try:
  proc=psutil.Process(pid)
  if proc.status()!=psutil.STATUS_ZOMBIE and any(str(x).endswith('/supervisor.py')for x in proc.cmdline()):return dict(v,actual_command=proc.cmdline())
 except(psutil.Error,TypeError):pass
 return None

def main():
 a=argparse.ArgumentParser();a.add_argument('command',choices=('start','status','stop','resume'));a.add_argument('--cpu-only',action='store_true');args=a.parse_args();c=load_config();root=Path(c['root'])
 if args.command=='status':
  from autonomy_status import write_status
  print(json.dumps(write_status(root),indent=2));return
 with(root/'operator.lock').open('a')as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if args.command=='stop':
   p=root/'STOP'
   if not p.exists():
    with p.open('x')as f:f.write('OPERATOR_REQUESTED_SAFE_DRAIN\n');f.flush();os.fsync(f.fileno())
   print(json.dumps(dict(status='GRACEFUL_DRAIN_REQUESTED',physical_workers_force_stopped=False)));return
  running=existing(root)
  if running:
   same=str(CONFIG)in running['actual_command'];print(json.dumps(dict(status='ALREADY_RUNNING'if same else'OTHER_RELEASE_RUNNING_USE_GRACEFUL_UPGRADE',pid=running['pid'],duplicate_started=False)));return
  for file in (root/'supervisor.lock',Path(c['original_controller_lock'])):
   with file.open('a')as f:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  env=dict(os.environ);p=Path(c['cpu_environment']['path']);assert hashlib.sha256(p.read_bytes()).hexdigest()==c['cpu_environment']['sha256'];env.update(json.loads(p.read_text())['env']);env.update(CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable',PYTHONDONTWRITEBYTECODE='1')
  supervisor=Path(c['orchestrator']['path']).with_name('supervisor.py');check=subprocess.run([sys.executable,'-B',str(supervisor),'--config',str(CONFIG),'--preflight'],env=env,capture_output=True,text=True,timeout=180)
  if check.returncode:raise RuntimeError('ORIGINAL_SERVICE_PREFLIGHT_FAILED:'+check.stderr[-2000:])
  stopped=root/'STOP'
  if stopped.exists():
   if stopped.read_text()!='OPERATOR_REQUESTED_SAFE_DRAIN\n':raise RuntimeError('UNRECOGNIZED_STOP_REQUIRES_OPERATOR_REVIEW')
   archive=root/'operator_stops';archive.mkdir(exist_ok=True);stopped.rename(archive/('STOP.'+str(time.time_ns())))
  # A resource HOLD is intentionally not removed. The original controller
  # stays armed but fail-closed until authorized resource recovery is complete.
  argv=[sys.executable,'-B',str(supervisor),'--config',str(CONFIG)]+([]if args.cpu_only else['--enable-gpu-dispatch'])
  logs=root/'operator_logs';logs.mkdir(exist_ok=True);log=logs/('service.'+str(time.time_ns())+'.log')
  with log.open('xb')as out:proc=subprocess.Popen(argv,env=env,cwd='/workspace',stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)
  from autonomy_support import global_hold
  value=dict(status='SERVICE_STARTED_RESOURCE_HOLD'if global_hold(c)else'SERVICE_STARTED',pid=proc.pid,created=psutil.Process(proc.pid).create_time(),gpu_dispatch_armed=not args.cpu_only,global_hold=global_hold(c),interactive_session_required=False,log=str(log))
  with(root/('OPERATOR_START_'+str(proc.pid)+'.json')).open('x')as f:json.dump(value,f,indent=2)
  print(json.dumps(value))
if __name__=='__main__':main()
