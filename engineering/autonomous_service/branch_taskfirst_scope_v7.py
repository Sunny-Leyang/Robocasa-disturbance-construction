"""Task-first priority for original qualified core routes and exact registered branch routes."""
def attach_resident(resident,config):
 from orchestrator import load,pinned
 resident=load(pinned(config['first_full_delegate']),'branch_continuation_original_chain').attach_resident(resident,config)
 import os
 authority=config.get('shared_quota_authority')
 if authority:
  pinned(authority);os.environ['RPCL_QUOTA_AUTHORITY_BINDING']=authority['path'];os.environ['RPCL_QUOTA_AUTHORITY_BINDING_SHA256']=authority['sha256']
 original=resident.controlled_train.select_one
 for component in config['recovery_quality_gates']:pinned(component)
 allowed=config.get('branch_required_static_predecessors',{})
 def select(rows,owners,approved_tasks,formal_counts,*args,**kwargs):
  train={(v[0],t)for t,v in owners.items()if v[1]=='TRAIN'}
  missing={pair for pair in train if type(formal_counts.get(pair))is int and formal_counts[pair]==0}
  import json
  from pathlib import Path
  dynamic=config.get('dynamic_static_routes')
  current=dict(allowed)
  if dynamic:
   registry=json.loads(Path(dynamic).read_text());assert registry['schema']=='RPCL_DYNAMIC_EXACT_STATIC_ROUTES/1'
   current.update({e['job_id']:e['sha256']for e in registry['entries'].values()})
  legal=[]
  for row in rows:
   r=dict(row);pair=(r['family'],r['task'])
   if pair not in train:continue
   if r.get('origin')=='core':
    # These rows have already passed original export_gpu_eligible and
    # qualification_capacity in ResidentPort; no recipe is activated here.
    if config.get('autonomy',{}).get('allow_original_core_routes')and r.get('core_candidate_id')and r.get('stage')in('static','prefix','full'):legal.append(row)
    continue
   if r.get('origin')!='external':continue
   if r.get('stage')=='full'or(r.get('stage')=='static'and current.get(r.get('id'))==r.get('spec_sha')):legal.append(row)
  priority=[r for r in legal if(r['family'],r['task'])in missing]
  chosen,audit=original(priority,owners,approved_tasks,formal_counts,*args,**kwargs)
  fallback=False
  if chosen is None:
   fallback=True;chosen,audit=original(legal,owners,approved_tasks,formal_counts,*args,**kwargs)
  return chosen,dict(audit,source_state_branch_continuation=True,original_formal_counts_preserved=True,missing_task_recovery_phase=bool(missing),qualified_full_fallback_used=fallback,only_explicit_required_static_predecessors=True)
 resident.controlled_train.select_one=select
 return resident
