"""Experimental API correction only; missing source controller history remains UNKNOWN.
No claim that inferred initial ctrl/act/goals equal the original source.
"""
import numpy as np


def restore_full_state(env, initial_state, first_action=None):
    """Restore flattened state, then reconstruct act/ctrl/controller state.

    Steps (each independently ablatable via env var RPCL_RESTORE_ABLATE):
      1. set_state_from_flattened(states[0])  (official path, unchanged)
      2. sim.forward() to recompute derived quantities (xpos, qacc warmstart seed)
      3. Copy qacc into qacc_warmstart when present (MuJoCo warm-start hint)
      4. Run ONE controller pre-action with the recorded first action WITHOUT
         stepping physics, so data.ctrl / actuator act match the controller's
         own mapping of the restored state; then restore qpos/qvel/time again
         so physics state is bit-identical to the recorded frame 0.
      5. Sync each robot controller's goal to the restored EEF state where the
         controller exposes reset/reset_goal APIs.
    Returns dict of what was applied (for evidence logging).
    """
    import os
    ablate = set(os.environ.get("RPCL_RESTORE_ABLATE", "").split(",")) - {""}
    applied = {}
    sim = env.sim
    states0 = np.asarray(initial_state["states"], dtype=np.float64)
    sim.set_state_from_flattened(states0)
    sim.forward()
    applied["flattened_restore"] = True

    data = sim.data
    if "no_warmstart" not in ablate and hasattr(data, "qacc_warmstart") and hasattr(data, "qacc"):
        data.qacc_warmstart[:] = data.qacc[:]
        applied["qacc_warmstart"] = True

    # Controller goal sync: robosuite controllers track goal_pos/goal_ori etc.
    if "no_ctrl_sync" not in ablate:
        synced = []
        for robot in getattr(env, "robots", []):
            ctrl = getattr(robot, "composite_controller", None)
            if ctrl is None:
                ctrl = getattr(robot, "controller", None)
            if ctrl is None:
                continue
            for name in ("reset", "reset_goal"):
                fn = getattr(ctrl, name, None)
                if callable(fn):
                    try:
                        fn()
                        synced.append(f"{type(robot).__name__}:{type(ctrl).__name__}:{name}")
                        break
                    except Exception:
                        pass
        applied["controller_sync"] = synced

    if first_action is not None and "no_ctrl_warm" not in ablate:
        # One controller update to populate ctrl/act from recorded action,
        # without advancing physics; then re-assert recorded physics state.
        try:
            env._pre_action(np.asarray(first_action, dtype=np.float64), policy_step=True)
            ctrl_snapshot = np.array(data.ctrl[:]) if hasattr(data, "ctrl") else None
            act_snapshot = np.array(data.act[:]) if hasattr(data, "act") else None
            sim.set_state_from_flattened(states0)
            sim.forward()
            if ctrl_snapshot is not None:
                data.ctrl[:] = ctrl_snapshot
            if act_snapshot is not None and act_snapshot.size:
                data.act[:] = act_snapshot
            if applied.get("qacc_warmstart") and hasattr(data, "qacc"):
                data.qacc_warmstart[:] = data.qacc[:]
            applied["ctrl_warm"] = True
        except Exception as exc:  # keep official behaviour if API differs
            applied["ctrl_warm_error"] = repr(exc)
    return applied
