import ast,io,json,sqlite3,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
import orchestrator as app
from resident_port import ResidentPort,stage_id
from selection_audit_fix_v1 import transform

class LiveStartupRegression(unittest.TestCase):
 def test_full_original_selection_audit_accepts_duplicate_reason_fields(self):
  text=Path(__file__).with_name('ORIGINAL_RESIDENT_V11.py.txt').read_text();tree=ast.parse(text)
  src=ast.get_source_segment(text,next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='select_gpu'))
  original,fixed=transform(src)
  def call(t):return next(n for n in ast.walk(t)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='dict'and any(k.arg=='at_unix'for k in n.keywords))
  namespace=dict(reason=dict(family='D2',task='PackIdenticalLunches',episode=8,event=998,reason='ORIGINAL_POLICY'),row=dict(family='D2',task='PackIdenticalLunches',episode=8,event=998),now=42)
  with self.assertRaises(TypeError):eval(compile(ast.Expression(call(original)),'old','eval'),namespace)
  value=eval(compile(ast.Expression(call(fixed)),'fixed','eval'),namespace)
  self.assertEqual(value,dict(namespace['reason'],at_unix=42))
  # Replacing the one audit call back restores the complete original AST.
  oldcall=call(original);newcall=call(fixed);newcall.args=oldcall.args;newcall.keywords=oldcall.keywords
  self.assertEqual(ast.dump(original,include_attributes=False),ast.dump(fixed,include_attributes=False))
 def chosen(self):return dict(id='candidate.static.sha.a1',core_candidate_id='candidate',family='D2',task='PackIdenticalLunches',episode=8,event=998,canonical_parent='a'*64,config_fingerprint='b'*64,stage='static',spec='/data/rpcl/input/spec.json',spec_sha='c'*64,origin='core')
 def test_prelaunch_exception_has_durable_intent_and_job_quarantine(self):
  with tempfile.TemporaryDirectory()as tmp:
   store=app.Store(Path(tmp)/'state.sqlite');self.addCleanup(store.close)
   port=ResidentPort.__new__(ResidentPort);port.db=None;port.children={}
   select=SimpleNamespace(select_one=lambda *a,**k:(None,{}))
   def fail(*a,**k):raise TypeError('synthetic selector audit defect')
   port.r=SimpleNamespace(controlled_train=select,select_gpu=fail)
   chosen=self.chosen()
   with self.assertRaises(TypeError):port.launch_core_one(store,chosen)
   self.assertEqual(store.get(chosen['id'])['state'],'DISPATCH_INTENT')
   driver=app.Driver(store,port,tmp)
   driver.blocked(chosen,'BLOCKED_CODE',TypeError('synthetic'))
   self.assertEqual(store.get(chosen['id'])['state'],'BLOCKED_CODE')
   files=list((Path(tmp)/'BLOCKED').glob('*.json'));self.assertEqual(len(files),1)
   value=json.loads(files[0].read_text());self.assertEqual(value['phase'],'static');self.assertEqual(value['input_spec']['sha256'],'c'*64)
 def test_untracked_normalized_candidate_can_be_quarantined(self):
  with tempfile.TemporaryDirectory()as tmp:
   store=app.Store(Path(tmp)/'state.sqlite');self.addCleanup(store.close)
   app.Driver(store,None,tmp).blocked(self.chosen(),'BLOCKED_CODE',ValueError('prelaunch'))
   self.assertEqual(store.get(self.chosen()['id'])['state'],'BLOCKED_CODE')
 def test_original_claim_attaches_lease_to_existing_dispatch_intent(self):
  with tempfile.TemporaryDirectory()as tmp:
   store=app.Store(Path(tmp)/'state.sqlite');self.addCleanup(store.close)
   db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row;self.addCleanup(db.close)
   db.execute('CREATE TABLE candidate(id,family,task,parent,episode,event,status,spec,spec_sha,lease,attempts)')
   row=dict(id='candidate',family='D2',task='PackIdenticalLunches',parent='a'*64,episode=8,event=998,status='LEASE_IN_FLIGHT',spec='/data/rpcl/frozen.json',spec_sha='c'*64,lease='/data/rpcl/unique-lease',attempts=1)
   db.execute('INSERT INTO candidate VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(row.values()))
   ident=stage_id(row,'static',claimed=True)
   store.add(dict(id=ident,family='D2',task='PackIdenticalLunches',parent='a'*64,configuration_sha256='b'*64,phase='static',spec=dict(path=row['spec'],sha256=row['spec_sha'])),'core','DISPATCH_INTENT')
   port=ResidentPort.__new__(ResidentPort);port.db=db;port.children={};port.config={}
   normalize=lambda rows,owners:([dict(r,canonical_parent='a'*64,config_fingerprint='b'*64,stage='static')for r in rows],[])
   port.r=SimpleNamespace(controlled_context=SimpleNamespace(normalize_eligible_rows=normalize),q9_guard=SimpleNamespace(owners=lambda:{}))
   port.adopt_core(store)
   current=store.get(ident);self.assertEqual(current['state'],'ADOPTING');self.assertEqual(json.loads(current['payload'])['lease_path'],row['lease'])

if __name__=='__main__':unittest.main()
