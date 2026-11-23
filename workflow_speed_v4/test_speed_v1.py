import ast,sqlite3,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import resident_port as app

class SourceIsolation(unittest.TestCase):
 def port(self,source_only):
  directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
  root=Path(directory.name);env=root/'env.json';env.write_text('{"env":{}}')
  scope=SimpleNamespace(enable_export_adapters=Mock())
  resident=SimpleNamespace(code_pins=lambda:{},export_scope=scope,qualification_capacity=Mock(),select_gpu=Mock())
  config=dict(root=str(root),resident=dict(path=str(root/'resident.py')),core_db=str(root/'db.sqlite'),cpu_environment=dict(path=str(env)))
  with patch.object(app,'pinned',side_effect=lambda ref:Path(ref['path'])),patch.object(app,'load',return_value=resident),patch('selection_audit_fix_v1.attach',side_effect=lambda r:r):
   port=app.ResidentPort(config,source_only=source_only)
  self.addCleanup(port.db.close)
  return port,scope
 def test_source_port_does_not_initialize_or_hash_full_factories(self):
  port,scope=self.port(True);scope.enable_export_adapters.assert_not_called()
  for method,args in [(port.choose_one,(None,None)),(port.launch_core_one,(None,None)),(port.launch_external,(None,))]:
   with self.assertRaisesRegex(ValueError,'SOURCE_ONLY_PORT'):method(*args)
 def test_default_gpu_port_retains_original_factory_validation(self):
  port,scope=self.port(False);scope.enable_export_adapters.assert_called_once_with()
 def test_no_scientific_or_resource_delta_in_saved_supplier(self):
  root=Path(__file__).parent;old=(root/'ORIGINAL_fill_saved_alcohol_v3.py.txt').read_text();new=(root/'fill_saved_alcohol_v4.py').read_text()
  self.assertEqual(new,old.replace("WHERE family='D3' AND status IN","WHERE family='D3' AND task='AlcoholServingPrep' AND status IN"))

class PerTaskBuffer(unittest.TestCase):
 def capacity(self,filename,rows):
  tree=ast.parse(Path(__file__).with_name(filename).read_text())
  node=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='capacity_full' for t in n.targets))
  with sqlite3.connect(':memory:') as db:
   db.execute('CREATE TABLE candidate(family,task,status)');db.executemany('INSERT INTO candidate VALUES(?,?,?)',rows)
   ns={'db':db};exec(compile(ast.Module(body=[node],type_ignores=[]),'actual-buffer-condition','exec'),ns);return ns['capacity_full']
 def test_old_task_buffer_cannot_starve_missing_first_task(self):
  rows=[('D3','PlaceFoodInBowls','READY_STATIC')]*2
  self.assertTrue(self.capacity('ORIGINAL_fill_saved_alcohol_v3.py.txt',rows))
  self.assertFalse(self.capacity('fill_saved_alcohol_v4.py',rows))
 def test_missing_task_still_has_original_two_job_bound(self):
  for status in ('READY_STATIC','READY_PREFIX','READY_FULL','LEASE_IN_FLIGHT'):
   with self.subTest(status=status):
    self.assertTrue(self.capacity('fill_saved_alcohol_v4.py',[('D3','AlcoholServingPrep',status)]*2))
 def test_terminal_rejections_do_not_fill_ready_buffer(self):
  self.assertFalse(self.capacity('fill_saved_alcohol_v4.py',[('D3','AlcoholServingPrep','PHYSICAL_REJECTED')]*20))

if __name__=='__main__':unittest.main()
