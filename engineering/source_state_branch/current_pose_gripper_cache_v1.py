"""New observable-pose controller initialization; never claims recorded controller history."""
import numpy as np
VERSION='rpcl-current-pose-gripper-neutral-cache/1'
def neutral_cache(qpos,actuator_min,actuator_max):
 q=np.asarray(qpos,dtype=float);lo=np.asarray(actuator_min,dtype=float);hi=np.asarray(actuator_max,dtype=float)
 if q.shape!=lo.shape or lo.shape!=hi.shape or q.shape!=(2,)or not np.isfinite(np.r_[q,lo,hi]).all()or np.any(hi<=lo):raise ValueError('UNSUPPORTED_GRIPPER_POSITION_MAPPING')
 value=(q-(lo+hi)/2)/((hi-lo)/2)
 if np.any(value < -1)or np.any(value > 1):raise ValueError('OBSERVED_POSE_OUTSIDE_NEUTRAL_COMMAND_RANGE')
 if not np.allclose((lo+hi)/2+(hi-lo)/2*value,q,rtol=0,atol=1e-12):raise ValueError('NEUTRAL_COMMAND_INVERSE_MISMATCH')
 return value

def initialize(env):
 before=env.sim.get_state().flatten().copy();records=[]
 for robot in env.robots:
  for side,grip in robot.gripper.items():
   c=robot.composite_controller.part_controllers[side+'_gripper'];c.update(force=True)
   if type(grip).__name__!='PandaGripper'or type(c).__name__!='SimpleGripController'or not c.use_action_scaling:raise ValueError('GRIPPER_CACHE_METHOD_NOT_VALIDATED_FOR_THIS_CONTROLLER')
   for key,expected in [('input_min',-np.ones(2)),('output_min',-np.ones(2)),('input_max',np.ones(2)),('output_max',np.ones(2))]:
    if not np.array_equal(getattr(c,key),expected):raise ValueError('NONIDENTITY_NORMALIZED_GRIPPER_ACTION_MAPPING')
   old=np.asarray(grip.current_action).copy();new=neutral_cache(c.joint_pos,c.actuator_min,c.actuator_max);grip.current_action=new.copy()
   records.append(dict(side=side,old_cache=old.tolist(),new_cache=new.tolist(),physical_qpos=np.asarray(c.joint_pos).tolist(),neutral_actuator_command=(.5*(np.asarray(c.actuator_min)+c.actuator_max)+.5*(np.asarray(c.actuator_max)-c.actuator_min)*new).tolist(),provenance='NEW_CURRENT_PHYSICAL_POSE_NEUTRAL_GOAL_NOT_RECORDED_COLLECTION_HISTORY'))
 if not np.array_equal(env.sim.get_state().flatten(),before):raise ValueError('GRIPPER_CACHE_INITIALIZATION_CHANGED_PHYSICAL_STATE_OR_TIME')
 return dict(version=VERSION,controller_history_restored=False,physical_state_unchanged=True,time_advance=0.,grippers=records)
