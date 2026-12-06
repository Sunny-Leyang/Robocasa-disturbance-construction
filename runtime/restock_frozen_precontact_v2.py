"""Honor an already selected D1 event without changing native contact gates."""
def choose_frozen_event(choose_event, rows, minimum_margin, requested, allowed):
    event, first = choose_event(rows, minimum_margin, requested, allowed)
    if event != requested:
        raise ValueError('FROZEN_EVENT_REQUIRES_VERSIONED_CANDIDATE')
    # The certificate margin is measured, rather than a false fixed value.
    return event, first, first-event

def patch_worker(raw):
    import inspect
    line='event,first=choose_event(rows,5,len(states)-1,allowed);segment='
    if raw.count(line)!=1 or raw.count("'margin_frames':5")!=1 or raw.count('CODE=Path(')!=1:
        raise ValueError('RESTOCK_PRECONTACT_WORKER_TEMPLATE_CHANGED')
    raw=raw.replace('CODE=Path(',inspect.getsource(choose_frozen_event)+'\nCODE=Path(',1)
    raw=raw.replace(line,'event,first,measured_margin=choose_frozen_event(choose_event,rows,5,event,allowed);segment=',1)
    raw=raw.replace("'margin_frames':5","'margin_frames':measured_margin",1)
    compile(raw,'restock_frozen_precontact_v2_worker.py','exec')
    return raw
