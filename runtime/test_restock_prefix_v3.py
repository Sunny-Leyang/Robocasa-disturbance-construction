import hashlib,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import restock_prefix_role_v3 as role
class PrefixScope(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name);self.train=root/'train';self.val=root/'val';self.train.write_text('RestockBowls\n');self.val.write_text('OtherVal\n');self.sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();self.scope=dict(verification_train_path=str(self.train),verification_val_path=str(self.val),verification_train_sha256=self.sha(self.train),verification_val_sha256=self.sha(self.val),disturbance_assignment={},heldout_test_candidates=[])
 def check(self):
  with patch.object(role,'current_q9',return_value=SimpleNamespace(identity=lambda row:('D1','RestockBowls','TRAIN'))):role.verify_current_scope(self.scope,self.sha)
 def test_current_q9_fills_missing_old_roster_only(self):self.check()
 def test_explicit_conflict_and_val_and_heldout_rejected(self):
  for kind in ('assignment','val','heldout','sha'):
   self.setUp()
   if kind=='assignment':self.scope['disturbance_assignment']['RestockBowls']='disturbance_pretrain_val'
   if kind=='val':self.val.write_text('RestockBowls\n');self.scope['verification_val_sha256']=self.sha(self.val)
   if kind=='heldout':self.scope['heldout_test_candidates']=['RestockBowls']
   if kind=='sha':self.train.write_text('Changed\n')
   with self.subTest(kind=kind),self.assertRaises(ValueError):self.check()
 def test_current_owner_conflict_rejected(self):
  with patch.object(role,'current_q9',return_value=SimpleNamespace(identity=lambda row:('D4','RestockBowls','TRAIN'))),self.assertRaises(ValueError):role.verify_current_scope(self.scope,self.sha)
 def test_runtime_mutation_must_be_verified_obj1(self):
  with self.assertRaises(ValueError):role.patch_runtime_role(lambda *a:None,None,None,dict(task='RestockBowls',target='obj1'))
if __name__=='__main__':unittest.main()
