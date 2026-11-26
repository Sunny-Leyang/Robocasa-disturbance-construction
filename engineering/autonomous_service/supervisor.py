"""Server-side bounded restart supervision; never kills a physical Worker."""
import argparse,fcntl,hashlib,json,os,signal,subprocess,sys,time,threading
from pathlib import Path
from orchestrator import atomic,need,pinned,read
from autonomy_support import cpu_child

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--enable-gpu-dispatch',action='store_true');p.add_argument('--preflight',action='store_true');a=p.parse_args();config=read(a.config);root=Path(config['root'])
 for record in config['components']:pinned(record)
 env=dict(os.environ);env.update(read(pinned(config['cpu_environment']))['env']);env.update(CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable',PYTHONDONTWRITEBYTECODE='1')
 command=[sys.executable,'-B',str(pinned(config['orchestrator'])),'--config',str(a.config.resolve())]
 if a.preflight:
  completed=subprocess.run(command+['--preflight'],env=env,check=False);raise SystemExit(completed.returncode)
 if a.enable_gpu_dispatch:command.append('--enable-gpu-dispatch')
 root.mkdir(parents=True,exist_ok=True);stopping=False;child=None
 def stop(*unused):
  nonlocal stopping
  stopping=True
  if child is not None and child.poll()is None:child.send_signal(signal.SIGTERM) # child drains; no forced kill
 for sig in(signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,stop)
 with(root/'supervisor.lock').open('a')as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  cpu_stop=threading.Event()
  def cpu_supply():
   failures=0
   while not stopping and not(root/'STOP').exists():
    try:
     helper=pinned(config['cpu_supplier'])
     with(root/'cpu_supply.launch.log').open('ab',buffering=0)as out:
      code=cpu_child([sys.executable,'-B',str(helper),'--config',str(a.config.resolve())],env=env,stdout=out,timeout=config.get('autonomy',{}).get('cpu_tick_timeout_s',480))
    except Exception as error:
     atomic(root/'CPU_THREAD_STATUS.json',dict(status='BLOCKED_CPU_HELPER_INTEGRITY_OR_EXECUTION',at_unix=time.time(),error=str(error)));stop();return
    atomic(root/'CPU_THREAD_STATUS.json',dict(status='CPU_TICK_OK'if code==0 else'CPU_TICK_FAILED',at_unix=time.time(),returncode=code,pid=os.getpid()))
    failures=failures+1 if code else 0
    if failures>=3:
     atomic(root/'CPU_SUPPLY_SUPERVISOR_BLOCKED.json',dict(status='BLOCKED_THREE_CPU_CHILD_ERRORS',failures=failures,gpu_used=False));stop();return
    if cpu_stop.wait(config.get('cpu_supply_gap_s',10)):return
  cpu_thread=threading.Thread(target=cpu_supply,name='cpu-supply-own-process',daemon=True);cpu_thread.start()
  failures=[]
  while not stopping and not(root/'STOP').exists():
   now=time.time();failures=[v for v in failures if now-v<600]
   if len(failures)>=3:
    atomic(root/'SUPERVISOR_STATUS.json',dict(status='BLOCKED_REPEATED_SERVICE_CRASH',failure_epochs=failures,physical_worker_terminated=False,pid=os.getpid()));return
   with(root/'orchestrator.launch.log').open('ab',buffering=0)as output:
    child=subprocess.Popen(command,env=env,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
    atomic(root/'SUPERVISOR_STATUS.json',dict(status='RUNNING',pid=os.getpid(),child_pid=child.pid,launch_epoch=now,command=command))
    code=child.wait()
   if stopping or(root/'STOP').exists()or code==0:break
   failures.append(time.time());atomic(root/'SUPERVISOR_STATUS.json',dict(status='RESTART_BACKOFF',returncode=code,failure_epochs=failures,physical_worker_terminated=False))
   for i in range(30):
    if stopping:break
    time.sleep(1)
  cpu_stop.set();cpu_thread.join(timeout=185)
  atomic(root/'SUPERVISOR_STATUS.json',dict(status='DRAINED',pid=os.getpid(),physical_worker_terminated=False))
if __name__=='__main__':main()
