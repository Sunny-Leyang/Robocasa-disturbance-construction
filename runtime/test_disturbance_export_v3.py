import copy,hashlib,json,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from test_disturbance_evidence_v3 import complete_specimen
from disturbance_training_manifest_v3 import guard_disturbance_manifest,original_q9
ROOT=Path(__file__).resolve().parents[1];Q9=ROOT.parents[1]/'rpcl_q9_connection_recovery_20261122_v1/runtime/q9_guard_v1.py'
class ExportGuard(unittest.TestCase):
 def setUp(self):
  self.media=patch('disturbance_training_manifest_v3.verify_full_media',return_value={'fixture':'NATIVE_MEDIA_TESTED_SEPARATELY'});self.media.start();self.addCleanup(self.media.stop)
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
 def write(self,m,suffix):
  m=copy.deepcopy(m);i=m['identity'];evidence=self.root/(suffix+'.receipt.json');evidence.write_text(json.dumps(dict(execution_id=i['execution_id'],full_sha256=i['full_sha256'],formal_admission='DATASET_ACCEPTED',fixture='SYNTHETIC_TEST_ONLY')));digest=hashlib.sha256(evidence.read_bytes()).hexdigest()
  for r in list(m['accounting_evidence'].values())+list(m['supervision']['temporal_evidence'].values())+[m['supervision']['physical_inconsistency']]:r.update(evidence_path=str(evidence),evidence_sha256=digest)
  side=self.root/(suffix+'.sidecar.json');side.write_text(json.dumps(m));entry={k:i[k]for k in ('execution_id','task','family','canonical_parent','full_sha256','split')};entry.update(disturbance_release_sidecar=str(side),disturbance_release_sha256=hashlib.sha256(side.read_bytes()).hexdigest());return entry
 def guard(self,entries):
  p=self.root/'manifest.json';p.write_text(json.dumps(entries));return guard_disturbance_manifest(p,approved_protocol_sha256='c'*64,q9_guard_path=Q9)
 def test_byte_pinned_separate_synthetic_evidence_can_export(self):
  m=complete_specimen();m['identity']['task']='FoodCleanup';e=self.write(m,'one');out=self.guard([e]);self.assertEqual(len(out),1);self.assertFalse(out[0]['target_derivative']['training_eligible'])
 def test_changed_evidence_cannot_use_cached_metadata_pass(self):
  m=complete_specimen();m['identity']['task']='FoodCleanup';e=self.write(m,'one');(self.root/'one.receipt.json').write_text('tampered')
  with self.assertRaisesRegex(ValueError,'EVIDENCE_RECEIPT_SHA_CHANGED'):self.guard([e])
 def test_all_wrong_q9_family_or_split_rows_blocked(self):
  owners=original_q9(Q9).owners()
  for task,(family,split)in owners.items():
   m=complete_specimen();m['identity'].update(task=task,family=family,split=split);e=self.write(m,'one')
   with self.subTest(task=task),self.assertRaisesRegex(ValueError,'Q9_FAMILY_CONFLICT'):self.guard([dict(e,family='D4'if family!='D4'else'D1')])
   with self.subTest(task=task),self.assertRaisesRegex(ValueError,'Q9_SPLIT_CONFLICT'):self.guard([dict(e,split='TRAIN'if split=='VAL'else'VAL')])
 def test_same_parent_cannot_cross_train_val_tasks(self):
  m=complete_specimen();m['identity']['task']='FoodCleanup';first=self.write(m,'one')
  n=copy.deepcopy(m);n['identity'].update(task='FreshProduceOrganization',split='VAL',scope='FORMAL_VAL',execution_id='SECOND_SYNTHETIC',full_sha256='e'*64);n['supervision']['realized_window_context']['execution_id']='SECOND_SYNTHETIC';n['supervision']['realized_window_context']['full_sha256']='e'*64
  for r in list(n['accounting_evidence'].values())+list(n['supervision']['temporal_evidence'].values())+[n['supervision']['physical_inconsistency']]:r.update(execution_id='SECOND_SYNTHETIC',full_sha256='e'*64)
  second=self.write(n,'two')
  with self.assertRaisesRegex(ValueError,'TASK_OR_PARENT_SPLIT_LEAKAGE'):self.guard([first,second])
 def test_no_actual_accepted_membership_from_boolean(self):
  m=complete_specimen();m['identity']['task']='FoodCleanup';e=self.write(m,'one');receipt=self.root/'one.receipt.json';record=json.loads(receipt.read_text());record['formal_admission']='NOT_IN_ACCEPTED_SET';receipt.write_text(json.dumps(record));side=Path(e['disturbance_release_sidecar']);m=json.loads(side.read_text());digest=hashlib.sha256(receipt.read_bytes()).hexdigest()
  for r in list(m['accounting_evidence'].values())+list(m['supervision']['temporal_evidence'].values())+[m['supervision']['physical_inconsistency']]:r['evidence_sha256']=digest
  side.write_text(json.dumps(m));e['disturbance_release_sha256']=hashlib.sha256(side.read_bytes()).hexdigest()
  with self.assertRaisesRegex(ValueError,'ACCEPTED_LEDGER_MEMBERSHIP_NOT_ESTABLISHED'):self.guard([e])
if __name__=='__main__':unittest.main()
