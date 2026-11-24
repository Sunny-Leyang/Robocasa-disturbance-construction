import unittest
import numpy as np
from test_replay_state_restore_v2 import FakeEnv,FakeCtrl
from replay_state_restore_v3 import restore_full_state
class CompositeRestore(unittest.TestCase):
 def test_current_composite_api_is_called_and_physics_retained(self):
  e=FakeEnv();ctrl=FakeCtrl();e.robots=[type('CurrentRobot',(),{'composite_controller':ctrl})()]
  state=np.array([1.5,1,2,3,.1,.2,.3]);applied=restore_full_state(e,{'states':state},[0,0])
  self.assertEqual(ctrl.reset_calls,1);self.assertTrue(applied['controller_sync']);np.testing.assert_array_equal(e.sim.data.qpos,state[1:4]);np.testing.assert_array_equal(e.sim.data.qvel,state[4:])
 def test_empty_actuator_state_is_not_missing_dynamic_act(self):
  e=FakeEnv();e.sim.data.act=np.array([])
  def pre(action,policy_step=False):e.sim.data.ctrl[:]=action
  e._pre_action=pre
  r=restore_full_state(e,{'states':np.array([0,1,2,3,0,0,0])},[0,0]);self.assertTrue(r['ctrl_warm']);self.assertEqual(e.sim.data.act.size,0)
if __name__=='__main__':unittest.main()
