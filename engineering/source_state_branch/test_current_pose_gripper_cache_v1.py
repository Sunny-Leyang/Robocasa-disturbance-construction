import unittest,numpy as np
from current_pose_gripper_cache_v1 import neutral_cache
class NeutralCacheTests(unittest.TestCase):
 def test_asymmetric_observed_pose_roundtrips_without_recentering(self):
  q=np.array([.03217930242947382,-.02290550788368229]);lo=np.array([0.,-.04]);hi=np.array([.04,0.]);a=neutral_cache(q,lo,hi);np.testing.assert_allclose((lo+hi)/2+(hi-lo)/2*a,q,rtol=0,atol=1e-15);self.assertNotAlmostEqual(a.sum(),0.)
 def test_open_and_closed_limits(self):
  np.testing.assert_array_equal(neutral_cache([0,0],[0,-.04],[.04,0]),[-1,1]);np.testing.assert_array_equal(neutral_cache([.04,-.04],[0,-.04],[.04,0]),[1,-1])
 def test_out_of_range_is_not_silently_clipped(self):
  with self.assertRaisesRegex(ValueError,'OUTSIDE'):neutral_cache([.041,-.02],[0,-.04],[.04,0])
 def test_nonfinite_is_rejected(self):
  with self.assertRaises(ValueError):neutral_cache([np.nan,-.02],[0,-.04],[.04,0])
if __name__=='__main__':unittest.main()
