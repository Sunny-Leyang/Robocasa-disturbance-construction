"""CPU lifecycle successor/idempotency and unchanged physical dispatch tests."""
import ast,json,types,unittest
from pathlib import Path
from unittest.mock import patch
import test_orchestrator as fixtures
import orchestrator
import resident_port


class PublicationContinuation(unittest.TestCase):
    setUp=fixtures.DurableDriver.setUp
    job=fixtures.DurableDriver.job
    receipt=fixtures.DurableDriver.receipt

    def test_new_cpu_revision_reopens_completed_hold_once_without_gpu(self):
        job=self.receipt(self.job('held'));self.store.add(job,state='TASK_ADMISSION_REQUIRED')
        self.port.lifecycle_revision=lambda value:'revision-6'
        self.driver.activate_cpu_successors()
        row=self.store.get(job['id']);self.assertEqual(row['state'],'POSTPROCESS_ONLY')
        self.assertTrue(json.loads(row['payload'])['no_gpu_repeat'])
        self.store.update(job['id'],'TASK_ADMISSION_REQUIRED')
        self.driver.activate_cpu_successors()
        self.assertEqual(self.store.get(job['id'])['state'],'TASK_ADMISSION_REQUIRED')
        self.assertEqual(self.port.launched,[])

    def test_published_and_incomplete_code_failure_never_reopened(self):
        for name,state in [('published','PUBLISHED'),('incomplete','BLOCKED_CODE')]:
            job=self.job(name);self.store.add(job,state=state)
            self.store.update(name,state,physical_complete=False)
        self.port.lifecycle_revision=lambda value:'new-revision'
        self.driver.activate_cpu_successors()
        self.assertEqual(self.store.get('published')['state'],'PUBLISHED')
        self.assertEqual(self.store.get('incomplete')['state'],'BLOCKED_CODE')

    def test_committed_result_published_once(self):
        job=self.receipt(self.job('committed'));self.store.add(job,state='POSTPROCESS_ONLY')
        self.port.has_lifecycle=lambda value:True
        calls=[]
        self.port.lifecycle=lambda value,apply=False:(calls.append(apply)or dict(status='COMMITTED',full_sha256='a'*64))
        self.driver.reconcile();self.driver.reconcile()
        self.assertEqual(calls,[True]);self.assertEqual(self.store.get('committed')['state'],'PUBLISHED')
        self.assertEqual(self.store.db.execute("SELECT count(*)FROM events WHERE kind='PUBLISHED'").fetchone()[0],1)

    def test_boundary_wait_precedes_new_physical_job(self):
        job=self.receipt(self.job('waiting'));self.store.add(job,state='POSTPROCESS_ONLY')
        self.port.has_lifecycle=lambda value:True
        self.port.lifecycle=lambda *args,**kwargs:dict(status='WAIT_PUBLICATION_BOUNDARY')
        self.store.add(self.job('next'))
        self.assertEqual(self.driver.cycle(),'WAIT_PUBLICATION_BOUNDARY')
        self.assertEqual(self.port.launched,[])

    def test_blocked_publication_has_durable_evidence_without_replay(self):
        job=self.receipt(self.job('blocked'));self.store.add(job,state='POSTPROCESS_ONLY')
        self.port.has_lifecycle=lambda value:True
        self.port.lifecycle=lambda *args,**kwargs:dict(status='BLOCKED',reason='INPUT_SHA_CHANGED',physical_complete=True)
        self.driver.reconcile();self.assertEqual(self.store.get('blocked')['state'],'BLOCKED_RECONCILIATION')
        self.assertTrue(list((self.root/'BLOCKED').glob('*.json')))
        self.assertEqual(self.port.launched,[])


