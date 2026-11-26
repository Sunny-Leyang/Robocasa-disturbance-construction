"""CPU-only operational fixtures. No simulated test result is production credit."""
import unittest,tempfile,json,time,os,sys,subprocess
from pathlib import Path
from unittest.mock import patch
import orchestrator as o
from autonomy_support import retry_resources,global_hold,cpu_child,external_owns_candidate

class RetryPolicy(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.store=o.Store(self.root/'jobs.db');self.addCleanup(self.store.close);self.config={'autonomy':{'service_root':str(self.root/'service'),'resource_retry_limit':2,'resource_retry_backoff_s':1}};(self.root/'service').mkdir()
 def waiting(self,**override):
  spec=self.root/'spec.json';spec.write_text('{}');lease=self.root/'lease';lease.mkdir();r=dict(id='x',family='D1',task='RestockBowls',phase='static',episode=7,event=842,parent='a'*64,configuration_sha256='b'*64,spec=dict(path=str(spec),sha256=o.sha(spec)),lease_path=str(lease))
  receipt=dict(finished='yes',phase='static',phase_started=False,attempts=[],status='ADMISSION_LEASE_BLOCKED',error='GPU0_UNAVAILABLE',spec=str(spec),spec_sha256=o.sha(spec),family='D1',task='RestockBowls');receipt.update(override);(lease/'RESULT.json').write_text(json.dumps(receipt));self.store.add(r,state='RESOURCE_WAIT');return r,lease
 def test_before_start_denial_retries_with_bound_history(self):
  r,lease=self.waiting();self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),['x']);p=json.loads(self.store.get('x')['payload']);self.assertEqual(p['admission_retry'],1);self.assertIsNone(p['lease_path']);self.assertTrue((lease/'RESULT.json').exists());self.assertEqual(len(p['admission_history']),1)
 def test_started_phase_never_retries(self):
  self.waiting(phase_started=True);self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),[])
 def test_attempts_even_with_false_flag_never_retry(self):
  self.waiting(attempts=[{'phase':'static'}]);self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),[])
 def test_unknown_error_and_changed_identity_do_not_retry(self):
  _,lease=self.waiting(error='UNRECOGNIZED_ERROR');self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),[]);v=json.loads((lease/'RESULT.json').read_text());v.update(error='GPU0_UNAVAILABLE',family='D4');(lease/'RESULT.json').write_text(json.dumps(v));self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),[])
 def test_wrong_phase_does_not_retry(self):
  self.waiting(phase='full');self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),[])
 def test_backoff_and_limit_are_enforced(self):
  self.waiting();self.assertEqual(retry_resources(self.store,self.config,now=time.time()),[]);self.store.update('x','RESOURCE_WAIT',admission_retry=2);self.assertEqual(retry_resources(self.store,self.config,now=time.time()+100),[])
 def test_global_hold_is_never_cleared_or_retried(self):
  self.waiting();p=self.root/'service/DISK_PAUSE_2400_HOLD.json';p.write_text('preserved');self.assertEqual(retry_resources(self.store,self.config,now=time.time()+10),[]);self.assertEqual(p.read_text(),'preserved')
 def test_native_route_cannot_bypass_external_resource_claim(self):
  r,_=self.waiting();candidate=dict(family=r['family'],task=r['task'],parent=r['parent'],spec=r['spec']['path'],spec_sha=r['spec']['sha256'])
  self.assertTrue(external_owns_candidate(self.store,candidate))
 def test_failed_started_parent_is_not_retried_via_another_native_spec(self):
  r,_=self.waiting();self.store.update('x','BLOCKED_RECONCILIATION',no_gpu_repeat=True)
  candidate=dict(family=r['family'],task=r['task'],parent=r['parent'],spec='different-spec',spec_sha='c'*64)
  self.assertTrue(external_owns_candidate(self.store,candidate))
 def test_stale_intent_is_quarantined_without_physical_retry(self):
  self.waiting();self.store.update('x','DISPATCH_INTENT',lease_path=None)
  self.store.db.execute('update jobs set updated=0');self.store.db.commit()
  class Port:
   def block_core(self,*a):pass
  o.Driver(self.store,Port(),self.root).reconcile();self.assertEqual(self.store.get('x')['state'],'BLOCKED_RECONCILIATION')

