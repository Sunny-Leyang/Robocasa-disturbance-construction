"""Task-first eligible priority with quota-governed Full fallback; exact Static pins only."""
def attach_resident(resident,config):
 from orchestrator import load,pinned
 resident=load(pinned(config['first_full_delegate']),'branch_continuation_original_chain').attach_resident(resident,config)
 original=resident.controlled_train.select_one
 for component in config['recovery_quality_gates']:pinned(component)
 allowed=config.get('branch_required_static_predecessors',{})
 def select(rows,owners,approved_tasks,formal_counts,*args,**kwargs):
  train={(v[0],t)for t,v in owners.items()if v[1]=='TRAIN'}
  missing={pair for pair in train if type(formal_counts.get(pair))is int and formal_counts[pair]==0}
  legal=[]
  for row in rows:
   r=dict(row);pair=(r['family'],r['task'])
   if r.get('origin')!='external'or pair not in train:continue
   if r.get('stage')=='full'or(r.get('stage')=='static'and allowed.get(r.get('id'))==r.get('spec_sha')):legal.append(row)
  priority=[r for r in legal if(r['family'],r['task'])in missing]
  chosen,audit=original(priority,owners,approved_tasks,formal_counts,*args,**kwargs)
  fallback=False
  if chosen is None:
   fallback=True;chosen,audit=original([r for r in legal if r.get('stage')=='full'],owners,approved_tasks,formal_counts,*args,**kwargs)
  return chosen,dict(audit,source_state_branch_continuation=True,original_formal_counts_preserved=True,missing_task_recovery_phase=bool(missing),qualified_full_fallback_used=fallback,only_explicit_required_static_predecessors=True)
 resident.controlled_train.select_one=select
 return resident
