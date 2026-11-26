import copy,json,tempfile,time,unittest
from pathlib import Path
from unittest import mock
import orchestrator as o

class Port:
 def __init__(self):self.launched=[];self.alive=False;self.inspection={};self.applied=0;self.settled=[]
 def validate_external(self,job):return None
 def adopt_core(self,store):pass
 def worker_log(self,r):return r.get('test_log','')
 def lease_alive(self,p):return self.alive
 def block_core(self,r,status):pass
 def settle_core(self,r,result):self.settled.append(r['id'])
 def advance_original_adapters(self,store):pass
 def choose_one(self,store,rows):return dict(rows[0])if rows else None
 def launch_external(self,row):self.launched.append(row['id']);return dict(lease_path=str(Path(row['spec']).parent/'newlease'),launch_epoch=time.time(),pid=123,adopted=False)
 def lifecycle(self,p,apply=False):
  if apply:self.applied+=1;return {'status':'PUBLISHED','physical_complete':True}
  return self.inspection

class DurableDriver(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.store=o.Store(self.root/'state.db');self.addCleanup(self.store.close);self.port=Port();self.driver=o.Driver(self.store,self.port,self.root,enable_gpu=True)
 def job(self,ident,**extra):
  spec=self.root/(ident+'.json');spec.write_text(json.dumps({'fixture_id':ident}));broker=self.root/(ident+'.py');broker.write_text('# CPU fixture, never executed\n')
  value=dict(id=ident,family='D4',task='CandleCleanup',parent=o.digest(['parent',ident]),configuration_sha256=o.digest(['config',ident]),phase='full',spec=dict(path=str(spec),sha256=o.sha(spec)),broker=dict(path=str(broker),sha256=o.sha(broker)),episode=7,event=337)
  value.update(extra);return value
 def receipt(self,job,**extra):
  lease=self.root/('lease_'+job['id']);lease.mkdir();job['lease_path']=str(lease)
  value=dict(finished='2026-11-22T22:46:00Z',phase='full',phase_started=True,status='FULL_STOPPED',spec=job['spec']['path'],spec_sha256=job['spec']['sha256'],family=job['family'],task=job['task'],test_log="ModuleNotFoundError: No module named 'd4_direction'")
  value.update(extra);(lease/'RESULT.json').write_text(json.dumps(value));return job
 def test_adopt_live_lease_never_launches_another_job(self):
  j=self.receipt(self.job('live'),finished=None);self.store.add(j,state='ADOPTING');self.port.alive=True
  self.assertEqual(self.driver.cycle(),'RUNNING');self.assertEqual(self.port.launched,[])
 def test_partial_candle_code_failure_can_only_explicitly_supersede(self):
  j=self.receipt(self.job('candle_old'),lifecycle_config={'path':'fixture','sha256':'a'*64});j['lifecycle_config']={'path':'fixture','sha256':'a'*64};self.store.add(j,state='ADOPTING');self.port.inspection={'status':'ENGINEERING_REPAIR_REQUIRED','physical_complete':False}
  self.driver.reconcile();old=self.store.get(j['id']);self.assertEqual(old['state'],'BLOCKED_CODE');self.assertFalse(json.loads(old['payload'])['physical_complete']);self.assertEqual(self.port.launched,[])
  fixed=self.job('candle_fixed',parent=j['parent'],configuration_sha256=j['configuration_sha256'],supersedes=j['id']);self.store.add(fixed);self.assertIsNotNone(self.store.get('candle_fixed'))
 def test_complete_full_code_error_retries_only_lifecycle(self):
  j=self.receipt(self.job('load_complete'));j['lifecycle_config']={'path':'fixture','sha256':'a'*64};self.store.add(j,state='ADOPTING');self.port.inspection={'status':'READY_TO_PUBLISH','physical_complete':True}
  self.driver.reconcile();self.assertEqual(self.store.get(j['id'])['state'],'PUBLISHED');self.assertEqual(self.port.applied,1);self.assertEqual(self.port.launched,[])
  self.driver.reconcile();self.assertEqual(self.port.applied,1)
 def test_corrupt_receipt_is_per_job_and_other_job_proceeds(self):
  j=self.receipt(self.job('broken'));(Path(j['lease_path'])/'RESULT.json').write_text('{bad JSON');self.store.add(j,state='ADOPTING');other=self.job('other');self.store.add(other)
  self.driver.cycle();self.assertEqual(self.store.get('broken')['state'],'BLOCKED_CODE');self.assertEqual(self.port.launched,['other'])
 def test_bad_manifest_entry_quarantined_without_stopping_others(self):
  bad=self.job('bad');bad['spec']['sha256']='0'*64;good=self.job('good');self.driver.ingest({'jobs':[bad,good]});self.assertIsNone(self.store.get('bad'));self.assertIsNotNone(self.store.get('good'));self.assertEqual(len(list((self.root/'QUARANTINE').glob('*.json'))),1)
 def test_uniform_dispatch_event_contains_actual_epoch_and_lease(self):
  j=self.job('new');self.store.add(j);self.driver.cycle();e=self.store.db.execute("SELECT payload FROM events WHERE kind='DISPATCHED'").fetchone();v=json.loads(e[0]);self.assertGreater(v['launch_epoch'],0);self.assertTrue(v['lease_path']);self.assertFalse(v['adopted']);self.assertEqual(v['spec_sha256'],j['spec']['sha256'])
 def test_stop_drains_without_new_dispatch(self):
  self.store.add(self.job('ready'));self.driver.stopping=True;self.assertEqual(self.driver.cycle(),'DRAINED');self.assertEqual(self.port.launched,[])
 def test_same_terminal_receipt_is_consumed_once(self):
  j=self.receipt(self.job('static'),phase='static',status='STATIC_PASS',test_log='');j['phase']='static';self.store.add(j,state='ADOPTING');self.driver.reconcile();self.driver.reconcile();self.assertEqual(self.port.settled,['static']);self.assertEqual(self.store.get('static')['state'],'STAGE_COMPLETED')
 def test_three_same_code_errors_across_parents_open_circuit(self):
  for n in range(3):
   j=self.job('p'+str(n));self.store.add(j);self.driver.blocked(self.store.get(j['id']),'BLOCKED_CODE',log_text=f"File /case/ep{n}/runner.py line {n}\nModuleNotFoundError: No module named 'd4_direction'",physical_complete=False)
  self.assertTrue(self.store.circuit_open(self.store.get('p2')))
  self.assertTrue(self.store.db.execute("SELECT opened FROM circuits WHERE scope='FAMILY:D4'").fetchone()[0])
 def test_different_family_keeps_progress_after_circuit(self):
  for n in range(3):
   j=self.job('p'+str(n));self.store.add(j);self.driver.blocked(self.store.get(j['id']),'BLOCKED_CODE',log_text="ModuleNotFoundError: No module named 'd4_direction'",physical_complete=False)
  j=self.job('d1',family='D1',task='LoadDishwasher');self.store.add(j);self.assertFalse(self.store.circuit_open(self.store.get('d1')))
 def test_unknown_full_completion_cannot_be_superseded(self):
  j=self.job('unknown');self.store.add(j);self.driver.blocked(self.store.get('unknown'),'BLOCKED_CODE',log_text='NameError: x',physical_complete=None)
  replacement=self.job('replacement',parent=j['parent'],configuration_sha256=j['configuration_sha256'],supersedes=j['id'])
  with self.assertRaisesRegex(ValueError,'INCOMPLETE_CODE_FAILURE'):self.store.add(replacement)
 def test_state_persists_across_store_reopen(self):
  j=self.job('persist');self.store.add(j);self.store.update('persist','RUNNING');other=o.Store(self.root/'state.db')
  try:self.assertEqual(other.get('persist')['state'],'RUNNING')
  finally:other.close()
 def test_resource_whitelist_does_not_admit_unknown_value_error(self):
  self.assertEqual(o.classify(dict(finished='x',status='ADMISSION_LEASE_BLOCKED',phase_started=False,error='GPU0_UNAVAILABLE_OR_UNATTESTED')),'RESOURCE_WAIT')
  self.assertEqual(o.classify(dict(finished='x',status='ADMISSION_LEASE_BLOCKED',phase_started=False,error='NEW_UNKNOWN_SCOPE_ERROR')),'BLOCKED_CODE')
 def test_successful_prefix_never_uses_intermediate_max_l2_gate(self):self.assertEqual(o.classify(dict(finished='x',status='PREFIX_PASS'),"diagnostic SOURCE_FIDELITY L2=1.8"),'STAGE_PASS')
if __name__=='__main__':unittest.main()