class AutonomousFixtureLoop(unittest.TestCase):
 def test_refill_reject_publish_advance_without_external_instructions(self):
  with tempfile.TemporaryDirectory()as name:
   root=Path(name);store=o.Store(root/'db');published=[]
   class Port:
    def __init__(self):self.n=0;self.dispatched=[]
    def adopt_core(self,s):pass
    def advance_original_adapters(self,s):
     if self.n>=3:return
     n=self.n;self.n+=1;spec=root/f'{n}.json';spec.write_text('{}');s.add(dict(id=str(n),family='D1',task='RestockBowls',phase='full',parent=o.digest(['p',n]),configuration_sha256=o.digest(['c',n]),spec=dict(path=str(spec),sha256=o.sha(spec)),lifecycle_config={'fixture':True}))
    def choose_one(self,s,rows):return dict(rows[0])if rows else None
    def validate_external(self,p):pass
    def launch_external(self,row):
     self.dispatched.append(row['id']);lease=root/('lease'+row['id']);lease.mkdir();v=dict(finished='fixture',phase_started=True,phase='full',family=row['family'],task=row['task'],spec=row['spec'],spec_sha256=row['spec_sha'],status='FULL_PASS'if row['id']!='0'else'FULL_STOPPED',error='STATIC_VISIBILITY_GATE'if row['id']=='0'else'');(lease/'RESULT.json').write_text(json.dumps(v));return dict(lease_path=str(lease),launch_epoch=time.time())
    def lease_alive(self,p):return False
    def worker_log(self,r):return ''
    def block_core(self,*a):pass
    def lifecycle(self,p,apply=False):
     if apply:published.append(p['id'])
     return dict(status='PUBLISHED',physical_complete=True)
   port=Port();driver=o.Driver(store,port,root,enable_gpu=True)
   for _ in range(7):driver.cycle()
   self.assertEqual(port.dispatched,['0','1','2']);self.assertEqual(published,['1','2']);self.assertEqual(store.get('0')['state'],'PHYSICAL_REJECTED');store.close()

class CpuChild(unittest.TestCase):
 def test_timeout_reaps_cpu_child_without_touching_parent(self):
  with tempfile.TemporaryFile()as log,patch("psutil.Process.children",return_value=[]):
   result=cpu_child([sys.executable,'-c','import time;time.sleep(30)'],env=dict(os.environ,CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable'),stdout=log,timeout=.1,grace=1)
  self.assertEqual(result,124)
 @unittest.skipUnless(sys.platform=='linux','Real descendant process inventory verified on deployment Linux')
 def test_linux_timeout_kills_descendant_ignoring_term(self):
  import psutil
  with tempfile.TemporaryDirectory()as name,tempfile.TemporaryFile()as log:
   path=Path(name)/'child.pid'
   child="import signal,time,os;signal.signal(signal.SIGTERM,signal.SIG_IGN);open("+repr(str(path))+",'w').write(str(os.getpid()));time.sleep(30)"
   parent="import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',"+repr(child)+"]);time.sleep(30)"
   code=cpu_child([sys.executable,'-c',parent],env=dict(os.environ,CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable'),stdout=log,timeout=.8,grace=.2)
   self.assertEqual(code,124);pid=int(path.read_text());time.sleep(.1)
   self.assertTrue(not psutil.pid_exists(pid)or psutil.Process(pid).status()==psutil.STATUS_ZOMBIE)
 def test_non_cpu_environment_is_rejected(self):
  with self.assertRaisesRegex(ValueError,'CPU_CHILD_ENV'):cpu_child([],env={},stdout=None,timeout=1)
if __name__=='__main__':unittest.main()
