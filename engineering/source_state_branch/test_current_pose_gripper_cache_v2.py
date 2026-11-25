import unittest,numpy as np
from current_pose_gripper_cache_v2 import neutral_cache
class LegalCommandTests(unittest.TestCase):
 def test_observed_source_pose_is_never_modified(self):
  q=np.array([.040010735605757144,-.03958583262808673]);copy=q.copy();a=neutral_cache(q,[0,-.04],[.04,0]);np.testing.assert_array_equal(q,copy);np.testing.assert_allclose(np.array([.02,-.02])+.02*a,[.04,q[1]],rtol=0,atol=1e-15)
 def test_supported_in_range_mapping_is_unchanged(self):
  from current_pose_gripper_cache_v1 import neutral_cache as v1
  q=[.03217930242947382,-.02290550788368229];np.testing.assert_array_equal(neutral_cache(q,[0,-.04],[.04,0]),v1(q,[0,-.04],[.04,0]))
 def test_nonfinite_or_unsupported_layout_still_rejected(self):
  with self.assertRaises(ValueError):neutral_cache([np.nan,-.02],[0,-.04],[.04,0])
  with self.assertRaises(ValueError):neutral_cache([.02],[0],[.04])
if __name__=='__main__':unittest.main()
