"""One bounded CPU refill tick with its own process and SQLite connection."""
import argparse,json,time,traceback
from pathlib import Path
from orchestrator import atomic,pinned,read,load
from resident_port import ResidentPort
def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--inspect',action='store_true');a=p.parse_args();config=read(a.config);start=time.time();port=ResidentPort(config,source_only=True);r=port.r
 if a.inspect:
  print(json.dumps(dict(status='SOURCE_ONLY_CPU_INSPECTION',init_wall_s=time.time()-start,full_factory_initialized=False,gpu_used=False,task_order=r.TASK_ORDER,reduced_health=r.reduced_health(),load=r.os.getloadavg(),cpus=len(r.os.sched_getaffinity(0)),available_ram_gib=r.psutil.virtual_memory().available/2**30)));port.db.close();return
 overlay=load(pinned(config['cpu_overlay']),'taskfirst_cpu_refill_single_control_delta');overlay.attach(r,successor_binding=config.get('source_supply_successor'))
 counts=lambda:dict(parents=port.db.execute('SELECT count(DISTINCT parent) FROM scanned').fetchone()[0],task_family_pairs=port.db.execute("SELECT count(*)FROM(SELECT DISTINCT family,task FROM scanned)").fetchone()[0],candidates=port.db.execute('SELECT count(*)FROM candidate').fetchone()[0])
 before=counts();init_wall_s=time.time()-start
 try:
  phase=r.cpu_step(port.db,r.sha(r.DISCOVERY),source_only=True)
  after=counts();owners=r.q9_guard.owners();supported=set(r.TASK_ORDER)
  supported.add(('D3','AlcoholServingPrep')) # existing, frozen saved-Source fallback
  context=r.controlled_context.build_context(r.read(r.SERVICE/'production_index.json'),owners)
  gaps=[]
  for task,owner in owners.items():
   family,split=(owner['family'],owner['split'])if isinstance(owner,dict)else owner
   if str(split).upper()=='TRAIN'and context['formal_counts'].get((family,task))==0 and(family,task)not in supported:
    gaps.append(dict(task=task,family=family,reason='MISSING_FIRST_FULL_TASK_SOURCE_ADAPTER'))
  result=dict(status=phase,at_unix=time.time(),wall_s=time.time()-start,init_wall_s=init_wall_s,full_factory_initialized=False,before=before,after=after,delta={k:after[k]-before[k]for k in before},source_only=True,gpu_used=False,original_cursor_and_reject_cache_preserved=True,unsupported_adapter_gaps=gaps,independent_discovery_services_preserved=True)
 except Exception as error:
  result=dict(status='BLOCKED_CPU_SUPPLY_CODE',at_unix=time.time(),error=str(error),traceback=traceback.format_exc(),gpu_used=False,source_only=True)
 atomic(Path(config['root'])/'CPU_SUPPLY_STATUS.json',result);print(json.dumps(result))
 if result['status']=='BLOCKED_CPU_SUPPLY_CODE':raise SystemExit(1)
if __name__=='__main__':main()
