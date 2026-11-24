import unittest
from types import SimpleNamespace
import numpy as np
from collection_start_replay_v1 import CollectionStartReplay
class CollectionStartTests(unittest.TestCase):
 def make(self,times=(.5,.6,.65),enabled=True):
  e=SimpleNamespace(model_timestep=.002,control_timestep=.05,sim=SimpleNamespace(data=SimpleNamespace(time=.5)));calls=[]
  def step(env,action,count,dt):
   start=env.sim.data.time;calls.append((np.array(action).copy(),count));env.sim.data.time+=count*dt
   return None,dict(native_substeps=count,target_updates=1,start_sim_time=start,end_sim_time=env.sim.data.time)
  return CollectionStartReplay(e,times,step,collection_zero_step=enabled),calls
 def test_known_collection_step_then_unchanged_recorded_action(self):
  c,calls=self.make();action=np.array([.2,-1.]);_,a=c.step(0,action)
  np.testing.assert_array_equal(calls[0][0],[0,0]);np.testing.assert_array_equal(calls[1][0],action);np.testing.assert_array_equal(action,[.2,-1.]);self.assertEqual([x[1]for x in calls],[25,25]);self.assertEqual((a['native_substeps'],a['recorded_action_updates'],a['initialization_updates']),(50,1,1))
 def test_initialization_occurs_once(self):
  c,calls=self.make();c.step(0,[1,1]);_,a=c.step(1,[2,2]);self.assertEqual(len(calls),3);self.assertEqual(a['initialization_updates'],0)
 def test_legacy_mode_retains_original_execution(self):
  c,calls=self.make(enabled=False);c.step(0,[1]);self.assertEqual(len(calls),1);self.assertEqual(calls[0][1],50)
 def test_wrong_source_gap_rejected(self):
  with self.assertRaisesRegex(ValueError,'DOES_NOT_CONTAIN'):self.make(times=(.5,.55,.6))
 def test_duplicate_or_skipped_frame_rejected(self):
  c,_=self.make();c.step(0,[1])
  with self.assertRaisesRegex(ValueError,'SEQUENCE'):c.step(0,[1])
 def test_clock_mismatch_is_not_repaired(self):
  c,_=self.make();c.env.sim.data.time+=.001
  with self.assertRaisesRegex(ValueError,'SOURCE_CLOCK'):c.step(0,[1])
 def test_wrong_native_policy_updates_reject_and_require_restart(self):
  c,_=self.make();c.step_interval=lambda *args:(None,dict(native_substeps=25,target_updates=2))
  with self.assertRaisesRegex(ValueError,'NATIVE_ACTION'):c.step(0,[1])
  with self.assertRaisesRegex(ValueError,'RESTART_REQUIRED'):c.step(0,[1])
if __name__=='__main__':unittest.main()
