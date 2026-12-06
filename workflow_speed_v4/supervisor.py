"""Server-side bounded restart supervision; never kills a physical Worker."""
import argparse,fcntl,hashlib,json,os,signal,subprocess,sys,time,threading
from pathlib import Path
from orchestrator import atomic,need,pinned,read

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--enable-gpu-dispatch',action='store_true');p.add_argument('--preflight',action='store_true');a=p.parse_args();config=read(a.config);root=Path(config['root']);need(not(config.get('source_only_supervision')and a.enable_gpu_dispatch),'SOURCE_ONLY_SUPERVISOR_FORBIDS_GPU_DISPATCH')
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
    helper=pinned(config['cpu_supplier'])
    with(root/'cpu_supply.launch.log').open('ab',buffering=0)as out:
     tick=subprocess.run([sys.executable,'-B',str(helper),'--config',str(a.config.resolve())],env=env,stdout=out,stderr=subprocess.STDOUT,timeout=180)
    failures=failures+1 if tick.returncode else 0
    if failures>=3:
     atomic(root/'CPU_SUPPLY_SUPERVISOR_BLOCKED.json',dict(status='BLOCKED_THREE_CPU_CHILD_ERRORS',failures=failures,gpu_used=False));return
    delay=config.get('cpu_supply_gap_s',10)
    try:
     result=read(root/'CPU_SUPPLY_STATUS.json')
     if result.get('status')in('SAVED_PARENT_INVENTORY_EXHAUSTED','QUALITY_BUFFER_FULL'):
      delay=max(delay,config.get('cpu_idle_gap_s',120))
     elif result.get('status')in('WAIT_CPU_RESOURCE_OR_PAUSE','WAIT_CPU_RESOURCE_OR_DISK_GUARD'):
      delay=max(delay,config.get('cpu_resource_wait_gap_s',60))
    except(OSError,ValueError):pass
    if cpu_stop.wait(delay):return
  cpu_thread=threading.Thread(target=cpu_supply,name='cpu-supply-own-process',daemon=True);cpu_thread.start()
  if config.get('source_only_supervision'):
   atomic(root/'SUPERVISOR_STATUS.json',dict(status='RUNNING_CPU_ONLY',pid=os.getpid(),mode='SOURCE_ONLY_CPU',gpu_dispatch_enabled=False,original_gpu_factory_initialized=False))
   while not stopping and not(root/'STOP').exists() and cpu_thread.is_alive():
    cpu_stop.wait(1)
   cpu_stop.set();cpu_thread.join(timeout=185)
   atomic(root/'SUPERVISOR_STATUS.json',dict(status='DRAINED'if stopping or(root/'STOP').exists()else'BLOCKED_CPU_SUPPLIER_EXITED',pid=os.getpid(),physical_worker_terminated=False,gpu_dispatch_enabled=False))
   return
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
