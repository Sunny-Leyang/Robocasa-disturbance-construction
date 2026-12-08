"""Regression tests for unattended production, recipe deduplication and resumption."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE_DIR = str(Path(__file__).resolve().parent)
sys.path.insert(0, SOURCE_DIR)
from evert_disturbance_v2.common import atomic,read,recipe_key
from evert_disturbance_v2.watchdog import run_guarded


class SupervisorTests(unittest.TestCase):
    def test_independent_d4_status_uses_live_pid_and_current_manifest(self):
        from evert_disturbance_v2.manager import status
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            atomic(root/'PREPARATION.json',{})
            atomic(root/'BATCH_STATUS.json',dict(mode='four_family_processes',status='PARALLEL_STOPPED',
                lanes={'D4':dict(pid=12,returncode=0)},independent_validation_eligible=0))
            atomic(root/'BATCH_STATUS_D4.json',dict(status='RUNNING',stage='SELECT_PARENT'))
            atomic(root/'INDEPENDENT_D4_WORKER.json',dict(pid=99,returncode=None))
            atomic(root/'train_manifest.json',dict(sequences=[dict(env_id='StackCans',family='D4')]))
            atomic(root/'val_manifest.json',dict(sequences=[]))
            with patch('evert_disturbance_v2.manager.active_processes',return_value=[dict(pid=99,command='resume')]):
                result=status(root)
            self.assertEqual(result['production']['lanes']['D4']['pid'],99)
            self.assertTrue(result['production']['lanes']['D4']['process_running'])
            self.assertEqual(result['production']['family_counts'],{'D4':1})
            self.assertEqual(result['production']['status'],'RUNNING_PARALLEL')

    def test_watchdog_kills_stalled_child_and_returns(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            result=run_guarded([sys.executable,'-c','import time; time.sleep(30)'],root=root,
                log=root/'worker.log',stage='TEST',timeout=10,stall=.2)
            self.assertEqual(result['reason'],'NO_PROGRESS_TIMEOUT')
            self.assertNotEqual(result['returncode'],0)
            self.assertLess(result['seconds'],5)
            self.assertIn('NO_PROGRESS_TIMEOUT',(root/'SKIPS.jsonl').read_text())

    def test_actual_interventions_deduplicate_across_versions(self):
        job=dict(task='A',episode=1,event=8,source_pin={'root':'/source'},
            mutation=dict(object_name='bowl',delta_xyz=[.1,0,0]),id='old')
        revised=dict(job,id='new',production_round=2,mutation=dict(job['mutation'],post_qpos=[99,2,3]))
        self.assertEqual(recipe_key(job),recipe_key(revised))
        revised=dict(revised,mutation=dict(object_name='bowl',delta_xyz=[-.1,0,0]))
        self.assertNotEqual(recipe_key(job),recipe_key(revised))

    def test_rounds_exhaust_parents_before_reusing_them_and_resume_skips_receipts(self):
        from evert_disturbance_v2.manager import run_batch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);tasks=[]
            # Only one available task, but preserve frozen four-by-six ownership.
            for fam in ('D1','D2','D3','D4'):
                for i in range(6):
                    tasks.append(dict(task=f'{fam}_{i}',family=fam,split='TRAIN' if i<5 else 'VAL',
                        parents=[{'episode':0},{'episode':1}] if fam=='D1' and i==0 else [],status='AVAILABLE' if fam=='D1' and i==0 else 'MISSING'))
            atomic(root/'CONFIG.json',dict(target_per_task=100,reserve_gib=0,max_parent_rounds=2,
                no_progress_timeout_s=1,discovery_timeout_s=1,generation_timeout_s=1,
                readback_timeout_s=1,validation_timeout_s=1))
            atomic(root/'QUEUE.json',{'jobs':[]});calls=[]
            def fake(command,**kw):
                task=command[command.index('--task')+1];ep=int(command[command.index('--episode')+1]);n=int(command[command.index('--round')+1])
                calls.append((task,ep,n));folder=root/'proposals'/task/f'ep{ep:06d}_round{n:02d}'
                atomic(folder/'PROPOSAL.json',dict(jobs=[],rejected=['NO_VALID_ROLE']))
                return dict(returncode=0)
            with patch('evert_disturbance_v2.manager.active_processes',return_value=[]),patch('evert_disturbance_v2.discovery.inventory',return_value=dict(tasks=tasks,available_tasks=1)),patch('evert_disturbance_v2.watchdog.run_guarded',side_effect=fake):
                run_batch(root,10,20)
                self.assertEqual([(ep,n) for _,ep,n in calls],[(0,1),(1,1),(0,2),(1,2)])
                calls.clear();run_batch(root,10,20);self.assertEqual(calls,[])


    def test_concurrent_registration_keeps_all_family_jobs(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);atomic(root/'QUEUE.json',dict(jobs=[]))
            code="import sys; sys.path.insert(0, sys.argv.pop(1)); from evert_disturbance_v2.common import register_jobs; register_jobs(sys.argv[1],[{'id':sys.argv[2]}])"
            ps=[subprocess.Popen([sys.executable,'-c',code,SOURCE_DIR,str(root),f'D{n}']) for n in range(1,5)]
            for process in ps:self.assertEqual(process.wait(timeout=10),0)
            self.assertEqual({j['id'] for j in read(root/'QUEUE.json')['jobs']},{'D1','D2','D3','D4'})

    @unittest.skipUnless(Path('/proc/self').is_dir(), 'requires Linux process ownership via procfs')
    def test_family_manager_cannot_cross_family_and_resumes_receipts(self):
        from evert_disturbance_v2.manager import run_batch
        import os
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);tasks=[]
            for fam in ('D1','D2','D3','D4'):
                for i in range(6):
                    tasks.append(dict(task=f'{fam}_{i}',family=fam,split='TRAIN' if i<5 else 'VAL',
                        parents=[{'episode':0}] if i==0 else [],status='AVAILABLE'))
            atomic(root/'CONFIG.json',dict(gpu=3,target_per_task=100,reserve_gib=0,max_parent_rounds=1,
                no_progress_timeout_s=1,discovery_timeout_s=1,generation_timeout_s=1,
                readback_timeout_s=1,validation_timeout_s=1))
            pilots={}
            for fam in ('D1','D2','D3','D4'):
                folder=root/('pilot_'+fam)
                atomic(folder/'JOB.json',dict(task=fam+'_0',episode=0))
                pilots[fam]=dict(path=str(folder/'episode.hdf5'))
            atomic(root/'VALIDATION.json',dict(latest_strict_pilots=pilots))
            atomic(root/'PARENT_INVENTORY.json',dict(tasks=tasks,available_tasks=4))
            atomic(root/'QUEUE.json',dict(jobs=[]));calls=[]
            def fake(command,**kw):
                task=command[command.index('--task')+1];calls.append(task)
                atomic(root/'proposals'/task/'ep000000_round01/PROPOSAL.json',dict(jobs=[],rejected=[]))
                return dict(returncode=0)
            with patch.dict(os.environ,{'EVERT_PARALLEL_OWNER':str(os.getpid())}),patch('evert_disturbance_v2.watchdog.run_guarded',side_effect=fake):
                run_batch(root,10,20,family='D2')
                self.assertEqual(calls,['D2_0'])
                self.assertTrue((root/'BATCH_STATUS_D2.json').exists())
                self.assertFalse((root/'BATCH_STATUS_D1.json').exists())
                calls.clear();run_batch(root,10,20,family='D2');self.assertEqual(calls,[])


    def test_concurrent_manifest_publication_serializes_updates(self):
        import multiprocessing
        import time
        from evert_disturbance_v2 import validate as module
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);atomic(root/'counter.json',{'n':0})
            atomic(root/'train_manifest.json',dict(sequences=[]));atomic(root/'val_manifest.json',dict(sequences=[]))
            def publish(path):
                row=read(path/'counter.json');time.sleep(.05)
                atomic(path/'counter.json',dict(n=row['n']+1))
                return row
            with patch.object(module,'_validate_locked',side_effect=publish):
                ctx=multiprocessing.get_context('fork')
                processes=[ctx.Process(target=module.validate_deep,args=(root,)) for _ in range(4)]
                for process in processes:process.start()
                for process in processes:process.join(timeout=10);self.assertEqual(process.exitcode,0)
            self.assertEqual(read(root/'counter.json')['n'],4)


    def test_waiting_for_validation_lock_uses_hard_deadline_not_stall_deadline(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);marker=root/'progress.json'
            atomic(marker,dict(stage='WAITING_VALIDATION_LOCK',frame=1))
            result=run_guarded([sys.executable,'-c','import time;time.sleep(10)'],root=root,
                log=root/'waiting.log',stage='TEST',timeout=.6,stall=.1,progress=[marker])
            self.assertEqual(result['reason'],'HARD_TIMEOUT')

    def test_chunk_progress_prevents_false_stall(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);marker=root/'progress.json'
            code="import sys,time;sys.path.insert(0, sys.argv.pop(1));from evert_disturbance_v2.common import atomic;from pathlib import Path;p=Path(sys.argv[1]);[(atomic(p,dict(stage='FORMAT_RGB_CHUNKS',frame=i)),time.sleep(.1)) for i in range(8)]"
            result=run_guarded([sys.executable,'-c',code,SOURCE_DIR,str(marker)],root=root,
                log=root/'progress.log',stage='TEST',timeout=5,stall=.6,progress=[marker])
            self.assertEqual(result['returncode'],0)
            self.assertIsNone(result['reason'])


if __name__=='__main__':unittest.main()
