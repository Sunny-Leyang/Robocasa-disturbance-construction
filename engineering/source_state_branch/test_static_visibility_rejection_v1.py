import unittest,copy
from static_visibility_rejection_v1 import measured_d4_visibility_rejection as rejected
class MeasuredStaticRejectionTests(unittest.TestCase):
 def fixture(self):return dict(family='D4',task='ReturnWashingSupplies',status='FAILED_STATIC_GATE',static_safety_pass=False,visibility_screen_pass=False,simulation_integrated=False,native_state_unchanged=True,action_target_updates=0,integrated_substeps=0,visibility_scope='one unchanged original static >=64px and >=16px edge gate',visibility_before=dict(visible_pixels=7415,edge_margin_px=0),visibility_after=dict(visible_pixels=16985,edge_margin_px=0))
 def test_measured_failed_original_edge_gate_remains_rejected(self):self.assertTrue(rejected(self.fixture()))
 def test_passing_measures_cannot_be_reclassified_as_failure(self):
  v=self.fixture();v['visibility_before']['edge_margin_px']=v['visibility_after']['edge_margin_px']=16;self.assertFalse(rejected(v))
 def test_missing_or_nonfinite_evidence_does_not_open_circuit(self):
  for field in ['native_state_unchanged','visibility_after']:
   v=self.fixture();del v[field];self.assertFalse(rejected(v))
  v=self.fixture();v['visibility_before']['edge_margin_px']=float('nan');self.assertFalse(rejected(v))
 def test_other_families_and_integrated_states_not_generalized(self):
  for field,value in [('family','D3'),('task','CandleCleanup'),('simulation_integrated',True),('action_target_updates',1)]:
   v=self.fixture();v[field]=value;self.assertFalse(rejected(v))
if __name__=='__main__':unittest.main()
