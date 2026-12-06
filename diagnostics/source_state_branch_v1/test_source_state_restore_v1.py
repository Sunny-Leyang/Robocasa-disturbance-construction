import unittest
from types import SimpleNamespace
import numpy as np
from source_state_restore_v1 import restore_event
class RestoreTests(unittest.TestCase):
 def make(self,mutate=False):
  x=np.zeros(4);sim=SimpleNamespace(model=SimpleNamespace(nq=2,nv=1),get_state=lambda:SimpleNamespace(flatten=lambda:x.copy()))
  sim.forward=lambda:x.__setitem__(0,x[0]+int(mutate))
  env=SimpleNamespace(sim=sim)
  calls=[]
  def reset(e,s):calls.append(s);x[:]=s['states']
  ep=dict(states=np.array([[0,1,2,3],[5,4,3,2.]]),model_xml='<mujoco/>',episode_meta={})
  return env,ep,reset,calls
 def test_event_direct_no_prefix(self):
  e,p,r,c=self.make();q=restore_event(e,p,1,r);self.assertEqual(len(c),1);np.testing.assert_array_equal(c[0]['states'],p['states'][1]);self.assertFalse(q['continuity_established']);self.assertFalse(q['controller_history_restored'])
 def test_time_advance_rejected(self):
  e,p,r,c=self.make(True)
  with self.assertRaisesRegex(ValueError,'FORWARD_CHANGED'):restore_event(e,p,1,r)
 def test_invalid_event(self):
  e,p,r,c=self.make()
  with self.assertRaisesRegex(ValueError,'EVENT_OUT'):restore_event(e,p,2,r)
 def test_unrecognized_layout(self):
  e,p,r,c=self.make();p['states']=np.zeros((2,5))
  with self.assertRaisesRegex(ValueError,'STATE_LAYOUT'):restore_event(e,p,1,r)
if __name__=='__main__':unittest.main()