class ParameterizedPort(unittest.TestCase):
    def test_published_full_cache_error_preserves_publication_without_gpu(self):
        port=resident_port.ResidentPort.__new__(resident_port.ResidentPort)
        port.config=dict(publication_router=dict(factory={'path':'factory'},backend={'path':'backend'},control={},candidate_reconciler={'path':'reconciler'}))
        factory=types.SimpleNamespace(resolve=lambda *args:dict(status='PUBLICATION_DESCRIPTOR_READY',record=dict(path='descriptor',sha256='a'*64)))
        backend=types.SimpleNamespace(reconcile=lambda *args,**kwargs:dict(status='COMMITTED',full_sha256='b'*64))
        def failure(*args,**kwargs):raise ValueError('ORIGINAL_PREFIX_ROW_CAS_CHANGED')
        modules=dict(factory=factory,backend=backend,reconciler=types.SimpleNamespace(reconcile_published=failure))
        with patch.object(resident_port,'pinned',side_effect=lambda value:value['path']),patch.object(resident_port,'load',side_effect=lambda path,name:modules[path]),patch.object(resident_port,'load_package',side_effect=lambda path,name:modules[path]):
            result=port.lifecycle(dict(id='job',phase='full'),apply=True)
        self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['ledger_already_published'])
        self.assertFalse(result['gpu_replay']);self.assertEqual(result['publication']['full_sha256'],'b'*64)

    def test_already_registered_publication_repairs_candidate_cache_idempotently(self):
        port=resident_port.ResidentPort.__new__(resident_port.ResidentPort)
        port.config=dict(publication_router=dict(factory={'path':'factory'},backend={'path':'backend'},control={},candidate_reconciler={'path':'reconciler'}))
        factory=types.SimpleNamespace(resolve=lambda *args:dict(status='PUBLICATION_DESCRIPTOR_READY',record=dict(path='descriptor',sha256='a'*64)))
        backend=types.SimpleNamespace(reconcile=lambda *args,**kwargs:dict(status='ALREADY_REGISTERED'))
        calls=[]
        def bookkeeping(record,apply=False):calls.append((record,apply));return dict(status='ALREADY_RECONCILED')
        modules=dict(factory=factory,backend=backend,reconciler=types.SimpleNamespace(reconcile_published=bookkeeping))
        with patch.object(resident_port,'pinned',side_effect=lambda value:value['path']),patch.object(resident_port,'load',side_effect=lambda path,name:modules[path]),patch.object(resident_port,'load_package',side_effect=lambda path,name:modules[path]):
            result=port.lifecycle(dict(id='job',phase='full'),apply=True)
        self.assertEqual(result['status'],'ALREADY_REGISTERED');self.assertEqual(len(calls),1)

    def test_ready_descriptor_routes_to_backend_before_recovery(self):
        port=resident_port.ResidentPort.__new__(resident_port.ResidentPort)
        router=dict(factory={'path':'factory'},backend={'path':'backend'},control={'path':'control'})
        port.config=dict(publication_router=router,cpu_recovery_jobs={'job':{'adapter':{'path':'recovery'}}})
        job=dict(id='job',phase='full');record=dict(path='immutable-descriptor',sha256='b'*64);calls=[]
        factory=types.SimpleNamespace(resolve=lambda j,c:dict(status='PUBLICATION_DESCRIPTOR_READY',record=record))
        backend=types.SimpleNamespace(reconcile=lambda j,r,apply=False:(calls.append((j,r,apply))or dict(status='COMMITTED')))
        def load(path,name):
            self.assertNotEqual(path,'recovery')
            return factory if path=='factory' else backend
        with patch.object(resident_port,'pinned',side_effect=lambda value:value['path']),patch.object(resident_port,'load',side_effect=load),patch.object(resident_port,'load_package',side_effect=load):
            self.assertEqual(port.lifecycle(job,apply=True)['status'],'COMMITTED')
        self.assertEqual(calls,[(job,record,True)])

    def test_blocked_descriptor_does_not_run_recovery(self):
        port=resident_port.ResidentPort.__new__(resident_port.ResidentPort)
        port.config=dict(publication_router=dict(factory={'path':'factory'},backend={'path':'backend'},control={}),cpu_recovery_jobs={'job':{}})
        factory=types.SimpleNamespace(resolve=lambda *args:dict(status='BLOCKED',reason='UNKNOWN_NATIVE_FACTORY'))
        with patch.object(resident_port,'pinned',side_effect=lambda value:value['path']),patch.object(resident_port,'load',return_value=factory)as loader:
            self.assertEqual(port.lifecycle(dict(id='job',phase='full'),apply=True)['status'],'BLOCKED')
        self.assertEqual(loader.call_count,1)

    def test_only_reviewed_operational_deltas_and_original_core_gpu_launch_unchanged(self):
        # Supersedes the v5 whole-workflow immutability assertion. This release
        # intentionally changes three operational blocks, never the simulator,
        # physical broker, Source contracts or quality validators.
        before=Path(__file__).with_name('RESIDENT_PORT_BEFORE.v16.py.txt').read_text()
        after=Path(__file__).with_name('resident_port.py').read_text()
        patches=[
("   row=dict(original);core_id=row['id']", "   row=dict(original);core_id=row['id']\n   from autonomy_support import external_owns_candidate\n   if self.config.get('autonomy')and external_owns_candidate(store,row):continue"),
("   row=dict(original);core_id=row['id']", "   row=dict(original);core_id=row['id']\n   if row['task']in self.config.get('autonomy',{}).get('blocked_tasks',{}):continue"),
("  for old in external:\n   row=dict(old);payload=json.loads(row['payload']);self.validate_external(payload)", "  for old in external:\n   row=dict(old);payload=json.loads(row['payload'])\n   if row['task']in self.config.get('autonomy',{}).get('blocked_tasks',{}):continue\n   try:self.validate_external(payload)\n   except Exception as error:\n    store.update(row['id'],'BLOCKED_CODE',physical_complete=False,no_gpu_repeat=True,validation_error=str(error));store.event('external-preflight-blocked:'+row['id'],row['id'],'EXTERNAL_CANDIDATE_PREFLIGHT_BLOCKED',dict(error=str(error),gpu_used=False));continue"),
("  log=Path(job['lease_root'])/(row['id']+'_'+row['spec_sha'][:12]);", "  suffix=('.admission_retry_'+str(job['admission_retry']))if job.get('admission_retry')else''\n  log=Path(job['lease_root'])/(row['id']+suffix+'_'+row['spec_sha'][:12]);")]
        for old,new in patches:
            self.assertEqual(after.count(new),1)
            after=after.replace(new,old,1)
        self.assertEqual(ast.dump(ast.parse(before),include_attributes=False),ast.dump(ast.parse(after),include_attributes=False))


if __name__=='__main__':unittest.main()
