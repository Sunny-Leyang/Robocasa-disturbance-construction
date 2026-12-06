"""Fail closed when native-contact selection disagrees with the frozen event.

Used only for newly versioned workers; never rewrites historical frozen cases.
An alternate event needs a new candidate and full geometry/boundary validation.
"""
def require_frozen_event(frozen, derived):
    if type(frozen) is not int or type(derived) is not int or frozen != derived:
        raise ValueError('FROZEN_EVENT_REQUIRES_VERSIONED_CANDIDATE')

def patch_worker(raw):
    import inspect
    marker='CODE=Path('
    line='event,first=choose_event(rows,5,len(states)-1,allowed);segment='
    if raw.count(marker)!=1 or raw.count(line)!=1:
        raise ValueError('FROZEN_EVENT_WORKER_TEMPLATE_CHANGED')
    raw=raw.replace(marker,inspect.getsource(require_frozen_event)+'\n'+marker,1)
    raw=raw.replace(line,"derived_event,first=choose_event(rows,5,len(states)-1,allowed);result.update(discovery_event=event,derived_event=derived_event,original_candidate_event_preserved=(event==derived_event));require_frozen_event(event,derived_event);segment=",1)
    compile(raw,'new_frozen_event_static_worker.py','exec')
    return raw
