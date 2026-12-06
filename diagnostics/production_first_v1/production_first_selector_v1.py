"""Bounded scheduling successor. Original selector retains all admission checks.
No count rewrite, physical admission, GPU allocation, or deployment occurs here.
"""

def wrap_selector(original, identity, snapshot, cooldown):
    def select(rows, owners, approved, counts, *args, **kwargs):
        evidence, produced_parents = snapshot()
        costs, now = cooldown()
        from first_full_only_v1 import original_cooldown_holds
        eligible=[];held=[]
        for row in rows:
            r=dict(row);ident=r.get('id');proof=evidence.get(ident)
            try:
                identity(r,owners)
                if original_cooldown_holds(r,costs,now):raise ValueError('ORIGINAL_STATIC_FAILURE_COOLDOWN')
                if not proof or proof.get('independent_replay_readback')!='PASS':raise ValueError('REAL_PREFIX_REPLAY_REQUIRED')
                if proof.get('candidate_fingerprint')!=r.get('config_fingerprint'):raise ValueError('FROZEN_CONFIGURATION_MISMATCH')
                parent=r.get('canonical_parent')
                if not parent or parent!=proof.get('canonical_parent'):raise ValueError('PARENT_BINDING_REQUIRED')
                if parent in produced_parents:raise ValueError('PREVIOUSLY_PRODUCED_PARENT')
                if proof.get('event')!=r.get('event'):raise ValueError('FROZEN_EVENT_MISMATCH')
                if proof.get('frames')!=proof['event']+1 or proof.get('first_over_09')is not None:raise ValueError('INCOMPLETE_OR_FAILED_REPLAY')
                error=proof.get('max_l2')
                if type(error)not in(int,float)or not 0<=error<=.09:raise ValueError('REPLAY_THRESHOLD')
                # Ask the unchanged policy to validate each candidate, with real counts.
                chosen,audit=original([row],owners,approved,counts,*args,**kwargs)
                if chosen is None:
                    held.append(dict(id=ident,reason='ORIGINAL_SELECTOR_REJECTION',audit=audit));continue
                eligible.append(((error,proof['event'],proof.get('maximum_contacts',10**9),ident),row))
            except (ValueError,KeyError,TypeError)as e:held.append(dict(id=ident,reason=str(e)))
        if not eligible:return None,dict(policy='PRODUCTION_FIRST_V1',scope_held_jobs=held,physical_validation_granted_here=False)
        row=min(eligible,key=lambda x:x[0])[1]
        chosen,audit=original([row],owners,approved,counts,*args,**kwargs)
        return chosen,dict(audit,production_first=True,scope_held_jobs=held,physical_validation_granted_here=False)
    return select
