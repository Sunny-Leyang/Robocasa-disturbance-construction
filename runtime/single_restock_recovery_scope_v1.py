"""Only the frozen ep25 recovery may proceed; no Static rerun or fallback."""
def attach_resident(resident,config):
    from orchestrator import load,pinned,need
    delegate=load(pinned(config['single_case_delegate']),'original_restock_recovery_delegate')
    resident=delegate.attach_resident(resident,config);original=resident.controlled_train.select_one
    versions=[]
    for component in config.get('recovery_quality_gates',[]):
        import sys
        path=pinned(component);previous=list(sys.path);sys.path.insert(0,str(path.parent))
        try:module=load(path,'recovery_quality_'+path.stem)
        finally:sys.path[:]=previous
        versions.append(dict(path=str(path),sha256=component['sha256'],version=getattr(module,'VERSION',None)))
    need(len(versions)>=3,'RECOVERY_QUALITY_GATE_COMPONENTS_REQUIRED')
    expected=('D1','RestockBowls',25,694);need(tuple(config['recovery_case'])==expected,'EXACT_RESTOCK_RECOVERY_REQUIRED')
    def select(rows,*args,**kwargs):
        keep=[]
        for row in rows:
            r=dict(row);stage=r.get('stage')or resident.export_scope.stage_of(r)
            if tuple(r.get(k)for k in('family','task','episode','event'))==expected and stage in('prefix','full'):keep.append(row)
        selected,audit=original(keep,*args,**kwargs)
        return selected,dict(audit,controlled_recovery_case=list(expected),static_rerun_allowed=False,unrelated_fallback_allowed=False,loaded_quality_gate_components=versions)
    resident.controlled_train.select_one=select
    return resident
