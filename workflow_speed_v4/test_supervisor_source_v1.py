import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path

class SourceSupervisor(unittest.TestCase):
 def fixture(self,root):
  supplier=root/'supplier.py'
  supplier.write_text("import json,sys\nfrom pathlib import Path\nc=json.loads(Path(sys.argv[-1]).read_text());r=Path(c['root']);(r/'CPU_TICK_EXECUTED').write_text('yes');(r/'STOP').write_text('test-only')\n")
  forbidden=root/'forbidden.py';forbidden.write_text("raise RuntimeError('GPU_ORCHESTRATOR_MUST_NOT_RUN')\n")
  env=root/'env.json';env.write_text('{"env":{}}')
  pin=lambda p:dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
  config=dict(root=str(root),components=[],cpu_environment=pin(env),orchestrator=pin(forbidden),cpu_supplier=pin(supplier),source_only_supervision=True,cpu_supply_gap_s=.01)
  path=root/'config.json';path.write_text(json.dumps(config));return path
 def test_source_supervision_runs_real_child_and_never_initializes_gpu_coordinator(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);config=self.fixture(root)
   result=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('supervisor.py')),'--config',str(config)],capture_output=True,text=True,timeout=8)
   self.assertEqual(result.returncode,0,result.stderr)
   self.assertTrue((root/'CPU_TICK_EXECUTED').exists())
   status=json.loads((root/'SUPERVISOR_STATUS.json').read_text())
   self.assertEqual(status['status'],'DRAINED');self.assertFalse(status['gpu_dispatch_enabled'])
 def test_gpu_flag_refused_for_source_only_config(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);config=self.fixture(root)
   result=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('supervisor.py')),'--config',str(config),'--enable-gpu-dispatch'],capture_output=True,text=True,timeout=8)
   self.assertNotEqual(result.returncode,0);self.assertIn('SOURCE_ONLY_SUPERVISOR_FORBIDS_GPU_DISPATCH',result.stderr)
   self.assertFalse((root/'CPU_TICK_EXECUTED').exists())

if __name__=='__main__':unittest.main()
