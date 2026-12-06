"""Explicit collection zero-step lifecycle; never grants Source/Full admission.

Opt-in only. Preserves recorded actions, source clocks, and native step counts.
No state restore, goal inference, or mid-trajectory synchronization occurs here.
"""
import math
import numpy as np

class CollectionStartReplay:
    def __init__(self, env, source_times, step_interval, *, collection_zero_step=False):
        self.env=env; self.times=np.asarray(source_times,dtype=float); self.step_interval=step_interval
        self.dt=float(env.model_timestep)
        if not math.isfinite(self.dt) or self.dt<=0 or not math.isfinite(env.control_timestep) or env.control_timestep<=0:
            raise ValueError('INVALID_NATIVE_TIMESTEP')
        if type(collection_zero_step)is not bool:raise ValueError('EXPLICIT_BOOLEAN_MODE_REQUIRED')
        self.regular=round(env.control_timestep/self.dt)
        if self.times.ndim!=1 or len(self.times)<2 or not np.isfinite(self.times).all():
            raise ValueError('INVALID_SOURCE_CLOCKS')
        self.counts=[]
        for a,b in zip(self.times,self.times[1:]):
            n=round((b-a)/self.dt)
            if n<1 or abs((b-a)-n*self.dt)>32*max(math.ulp(float(a)),math.ulp(float(b)),math.ulp(self.dt)):
                raise ValueError('INVALID_NATIVE_SOURCE_INTERVAL')
            self.counts.append(n)
        self.enabled=bool(collection_zero_step)
        if self.enabled and self.counts[0]!=2*self.regular:
            raise ValueError('SOURCE_FIRST_INTERVAL_DOES_NOT_CONTAIN_COLLECTION_STEP')
        self.next_frame=0; self.failed=False
        self._clock(self.times[0])

    def _clock(self,expected):
        if abs(float(self.env.sim.data.time)-expected)>1e-9:
            raise ValueError('SOURCE_CLOCK_MISMATCH')

    def _phase(self,action,count):
        result,audit=self.step_interval(self.env,action,count,self.dt)
        if audit['native_substeps']!=count or audit['target_updates']!=1:
            raise ValueError('NATIVE_ACTION_UPDATE_MISMATCH')
        return result,audit

    def step(self,frame,recorded_action):
        if self.failed:raise ValueError('INCOMPLETE_EXECUTION_RESTART_REQUIRED')
        if frame!=self.next_frame or not 0<=frame<len(self.counts):
            raise ValueError('SOURCE_FRAME_SEQUENCE_MISMATCH')
        self._clock(self.times[frame]); action=np.array(recorded_action,copy=True)
        if action.ndim!=1 or not np.isfinite(action).all():raise ValueError('INVALID_RECORDED_ACTION')
        count=self.counts[frame]; initialization=None
        try:
            if frame==0 and self.enabled:
                _,initialization=self._phase(np.zeros_like(action),self.regular)
                count-=self.regular
            result,recorded=self._phase(action,count)
            self._clock(self.times[frame+1])
        except Exception:
            self.failed=True
            raise
        self.next_frame+=1
        return result,dict(source_frame=frame,native_substeps=self.counts[frame],
            recorded_action_updates=1,initialization_updates=int(initialization is not None),
            initialization=initialization,recorded_action=recorded,
            start_sim_time=float(self.times[frame]),end_sim_time=float(self.times[frame+1]))
