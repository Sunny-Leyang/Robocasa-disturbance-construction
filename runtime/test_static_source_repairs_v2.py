import ast,json,unittest
from pathlib import Path
from restock_frozen_precontact_v2 import choose_frozen_event
from d4_source_joint_binding_v2 import patch_directed_contract,SINGLE_DOORS
ROOT=Path(__file__).resolve().parents[1]
def original_choose():
 tree=ast.parse((ROOT/'muse_base/d1_native_contact.original.py.txt').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='choose_event');ns={};exec(compile(ast.Module(body=[node],type_ignores=[]),'original_choose','exec'),ns);return ns['choose_event']
class NativeEventRegression(unittest.TestCase):
 def test_two_real_source_traces(self):
  choose=original_choose()
  for r in json.loads((ROOT/'fixtures/integrated_v2/restock_real_native_traces.json').read_text()):
   with self.subTest(case=r['case']):
    a,b=r['source_boundary']['start'],r['source_boundary']['end_exclusive'];allowed=set(range(a+8,b-8));rows=r['contact_trace']
    self.assertEqual(choose(rows,5,10**9,allowed)[0],r['legacy_worker_event'])
    event,first,margin=choose_frozen_event(choose,rows,5,r['candidate_event'],allowed)
    self.assertEqual(event,r['candidate_event']);self.assertEqual(first,r['first_native_contact']);self.assertEqual(margin,first-event);self.assertGreaterEqual(margin,5)
    self.assertTrue(all(x['frame_index']==x['absolute_index']for x in r['source_rows']))
 def test_too_close_rejected(self):
  with self.assertRaisesRegex(ValueError,'FROZEN_EVENT'):choose_frozen_event(original_choose(),[dict(frame=100,contacts=True)],5,98,{95,98})
 def test_wrong_stage_blocked(self):
  with self.assertRaises(ValueError):choose_frozen_event(original_choose(),[dict(frame=100,contacts=True)],5,70,{95})
class DoorCompatibility(unittest.TestCase):
 def setUp(self):
  self.raw=(ROOT/'muse_base/directed_contract.original.py.txt').read_text();self.old={};exec(self.raw,self.old);self.new={};exec(patch_directed_contract(self.raw),self.new)
  self.binding=dict(next(iter(SINGLE_DOORS.values())));self.joint=self.binding['joint']
 def test_reproduces_original_failure(self):
  with self.assertRaisesRegex(ValueError,'D4_SIDE_JOINT_BINDING'):self.old['draft'](side='left',joint=self.joint,limits=[-1.57,0.],target=-.7)
 def test_unbound_single_blocked(self):
  with self.assertRaises(ValueError):self.new['draft'](side='left',joint=self.joint,limits=[-1.57,0.],target=-.7)
 def test_binding_preserves_numeric_gates(self):
  self.new['_VERIFIED_SOURCE_SINGLE']=self.binding;c=self.new['draft'](side='left',joint=self.joint,limits=[-1.57,0.],target=-.7)
  obs=dict(joint=self.joint,axis=[0.,0.,1.],limits=[-1.57,0.],start=-1.4)
  self.assertEqual(len(self.new['sweep_angles'](c,**obs)),65)
  for k,v in [('axis',[1.,0.,0.]),('limits',[-1.6,0.]),('start',-.3),('joint','other_doorhinge')]:
   with self.subTest(k=k),self.assertRaises(ValueError):self.new['validate_direction'](c,**dict(obs,**{k:v}))
 def test_native_range_must_match_source_binding(self):
  self.new['_VERIFIED_SOURCE_SINGLE']=self.binding
  with self.assertRaises(ValueError):self.new['draft'](side='left',joint=self.joint,limits=[-1.6,0.],target=-.7)
 def test_double_door_unchanged(self):
  for side,limits,start,target in [('left',[-1.57,0.],-1.4,-.7),('right',[0.,1.57],1.4,.7)]:
   joint='fixture_'+side+'doorhinge';a=self.old['draft'](side=side,joint=joint,limits=limits,target=target);b=self.new['draft'](side=side,joint=joint,limits=limits,target=target);self.assertEqual(a,b)
   args=dict(joint=joint,axis=[0.,0.,1.],limits=limits,start=start);self.assertEqual(self.old['validate_direction'](a,**args),self.new['validate_direction'](b,**args))
if __name__=='__main__':unittest.main()
