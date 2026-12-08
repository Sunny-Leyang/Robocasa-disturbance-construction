"""Translate the movable receptacle identified near the demonstrated release point."""
from . import SpanRejected, horizontal_translations


def propose(env, cfgs, objects, carried, destination, release, event, start, end, directions):
    import numpy as np

    receivers = []
    for obj, cfg in cfgs.items():
        groups = cfg.get('info', {}).get('groups_containing_sampled_obj', [])
        if obj == carried or obj not in objects or 'receptacle' not in groups:
            continue
        position = env.sim.data.body_xpos[env.obj_body_id[obj]]
        distance = float(np.linalg.norm(position[:2] - destination[:2]))
        if distance < .20:
            receivers.append((distance, obj))
    receivers.sort()
    if not receivers or (len(receivers) > 1 and receivers[1][0] - receivers[0][0] < .025):
        raise SpanRejected('AMBIGUOUS_OR_MISSING_MOVABLE_RECIPIENT')
    event = min(event, release - 8)
    if event < start + 8 or event + 16 >= end:
        return None
    return horizontal_translations(event, receivers[0][1], directions)
