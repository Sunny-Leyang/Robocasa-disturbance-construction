"""Build derivative targets only from supplied, verified evidence; never clip.

Unknown frames stay masked. Injection never generates a PI target. This module
creates neither scientific review decisions nor accepted-set membership.
"""
from disturbance_release_contract_v3 import positive_interval,bound_evidence,read_pinned_receipt
from rpcl_window_context_v1 import validate_window_context

def build_targets(manifest):
    boundary=manifest.get('boundaries')or{};count=boundary.get('transition_count')
    if type(count)is not int or count<1:raise ValueError('TRANSITION_COUNT_REQUIRED')
    result=dict(disturbance=[-1]*count,disturbance_valid=[False]*count,
                physical_inconsistency=[-1]*count,pi_valid=[False]*count,
                training_eligible=False,accepted_set_created=False)
    identity=manifest.get('identity',{});supervision=manifest.get('supervision',{})
    events=supervision.get('temporal_evidence',{})
    if any(not bound_evidence(events.get(key,{}),identity,'VERIFIED')for key in ('injection_transition','first_visible_transition','positive_end_transition')):
        return dict(result,status='UNKNOWN_TEMPORAL_EVIDENCE_NO_TARGETS_CREATED')
    protocol=supervision.get('approved_protocol',{})
    if supervision.get('status')!='APPROVED'or not all(protocol.get(k)for k in ('sha256','version','decision_evidence')):
        return dict(result,status='SCIENTIFIC_PROTOCOL_PENDING_NO_TARGETS_CREATED')
    for key in ('injection_transition','first_visible_transition','positive_end_transition'):read_pinned_receipt(events[key])
    start,end=positive_interval(manifest)
    if not 0<=start<end<=count:raise ValueError('POSITIVE_INTERVAL_OUTSIDE_FULL')
    context=supervision.get('realized_window_context');validate_window_context(context)
    if context.get('execution_id')!=identity.get('execution_id')or context.get('full_sha256')!=identity.get('full_sha256'):
        raise ValueError('LABEL_WINDOW_FULL_IDENTITY_CHANGED')
    frames=context['frames'];anchor=boundary['event_transition'];keys=('episode','subtask','control_stage','camera')
    if len(frames)!=count+1 or not 0<=anchor<count:raise ValueError('FULL_FRAME_CONTEXT_REQUIRED')
    reference=tuple(frames[anchor].get(k)for k in keys)
    selected=[frames[anchor]]+frames[start:end+1]
    if any(any(type(f.get(k))not in(str,int)or str(f[k]).strip().lower()in{'','unknown','none'}for k in keys)or f['control_stage']not in context['allowed_stages']for f in selected):
        raise ValueError('POSITIVE_INTERVAL_FRAME_CONTEXT_UNVERIFIED')
    if any(tuple(frames[i].get(k)for k in keys)!=reference for i in range(start,end+1)):
        raise ValueError('POSITIVE_INTERVAL_CROSSES_FRAME_CONTEXT')
    # Validate the temporal grid over the ENTIRE interval, not just sampled windows.
    import math
    for i in range(start,end):
        left,right=frames[i],frames[i+1];dt=right['timestamp']-left['timestamp']
        if (right['source_frame']!=left['source_frame']+1 or not math.isfinite(dt)
            or dt<=0 or abs(dt-context['sample_period'])>context['timestamp_tolerance']):
            raise ValueError('POSITIVE_INTERVAL_CROSSES_SOURCE_CLOCK')
    for i in range(start,end):result['disturbance'][i]=1;result['disturbance_valid'][i]=True
    pi=supervision.get('physical_inconsistency',{})
    if type(pi.get('value'))is bool and bound_evidence(pi,identity,'VERIFIED'):
        read_pinned_receipt(pi)
        for i in range(start,end):result['physical_inconsistency'][i]=int(pi['value']);result['pi_valid'][i]=True
    return dict(result,status='EVIDENCE_TARGETS_BUILT_RELEASE_CHECK_STILL_REQUIRED',positive_transition_range=[start,end])
