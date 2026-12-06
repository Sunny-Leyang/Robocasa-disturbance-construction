import copy,json,unittest,tempfile,hashlib
from pathlib import Path
import disturbance_release_contract_v1 as old
import disturbance_release_contract_v3 as strict
from disturbance_evidence_targets_v3 import build_targets
from test_disturbance_release_contract_v1 import inspection,identity,synthetic_temporal_evidence

def specimen():
 i=identity();labels=dict(status='APPROVED',approved_protocol=dict(version='SYNTHETIC_TEST_ONLY',sha256='c'*64,decision_evidence='SYNTHETIC_TEST_ONLY',positive_end_convention='inclusive'),valid_mask='VERIFIED',label_binding='VERIFIED_INDEPENDENTLY',label_origin='SYNTHETIC_TEST_ONLY',temporal_evidence=synthetic_temporal_evidence())
 context=dict(origin='ACTUAL_DATASET_WINDOWS',execution_id=i['execution_id'],full_sha256=i['full_sha256'],sample_period=.05,timestamp_tolerance=1e-8,source_mapping_sha256='a'*64,allowed_stages=['pick'],windows=[dict(start=12,end=20)],frames=[dict(episode='SYNTHETIC',subtask=0 if n<30 else 1,control_stage='pick'if n<30 else'navigate',camera='right',source_frame=n,timestamp=n*.05)for n in range(70)])
 labels['realized_window_context']=context
 for record in labels['temporal_evidence'].values():record.update(execution_id=i['execution_id'],full_sha256=i['full_sha256'])
 m=old.build_sidecar(inspection(),i,labels);m['schema']=strict.VERSION;return m

_TEMP=tempfile.TemporaryDirectory()
def complete_specimen():
 m=specimen();i=m['identity'];record=dict(execution_id=i['execution_id'],full_sha256=i['full_sha256'],evidence_path='/SYNTHETIC_TEST_ONLY/receipt.json',evidence_sha256='b'*64)
 receipt=Path(_TEMP.name)/'synthetic_receipt.json';receipt.write_text(json.dumps(dict(execution_id=i['execution_id'],full_sha256=i['full_sha256'],formal_admission='DATASET_ACCEPTED',fixture='SYNTHETIC_TEST_ONLY')));record.update(evidence_path=str(receipt),evidence_sha256=hashlib.sha256(receipt.read_bytes()).hexdigest())
 for temporal in m['supervision']['temporal_evidence'].values():temporal.update(evidence_path=record['evidence_path'],evidence_sha256=record['evidence_sha256'])
 m['accounting_evidence']={key:dict(record,status=status)for key,status in [('successful_injection','VERIFIED_SUCCESS'),('source_fidelity','PASS'),('accepted_set','MEMBER')]}
 m['supervision']['physical_inconsistency']=dict(record,status='VERIFIED',value=True)
 m['native_media']=dict(status='NATIVE256_MEDIA_INDEPENDENT_READBACK_PASS',full_or_window='FULL',native256=True,canonical368x640=True,source_action_clock_camera_aligned=True,exact_canonical_pixels_checked=True)
 return m
class ReleaseSeparation(unittest.TestCase):
 def test_reproduce_old_eligible_without_accepted_PI_native(self):
  m=specimen();self.assertTrue(old.validate_release(m)['eligible']);self.assertFalse(m['accepted_sets']['training_accepted']);self.assertFalse(strict.validate_release(m)['eligible'])
 def test_all_explicit_synthetic_evidence_can_pass_metadata(self):self.assertTrue(strict.validate_release(complete_specimen())['eligible'])
 def test_each_independent_dimension_required(self):
  for key in ('successful_injection','source_fidelity','accepted_set'):
   m=complete_specimen();del m['accounting_evidence'][key]
   with self.subTest(key=key):self.assertFalse(strict.validate_release(m)['eligible'])
 def test_PI_unknown_not_inferred_from_injection(self):
  m=complete_specimen();m['supervision']['physical_inconsistency']['value']='UNKNOWN';self.assertFalse(strict.validate_release(m)['eligible']);t=build_targets(m);self.assertTrue(any(t['disturbance_valid']));self.assertFalse(any(t['pi_valid']))
 def test_wrong_receipt_full_or_status_blocked(self):
  for key,value in [('full_sha256','f'*64),('status','NOT_IN_ACCEPTED_SET')]:
   m=complete_specimen();m['accounting_evidence']['accepted_set'][key]=value;self.assertFalse(strict.validate_release(m)['eligible'])
 def test_direct_wide_or_geometry_only_not_sufficient(self):
  m=complete_specimen();m['native_media']['exact_canonical_pixels_checked']=False;self.assertFalse(strict.validate_release(m)['eligible'])
class EvidenceConstruction(unittest.TestCase):
 def test_all_eleven_real_intervals_rejected_without_clipping(self):
  fixture=Path(__file__).resolve().parents[1]/'fixtures/integrated_v2/historical_11_current_readback.json';rows=json.loads(fixture.read_text());self.assertEqual(len(rows),11)
  for r in rows:
   m=complete_specimen();a,b=r['event_subtask'];m['boundaries']['event_subtask']=dict(start=a,end_exclusive=b,stage=r['stage']);m['supervision']['temporal_evidence']['first_visible_transition']['transition']=r['positive_indices'][0];m['supervision']['temporal_evidence']['positive_end_transition']['transition']=r['positive_indices'][-1]
   with self.subTest(task=r['task'],episode=r['episode']),self.assertRaisesRegex(ValueError,'CROSSES_ORIGIN_SUBTASK'):build_targets(m)
 def test_unknown_is_masked_not_negative(self):
  m=complete_specimen();m['supervision']['temporal_evidence']['first_visible_transition']['status']='UNKNOWN';r=build_targets(m);self.assertEqual(set(r['disturbance']),{-1});self.assertFalse(any(r['disturbance_valid']));self.assertFalse(any(r['pi_valid']))
 def test_explicit_interval_only_and_no_automatic_acceptance(self):
  r=build_targets(complete_specimen());self.assertEqual(r['positive_transition_range'],[21,23]);self.assertEqual([i for i,v in enumerate(r['disturbance_valid'])if v],[21,22]);self.assertFalse(r['training_eligible']);self.assertFalse(r['accepted_set_created'])
 def test_actual_window_and_each_interval_frame_boundary(self):
  for key,value in [('episode','other'),('subtask',7),('control_stage','navigate'),('camera','left'),('source_frame',999),('timestamp',999.)]:
   m=complete_specimen();m['supervision']['realized_window_context']['frames'][22][key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):build_targets(m)
 def test_inclusive_and_exclusive_same_interval(self):
  m=complete_specimen();m['supervision']['approved_protocol']['positive_end_convention']='exclusive';m['supervision']['temporal_evidence']['positive_end_transition']['transition']=23
  self.assertEqual(build_targets(m),build_targets(complete_specimen()))
if __name__=='__main__':unittest.main()
