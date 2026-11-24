"""Exact recorded kinematic state restore; does not reconstruct missing control history."""
import json
import numpy as np

def restore_event(env, episode, event, reset_to):
    states=np.asarray(episode['states'])
    if type(event)is not int or not 0<=event<len(states):raise ValueError('EVENT_OUT_OF_RANGE')
    ref=states[event]
    if ref.ndim!=1 or not np.isfinite(ref).all():raise ValueError('INVALID_RECORDED_STATE')
    expected=1+int(env.sim.model.nq)+int(env.sim.model.nv)
    if len(ref)!=expected:raise ValueError('UNSUPPORTED_STATE_LAYOUT')
    reset_to(env,dict(states=ref.copy(),model=episode['model_xml'],ep_meta=json.dumps(episode['episode_meta'])))
    actual=env.sim.get_state().flatten().copy()
    if not np.array_equal(actual,ref):raise ValueError('RESTORE_MISMATCH')
    env.sim.forward()
    if not np.array_equal(env.sim.get_state().flatten(),ref):raise ValueError('FORWARD_CHANGED_RECORDED_STATE')
    return dict(event=event,restored_fields=['time','qpos','qvel'],initial_l2=0.,time_advanced=0.,controller_history_restored=False,continuity_established=False)
