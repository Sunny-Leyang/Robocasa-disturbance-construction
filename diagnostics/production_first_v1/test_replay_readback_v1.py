import unittest,json,hashlib
from replay_readback_v1 import verify

def fixture(errors,event=None,claim='FAIL'):
    frames=('\n'.join(json.dumps(dict(frame=i,actual=[float(i),e],source=[float(i),0],l2=e))for i,e in enumerate(errors))+'\n').encode()
    return dict(frame_artifact_sha256=hashlib.sha256(frames).hexdigest(),frames=len(errors),event=event if event is not None else len(errors)-1,source_replay_screen=claim,max_l2=max(errors)),frames

class ContractTests(unittest.TestCase):
    def test_low_event_does_not_hide_prior_failure(self):
        r,f=fixture([0,.1,.01],claim='PASS')
        with self.assertRaisesRegex(AssertionError,'FALSE_PASS'):verify(r,f)
    def test_early_stop_not_complete_prefix(self):
        r,f=fixture([0,.01],event=200,claim='PASS')
        with self.assertRaisesRegex(AssertionError,'FALSE_PASS'):verify(r,f)
    def test_exact_threshold_unchanged(self):
        r,f=fixture([0,.09],claim='PASS');self.assertEqual(verify(r,f)['source_replay_screen'],'PASS')
    def test_actual_crossing(self):
        r,f=fixture([0,.090001],event=200);self.assertEqual(verify(r,f)['first_over_09'],1)
    def test_tampered_frames(self):
        r,f=fixture([0,.1]);r['frame_artifact_sha256']='wrong'
        with self.assertRaisesRegex(AssertionError,'FRAME_HASH'):verify(r,f)
if __name__=='__main__':unittest.main()
