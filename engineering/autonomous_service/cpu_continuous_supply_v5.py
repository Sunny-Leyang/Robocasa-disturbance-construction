"""Single-purpose bounded ticks around the validated v4 supplier; no LLM or GPU launch."""
from pathlib import Path
import argparse,sys,os,json,importlib.util,time,traceback
from orchestrator import Store,pinned,read,atomic
from autonomy_support import global_hold,cpu_child

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);a=p.parse_args();c=read(a.config);D=Path(c['autonomy']['continuation_root']);os.environ.update(CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable');sys.path[:0]=[str(D),*os.environ.get('PYTHONPATH','').split(':')]
 path=pinned(c['cpu_supplier_predecessor']);s=importlib.util.spec_from_file_location('validated_v4_supply_functions',path);old=importlib.util.module_from_spec(s);s.loader.exec_module(old)
 sp=pinned(c['cpu_source_port']);port_module=old.load(sp,'existing_source_only_port_v5');port=port_module.ResidentPort(c,source_only=True);store=Store(Path(c['root'])/'orchestrator.sqlite3');start=time.time();result={}
 try:
  changes=old.reconcile_static(port.db,store);hold=global_hold(c)
  result=dict(at_unix=start,reconciled_static=changes,gpu_used=False,status='WAIT_CPU_RESOURCE',production_increment=0)
  if hold:result.update(status='GLOBAL_RESOURCE_HOLD_METADATA_ONLY',hold=hold);return
  if not port.r.reduced_health():return
  queued=old.enqueue_static(port,store,c)
  if queued:result.update(status='STATIC_BUFFER_REFILLED',enqueued_static=queued);return
  try:full=old.full_supply_one(port,store,c)if c.get('automatic_full_enqueue_enabled')else dict(status='FULL_EMITTER_DISABLED')
  except Exception as error:
   evidence=D/'automatic_supply'/('CPU_TICK_ERROR_'+str(time.time_ns())+'.json');atomic(evidence,dict(error=str(error),traceback=traceback.format_exc(),gpu_used=False));full=dict(status='CANDIDATE_EMITTER_REJECTED_PRESERVED',evidence_path=str(evidence))
  result['full_supply']=full
  if full['status']not in ('WAIT_STATIC_PASSED_NEW_PARENT','BOUNDED_FULL_BUFFER_FULL'):result['status']=full['status'];return
  if c.get('cpu_supplier_delegate_enabled',True):
   # Discovery is a separate tick purpose. Enqueue/continuity happen on later
   # ticks, so existing per-operation ceilings cannot exceed the outer budget.
   delegate=pinned(c['cpu_supplier_delegate'])
   with(Path(c['root'])/'autonomous_discovery.log').open('ab')as log:code=cpu_child([sys.executable,'-B',str(delegate),'--config',str(a.config)],env=dict(os.environ,CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable'),stdout=log,timeout=300)
   result.update(status='SOURCE_DISCOVERY_TICK_COMPLETE'if code==0 else'SOURCE_DISCOVERY_PATH_BLOCKED',discovery_returncode=code)
 finally:
  result['wall_s']=time.time()-start;atomic(D/'AUTOMATIC_SUPPLY_STATUS.v1.json',result);store.event('autonomous-cpu-tick:'+str(start),None,result.get('status','CPU_TICK_ERROR'),result);store.close();port.db.close();print(json.dumps(result),flush=True)
if __name__=='__main__':main()
