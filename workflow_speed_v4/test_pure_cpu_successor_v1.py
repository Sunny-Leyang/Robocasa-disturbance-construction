import ast,json,os,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import cpu_refill_overlay_v1 as overlay

class PureCPUDelegation(unittest.TestCase):
 def test_successor_retains_actual_original_no_simulator_wrapper(self):
  text=Path(__file__).with_name('ORIGINAL_RESIDENT_V11.py.txt').read_text();tree=ast.parse(text)
  sources={n.name:ast.get_source_segment(text,n)for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('cpu_step','cli')}
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);successor=root/'successor.py';successor.write_text('# synthetic test only\n')
   run=Mock(return_value=SimpleNamespace(returncode=0,stdout=b'{"status":"TEST"}',stderr=b''))
   ns=dict(Path=Path,sys=sys,os=os,json=json,subprocess=SimpleNamespace(run=run,PIPE=-1),HERE=root)
   for name in ('PLACE_DISCOVERY','PLACE_STATIC','DISCOVERY','LEFTOVERS_DISCOVERY','PREPARER','LEFTOVERS_PREPARER','STACK_PREPARER'):ns[name]=root/(name+'.py')
   for name,source in sources.items():exec(compile(source,'<actual-original-function>','exec'),ns)
   resident=SimpleNamespace(cpu_step=ns['cpu_step'],cli=ns['cli'])
   with patch.object(overlay.inspect,'getsource',side_effect=lambda f:sources[f.__name__]):
    overlay.attach(resident,dict(path=str(successor),sha256=__import__('hashlib').sha256(successor.read_bytes()).hexdigest()))
   # The AST replaces the function in its real globals, as on the live Resident.
   self.assertEqual(ns['cli']([successor.resolve()],3)['status'],'TEST')
   argv=run.call_args.args[0];env=run.call_args.kwargs['env']
   self.assertEqual(argv[:3],[sys.executable,'-B',str(root/'pure_cpu_entry_v1.py')])
   self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'');self.assertEqual(env['MUJOCO_GL'],'disable')

if __name__=='__main__':unittest.main()
