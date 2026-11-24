import json,tempfile,unittest
from pathlib import Path
from restock_full_prefix_binding_v1 import prefix_binding,sha
class FullPrefixProof(unittest.TestCase):
 def fixture(self,base):
  case=Path(base);spec=dict(family='D1',task='RestockBowls',purpose='TRAIN_FEASIBILITY',episode=25,event=694);p=case/'PREFIX_PROBE_SPEC.json';p.write_text(json.dumps(spec));raw=case/'continuous_prefix/prefix_v5/prefix_receipt.json';raw.parent.mkdir(parents=True);raw.write_text(json.dumps({'result':dict(status='PREFIX_VALIDATED',event_transition=694,injection_executed=False,frames=695,source_state_l2=.01)}));proof=case/'PREFIX_RESULT.json';proof.write_text(json.dumps(dict(evidence=str(raw),evidence_sha256=sha(raw),source_state_l2=.01)));r=dict(spec,status='PREFIX_PASS',phase_started=True,spec_sha256=sha(p),gpu_binding={'host_index':0},spec=str(p),attempts=[dict(returncode=0,stop_reason=None,receipt=dict(actual='PREFIX_VALIDATED',path=str(proof),sha256=sha(proof)))]);return case,r,raw
 def check(self,mutate,reason=None):
  with tempfile.TemporaryDirectory()as b:
   c,r,raw=self.fixture(b);mutate(c,r,raw);p=c/'lease.json';p.write_text(json.dumps(r))
   if reason:
    with self.assertRaisesRegex(ValueError,reason):prefix_binding(c,p)
   else:self.assertEqual(prefix_binding(c,p)['event'],694)
 def test_complete_synthetic_proof(self):self.check(lambda *args:None)
 def test_stopped_prefix_cannot_promote(self):self.check(lambda c,r,p:r.update(status='PREFIX_STOPPED'),'REQUIRES_PASSING_PREFIX')
 def test_no_actual_phase_cannot_promote(self):self.check(lambda c,r,p:r.update(phase_started=False),'REQUIRES_PASSING_PREFIX')
 def test_wrong_event_cannot_promote(self):self.check(lambda c,r,p:r.update(event=712),'REQUIRES_PASSING_PREFIX')
 def test_drift_fails_even_if_all_hashes_rebound(self):
  def change(c,r,p):
   raw=json.loads(p.read_text());raw['result']['source_state_l2']=2.028363;p.write_text(json.dumps(raw));proof=c/'PREFIX_RESULT.json';v=json.loads(proof.read_text());v.update(evidence_sha256=sha(p),source_state_l2=2.028363);proof.write_text(json.dumps(v));r['attempts'][0]['receipt']['sha256']=sha(proof)
  self.check(change,'RAW_PREFIX_CHANGED')
if __name__=='__main__':unittest.main()
