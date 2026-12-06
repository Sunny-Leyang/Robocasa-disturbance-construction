"""Actual binding function on clearly synthetic files, without simulator imports."""
import ast,json,hashlib,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
class PrefixAnchor(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.case=Path(self.tmp.name).resolve();(self.case/'static').mkdir();self.sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();self.write=lambda p,v:Path(p).write_text(json.dumps(v));self.read=lambda p:json.loads(Path(p).read_text())
  self.candidate=dict(source_episode=25,task_name='RestockBowls',disturbance_type='D1',candidate_event=dict(frame=694),source_pin_draft={'fixture':'SYNTHETIC_ONLY'});self.cp=self.case/'D1_ep25.json';self.write(self.cp,self.candidate)
  self.spec=dict(schema='rpcl-train-feasibility-stage-request/1',purpose='TRAIN_FEASIBILITY',family='D1',task='RestockBowls',episode=25,event=694,file_sha256={self.cp.name:self.sha(self.cp)});self.sp=self.case/'STATIC_PROBE_SPEC.json';self.write(self.sp,self.spec)
  self.result=dict(status='PASS_STATIC_ONLY',event=694,original_candidate_event_preserved=True,original_candidate_sha256=self.sha(self.cp),source_pin_draft=self.candidate['source_pin_draft'],original_mesh_geometry='PASS',visibility_screen_pass=True,time_integration_calls={'mj_step':0});self.rp=self.case/'static/result.json';self.cert=self.case/'static/source_native_contact_certificate.json';self.cert.write_text('{"fixture":"SYNTHETIC_ONLY_NOT_PHYSICAL_CERTIFICATION"}');self.lp=self.case/'lease.json';self.refresh()
  tree=ast.parse((HERE/'prepare_restock_prefix_v3.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='bind_static')
  def require(v,r):
   if not v:raise ValueError(r)
  env=dict(Path=Path,TASK='RestockBowls',read=self.read,sha=self.sha,require=require);exec(compile(ast.Module(body=[fn],type_ignores=[]),'actual_prefix_binding','exec'),env);self.bind=env['bind_static']
 def refresh(self):
  self.write(self.rp,self.result);self.write(self.case/'static/SHA256.json',{'result.json':self.sha(self.rp),self.cert.name:self.sha(self.cert)})
  self.write(self.lp,dict(spec_sha256=self.sha(self.sp),gpu_binding={'host_index':0},status='STATIC_PASS',attempts=[dict(phase='static',returncode=0,stop_reason=None,receipt=dict(expected='PASS_STATIC_ONLY',actual='PASS_STATIC_ONLY',path=str(self.rp),sha256=self.sha(self.rp)))]))
 def test_exact_frozen_source_anchor(self):self.assertEqual(self.bind(self.case,self.lp)[1],self.candidate)
 def test_old_silent_event_reselection_rejected_even_with_valid_new_hashes(self):
  self.result.update(event=712,original_candidate_event_preserved=False);self.refresh()
  with self.assertRaisesRegex(ValueError,'FROZEN_STATIC_EVENT_CHANGED'):self.bind(self.case,self.lp)
 def test_mutated_candidate_bytes_rejected(self):
  self.cp.write_text('{}')
  with self.assertRaisesRegex(ValueError,'STATIC_INPUT_HASH_CHANGED'):self.bind(self.case,self.lp)
 def test_mutated_static_result_rejected(self):
  self.rp.write_text('{}')
  with self.assertRaisesRegex(ValueError,'STATIC_WORKER_RECEIPT_NOT_PASSED'):self.bind(self.case,self.lp)
if __name__=='__main__':unittest.main()
