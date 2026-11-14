"""Validated native-source cadence and one controller update per recorded action."""
import hashlib
import math

import numpy as np

MODE = 'official_native_intervals_v1'


def cadence_plan(native_times, timestep):
    times = np.asarray(native_times, dtype=np.float64)
    if (times.ndim != 1 or len(times) < 2 or not np.isfinite(times).all()
            or not math.isfinite(timestep) or timestep <= 0):
        raise ValueError('INVALID_SOURCE_CADENCE')
    counts = []
    for start, end in zip(times, times[1:]):
        interval = float(end-start)
        if interval <= 0:
            raise ValueError('NONPOSITIVE_SOURCE_INTERVAL')
        count = round(interval/timestep)
        # Serialization/subtraction error only. Reject off-lattice intervals.
        tolerance = 32*max(math.ulp(float(start)), math.ulp(float(end)), math.ulp(timestep))
        if count < 1 or abs(interval-count*timestep) > tolerance:
            raise ValueError('NONINTEGRAL_SOURCE_INTERVAL')
        counts.append(count)
    digest = hashlib.sha256(np.asarray(counts, dtype='<i8').tobytes()).hexdigest()
    return dict(mode=MODE, native_timestep=timestep, interval_substeps=counts,
                interval_substeps_sha256=digest, total_native_substeps=sum(counts),
                action_updates=len(counts), initial_native_time=float(times[0]))


def step_native_interval(env, action, count, timestep):
    if (type(count) is not int or count < 1 or
            not math.isclose(env.model_timestep, timestep, rel_tol=0, abs_tol=1e-15) or
            not math.isclose(float(env.sim.model.opt.timestep), timestep, rel_tol=0, abs_tol=1e-15)):
        raise ValueError('NATIVE_TIMESTEP_MISMATCH')
    before = float(env.sim.data.time)
    control_timestep = env.control_timestep
    pre_action = env._pre_action
    calls = [0, 0]

    def counted_pre_action(command, policy_step=False):
        calls[0] += 1
        calls[1] += int(policy_step)
        return pre_action(command, policy_step)

    try:
        env.control_timestep = count*timestep
        if int(env.control_timestep/env.model_timestep) != count:
            raise ValueError('CONTROL_INTERVAL_SUBSTEP_MISMATCH')
        env._pre_action = counted_pre_action
        result = env.step(action)
    finally:
        env._pre_action = pre_action
        env.control_timestep = control_timestep
    after = float(env.sim.data.time)
    if calls != [count, 1] or abs((after-before)-count*timestep) > 1e-9:
        raise ValueError('NATIVE_ACTION_UPDATE_OR_CLOCK_MISMATCH')
    return result, dict(native_substeps=calls[0], target_updates=calls[1],
                        start_sim_time=before, end_sim_time=after)


def validate_cadence_evidence(plan, journal, rgb_times):
    clocks = [r['clock_mapping'] for r in journal if 'clock_mapping' in r]
    steps = [r['cadence_step'] for r in journal if 'cadence_step' in r]
    count = len(rgb_times)
    if len(clocks) != count or len(steps) != count-1:
        raise ValueError('CADENCE_EVIDENCE_COUNT')
    cumulative = plan['initial_native_time']
    for i, clock in enumerate(clocks):
        if (clock['frame'] != i or clock['parquet_rgb_time'] != float(rgb_times[i])
                or abs(clock['sim_time']-clock['source_native_time']) > 1e-9
                or abs(clock['sim_time']-cumulative) > 1e-9):
            raise ValueError('CADENCE_CLOCK_MAPPING')
        if i < len(steps):
            step = steps[i]
            expected = plan['interval_substeps'][i]
            if (step['frame'] != i or step['target_updates'] != 1 or step['native_substeps'] != expected
                    or abs(step['start_sim_time']-clock['sim_time']) > 1e-9
                    or abs(step['end_sim_time']-step['start_sim_time']-expected*plan['native_timestep']) > 1e-9):
                raise ValueError('CADENCE_STEP_EVIDENCE')
            cumulative += expected*plan['native_timestep']
