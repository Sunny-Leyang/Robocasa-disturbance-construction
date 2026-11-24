import unittest,copy
from recovery_identity_v1 import recover_identity,fingerprint
class IdentityRecoveryTests(unittest.TestCase):
 def setUp(self):
  self.c=dict(id='a'*64,parent=None,family='D4',task='RestockPantry',episode=0,event=147);self.job=dict(family='D4',episode=0,event=147);self.pin=dict(task='RestockPantry',files={'states':'b'*64});self.cfg=dict(parent_source_id='c'*64,event=147);self.fn=lambda j,p:copy.deepcopy(self.cfg);self.r=dict(status='INDEPENDENT_READBACK_PASS',parent_source_id='c'*64,configuration_sha256=fingerprint(self.cfg),source_pin=copy.deepcopy(self.pin),scope='VAL_PROBE',full_sha256='d'*64);self.history=[dict(path='fixture-readback.json',sha256='e'*64,record=self.r)]
 def test_null_legacy_parent_recovered_and_prior_val_full_blocks_new_credit(self):
  before=copy.deepcopy(self.c);r=recover_identity(self.c,self.job,self.pin,self.fn,self.history);self.assertEqual(self.c,before);self.assertEqual(r['canonical_parent'],'c'*64);self.assertEqual(r['novelty'],'KNOWN_PRIOR_FULL_CONFIGURATION');self.assertFalse(r['new_production_eligible']);self.assertEqual(r['quota_increment'],0)
 def test_conflicting_existing_parent_is_not_overwritten(self):
  self.c['parent']='f'*64
  with self.assertRaisesRegex(ValueError,'PARENT_CONFLICT'):recover_identity(self.c,self.job,self.pin,self.fn,self.history)
 def test_source_file_conflict_never_establishes_unique_new_sample(self):
  self.r['source_pin']['files']={'states':'f'*64};r=recover_identity(self.c,self.job,self.pin,self.fn,self.history);self.assertEqual(r['novelty'],'UNKNOWN_REQUIRES_GLOBAL_DEDUP');self.assertFalse(r['new_production_eligible'])
 def test_no_history_does_not_grant_admission(self):
  r=recover_identity(self.c,self.job,self.pin,self.fn,[]);self.assertFalse(r['new_production_eligible']);self.assertEqual(r['novelty'],'UNKNOWN_REQUIRES_GLOBAL_DEDUP')
if __name__=='__main__':unittest.main()
