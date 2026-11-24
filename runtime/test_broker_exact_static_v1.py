import copy,hashlib,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
import broker_static_scope_successor_v1 as m
class ExactScopeTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.p=Path(self.tmp.name)/'frozen.json';self.p.write_text('{}');self.sha=hashlib.sha256(self.p.read_bytes()).hexdigest()
  self.spec=dict(family='D1',task='RestockBowls',episode=67,event=647,purpose='TRAIN_FEASIBILITY',phases=[{'phase':'static'}])
  self.old=m.FROZEN_STATIC;m.FROZEN_STATIC={str(self.p.resolve()):dict(spec_sha=self.sha,**{k:self.spec[k]for k in ('family','task','episode','event')})};self.addCleanup(setattr,m,'FROZEN_STATIC',self.old)
  self.prior=m.attach(SimpleNamespace(allowed_static=lambda *a:False))
 def test_exact(self):self.assertTrue(self.prior.allowed_static(self.p,self.spec,self.sha))
 def test_unknown_path(self):self.assertFalse(self.prior.allowed_static(self.p.parent/'other',self.spec,self.sha))
 def test_mutations(self):
  for key,value in [('family','D4'),('task','Other'),('episode',68),('event',648),('purpose','OTHER'),('phases',[{'phase':'full'}])]:
   spec=copy.deepcopy(self.spec);spec[key]=value
   with self.subTest(key=key),self.assertRaisesRegex(ValueError,'EXACT_FROZEN'):self.prior.allowed_static(self.p,spec,self.sha)
 def test_digest(self):
  with self.assertRaises(ValueError):self.prior.allowed_static(self.p,self.spec,'0'*64)
 def test_changed_file(self):
  self.p.write_text('{"changed":true}')
  with self.assertRaises(ValueError):self.prior.allowed_static(self.p,self.spec,self.sha)
if __name__=='__main__':unittest.main()
