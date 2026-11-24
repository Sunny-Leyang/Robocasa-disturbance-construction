"""Real CPU HDF5 export readback; simulator is a named synthetic fixture."""
import hashlib,tempfile,unittest
from pathlib import Path
import h5py
from test_native256_media_integration import fixture
from disturbance_training_manifest_v3 import verify_full_media
class ActualMediaExport(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'synthetic_only.hdf5';fixture(self.path,'D1');self.release=dict(boundaries=dict(transition_count=18))
 def entry(self):return dict(full_path=str(self.path),full_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest())
 def test_exact_actual_native_and_canonical_pixels_read(self):
  r=verify_full_media(self.entry(),self.release);self.assertTrue(r['exact_canonical_pixels_checked']);self.assertEqual(r['frames'],19)
 def test_changed_full_sha_rejected(self):
  e=self.entry();e['full_sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'ACTUAL_FULL_SHA_CHANGED'):verify_full_media(e,self.release)
 def test_wrong_pixels_fail_even_with_fresh_matching_file_sha(self):
  with h5py.File(self.path,'r+')as h:h['rgb'][0,0,0,0]=1
  with self.assertRaises(ValueError):verify_full_media(self.entry(),self.release)
 def test_legacy_wide_only_cannot_pass(self):
  with h5py.File(self.path,'r+')as h:del h['rgb_native256']
  with self.assertRaises(ValueError):verify_full_media(self.entry(),self.release)
 def test_frame_geometry_metadata_count_must_match_actual_full(self):
  with self.assertRaisesRegex(ValueError,'ACTUAL_NATIVE_MEDIA_FULL_BINDING'):verify_full_media(self.entry(),dict(boundaries=dict(transition_count=69)))
if __name__=='__main__':unittest.main()
