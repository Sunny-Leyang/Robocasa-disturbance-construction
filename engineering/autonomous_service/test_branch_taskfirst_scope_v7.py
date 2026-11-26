import unittest,sys,types
import branch_taskfirst_scope_v7 as scope
class ScopeTests(unittest.TestCase):
 def setUp(self):
  self.previous=sys.modules.get('orchestrator')
  sys.modules['orchestrator']=types.SimpleNamespace(pinned=lambda x:x,load=lambda *a:types.SimpleNamespace(attach_resident=lambda r,c:r))
  def original(rows,owners,approved,counts):return next((r for r in rows if r.get('eligible',True)and counts[(r['family'],r['task'])]<100),None),{}
  self.r=types.SimpleNamespace(controlled_train=types.SimpleNamespace(select_one=original));self.config={'first_full_delegate':{},'recovery_quality_gates':[],'branch_required_static_predecessors':{'needed':'pin'}};scope.attach_resident(self.r,self.config)
  self.owners={'new':('D1','TRAIN'),'old':('D2','TRAIN'),'val':('D2','VAL')};self.counts={('D1','new'):0,('D2','old'):2}
 def tearDown(self):
  if self.previous is None:sys.modules.pop('orchestrator',None)
  else:sys.modules['orchestrator']=self.previous
 def row(self,i,t,f='D2',stage='full',sha='pin',**kw):return dict(id=i,task=t,family=f,stage=stage,spec_sha=sha,origin='external',**kw)
 def choose(self,rows,counts=None):return self.r.controlled_train.select_one(rows,self.owners,set(self.owners),counts or self.counts)[0]
 def test_missing_task_priority(self):
  old=self.row('old','old');new=self.row('needed','new','D1','static');self.assertEqual(self.choose([old,new]),new)
 def test_qualified_full_fallback_when_missing_has_no_candidate(self):
  old=self.row('old','old');self.assertEqual(self.choose([old]),old)
 def test_ineligible_missing_does_not_starve_other_valid_full(self):
  old=self.row('old','old');new=self.row('needed','new','D1','static',eligible=False);self.assertEqual(self.choose([old,new]),old)
 def test_changed_pin_and_val_cannot_enter_train(self):self.assertIsNone(self.choose([self.row('v','val'),self.row('needed','new','D1','static',sha='bad')]))
 def test_original_saturation_enforced(self):self.assertIsNone(self.choose([self.row('old','old')],{('D1','new'):0,('D2','old'):100}))
 def test_exact_static_refill_for_covered_task_when_missing_unavailable(self):
  r=self.row('needed','old','D2','static');self.assertEqual(self.choose([r]),r)
 def test_qualified_original_core_route_is_opt_in(self):
  r=self.row('core','old');r.update(origin='core',core_candidate_id='native-qualified')
  self.assertIsNone(self.choose([r]));self.config['autonomy']={'allow_original_core_routes':True};self.assertEqual(self.choose([r]),r)
 def test_missing_original_core_route_precedes_covered_branch(self):
  self.config['autonomy']={'allow_original_core_routes':True};r=self.row('core','new','D1');r.update(origin='core',core_candidate_id='native-qualified');self.assertEqual(self.choose([self.row('old','old'),r]),r)
 def test_unbound_core_row_is_not_a_recipe_authorization(self):
  self.config['autonomy']={'allow_original_core_routes':True};r=self.row('core','old');r.update(origin='core');self.assertIsNone(self.choose([r]))
if __name__=='__main__':unittest.main()
