"""Workflow-only scope successor: preserve the original selector and all gates."""

def original_cooldown_holds(row, costs, now):
    h=costs.get((row['family'],row['task']),{})
    return (row.get('stage')=='static' and h.get('failed_parents',0)>=3
            and now-h.get('last_failure_at',0)<900
            and not h.get('has_new_height_revision',False))


def wrap_selector(original, identity, cooldown_snapshot=None):
    def select(eligible_rows, q9_owners, approved_tasks, formal_counts, *args, **kwargs):
        allowed, held = [], []
        costs, now = cooldown_snapshot() if cooldown_snapshot else ({},0)
        for row in eligible_rows:
            try:
                pair = identity(dict(row), q9_owners)
                count = formal_counts.get(pair)
                if original_cooldown_holds(dict(row),costs,now):
                    held.append(dict(id=dict(row).get('id'),reason='ORIGINAL_STATIC_FAILURE_COOLDOWN'))
                elif type(count) is int and count == 0:
                    allowed.append(row)
                else:
                    held.append(dict(id=dict(row).get('id'), reason='FIRST_FULL_ONLY_SCOPE',
                                     formal_count=count))
            except (ValueError, KeyError, TypeError) as error:
                held.append(dict(id=dict(row).get('id'), reason=str(error)))
        selected, audit = original(allowed, q9_owners, approved_tasks, formal_counts, *args, **kwargs)
        if selected is not None:
            pair = identity(dict(selected), q9_owners)
            if type(formal_counts.get(pair)) is not int or formal_counts[pair] != 0:
                raise ValueError('FIRST_FULL_SCOPE_CHANGED_DURING_SELECTION')
        audit = dict(audit, first_full_only=True, scope_held_jobs=held,
                     physical_validation_granted_here=False)
        return selected, audit
    return select


def attach_resident(resident, config):
    from orchestrator import load, pinned, need
    need(config.get('first_full_only') is True, 'FIRST_FULL_SCOPE_REQUIRED')
    delegate = load(pinned(config['first_full_delegate']), 'original_v12_adapter_chain_delegate')
    delegate_config=dict(config)
    broker_successor=config.get('exact_static_broker_successor')
    if broker_successor:
        need(config['original_broker']==broker_successor['successor'], 'EXACT_BROKER_CONFIG_PIN')
        pinned(broker_successor['predecessor']);pinned(broker_successor['successor'])
        delegate_config['original_broker']=broker_successor['predecessor']
    resident = delegate.attach_resident(resident, delegate_config)
    if broker_successor:
        from pathlib import Path
        old=broker_successor['predecessor'];new=broker_successor['successor']
        need(resident.SUCCESSOR_BROKER==Path(old['path']) and resident.SUCCESSOR_BROKER_SHA==old['sha256'], 'EXACT_BROKER_PREDECESSOR_CHANGED')
        resident.SUCCESSOR_BROKER=Path(new['path']);resident.SUCCESSOR_BROKER_SHA=new['sha256']
    # The outer coordinator must apply the SAME original cooldown as the inner
    # selector. Otherwise an exact recheck repeatedly selects a cooled Task and
    # returns None, starving unrelated ready Tasks. No threshold is changed.
    def cooldown_snapshot():
        import sqlite3,time
        from pathlib import Path
        with sqlite3.connect(Path(config['core_db']).as_uri()+'?mode=ro',uri=True,timeout=2)as db:
            db.row_factory=sqlite3.Row
            history=list(db.execute('SELECT * FROM candidate ORDER BY updated DESC LIMIT 1000'))
        return resident.cost_evidence(history,resident.read),time.time()
    resident.controlled_train.select_one = wrap_selector(
        resident.controlled_train.select_one, resident.controlled_train.identity,cooldown_snapshot)
    return resident
