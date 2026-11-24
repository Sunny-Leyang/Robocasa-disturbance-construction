"""Requires real HPC artifacts; absence is an error, never a skipped PASS."""
import json,unittest
from pathlib import Path
P=Path(__file__).resolve().parent
class RealSourceRegression(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.r=json.loads((P/'REAL_SOURCE_READBACK.v1.json').read_text())
 def test_complete_exact_event_comparisons(self):
  self.assertEqual(set(self.r),{'baseline','repaired','no_ctrl_warm','no_warmstart','no_ctrl_sync','composite_repaired'})
  for mode,r in self.r.items():
   with self.subTest(mode=mode):self.assertEqual(r['frames'],695);self.assertEqual(r['independent_readback'],'PASS');self.assertEqual(r['source_clock'],'PASS')
 def test_original_gate_and_no_diagnostic_prefix_promotion(self):
  for mode,r in self.r.items():
   with self.subTest(mode=mode):
    self.assertEqual(r['replay_fidelity'],'PASS'if r['max_error']<=.09 else'FAIL');self.assertEqual(r['production_prefix_status'],'NOT_RUN');self.assertTrue(r['diagnostic_only'])
if __name__=='__main__':unittest.main()
