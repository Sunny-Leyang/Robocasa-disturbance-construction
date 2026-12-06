"""Validate the user's 800-injection target without reclassifying old data.

This is a configuration preflight, not a simulator, scheduler replacement,
source-membership proof or allocation of samples among Tasks.
"""
from collections import Counter


def validate_targets(config):
    def need(value, reason):
        if not value: raise ValueError(reason)
    need(config.get('total') == 800, 'TOTAL_MUST_BE_800')
    need(config.get('per_family') == dict.fromkeys(('D1','D2','D3','D4'),200),
         'EACH_FAMILY_MUST_BE_200')
    need(config.get('measure') == 'successfully_injected_trajectories',
         'INJECTION_IS_NOT_ENGINEERING_FULL')
    rows=config.get('task_assignments',[])
    need(len(rows)==24, 'EXACTLY_24_TASK_ASSIGNMENTS')
    need(len({r['task'] for r in rows})==24, 'TASKS_MUST_BE_GLOBALLY_UNIQUE')
    need(Counter((r['family'],r['split']) for r in rows)
         == Counter({(f,s):n for f in ('D1','D2','D3','D4') for s,n in [('TRAIN',5),('VAL',1)]}),
         'EACH_FAMILY_REQUIRES_FIVE_TRAIN_ONE_VAL')
    need(any(r['task']=='StackBowlsCabinet' and r['family']=='D4' for r in rows),
         'STACKBOWLSCABINET_D4_ONLY')
    need(config.get('gpu_workers')==1, 'SINGLE_GPU_WORKER_ONLY')
    need(config.get('missing_first_full_priority') is True, 'FIRST_FULL_PRIORITY_REQUIRED')
    return {'status':'TARGET_CONFIG_PASS_NOT_DEPLOYMENT', 'total':800,
            'task_count':24,'counts_reclassified':False,'gpu_started':False}
