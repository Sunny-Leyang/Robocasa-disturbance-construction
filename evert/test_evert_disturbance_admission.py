"""Publication never rereads old payloads; full checking is per immutable new file."""
from pathlib import Path
import multiprocessing
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).parent))
from evert_disturbance_v2.common import atomic,read,sha
from evert_disturbance_v2.admission import publish,check_one


def entry(root,index):
    return dict(hdf5_path=str(root/f'{index}.hdf5'),episode_id=str(index),env_id='A',family='D1',
        split='TRAIN',parent_source_id=f'parent{index}',recipe_key=f'recipe{index}',
        physical_readback_path=str(root/f'{index}.proof'),physical_readback_sha256='prior-proof',artifact_sha256='prior-full-check')


class AdmissionTests(unittest.TestCase):
    def setup_root(self,root):
        atomic(root/'TASK_SPLIT.json',dict(owners=[dict(task='A',family='D1',split='TRAIN')]))

    def test_publisher_does_not_read_old_hdf5_payload(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.setup_root(root);old=entry(root,0)
            atomic(root/'train_manifest.json',dict(sequences=[old]))
            # Referenced HDF5 paths deliberately do not exist. Publication relies
            # on existing full-check evidence, not another payload/hash scan.
            with patch('evert_disturbance_v2.admission.sha',side_effect=AssertionError('Publisher must not hash payloads')):
                report=publish(root,{str(root/'1.hdf5'):entry(root,1)})
            self.assertEqual(report['eligible_full_samples'],2)

    def test_concurrent_publish_does_not_lose_other_families_updates(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.setup_root(root);ctx=multiprocessing.get_context('fork')
            ps=[ctx.Process(target=publish,args=(root,{str(root/f'{i}.hdf5'):entry(root,i)})) for i in range(4)]
            for p in ps:p.start()
            for p in ps:p.join(timeout=10);self.assertEqual(p.exitcode,0)
            self.assertEqual(read(root/'VALIDATION.json')['eligible_full_samples'],4)

    def test_new_artifact_full_checker_runs_once_and_proof_change_rechecks(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.setup_root(root);path=root/'samples/D1/test/episode.hdf5';path.parent.mkdir(parents=True);path.write_bytes(b'payload')
            proof=path.parent/'PHYSICAL_READBACK.json';atomic(proof,dict(status='PHYSICAL_READBACK_PASS',artifact_sha256=sha(path)))
            result=dict(path=str(path),task='A',family='D1',split='TRAIN',parent='p',recipe_key='r',official_source_episode_index=0,
                training_eligible=True,sha256=sha(path))
            with patch('evert_disturbance_v2.validate.validate_file',return_value=result) as full:
                first=check_one(root,path);second=check_one(root,path);self.assertEqual(first,second);self.assertEqual(full.call_count,1)
                atomic(proof,dict(status='PHYSICAL_READBACK_PASS',artifact_sha256=sha(path),independent_revision=2))
                check_one(root,path);self.assertEqual(full.call_count,2)

    def test_failed_physics_never_runs_expensive_rgb_admission(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.setup_root(root);path=root/'samples/D1/test/episode.hdf5';path.parent.mkdir(parents=True);path.write_bytes(b'payload')
            atomic(path.parent/'JOB.json',dict(task='A',family='D1',split='TRAIN'))
            atomic(path.parent/'PHYSICAL_READBACK.json',dict(status='REQUIRES_PHYSICAL_REVIEW',artifact_sha256=sha(path)))
            with patch('evert_disturbance_v2.validate.validate_file',side_effect=AssertionError('Rejected physics cannot be admitted')):
                self.assertIsNone(check_one(root,path))


    def test_deep_audit_removal_is_not_resurrected_by_next_publish(self):
        from evert_disturbance_v2 import validate as checks
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.setup_root(root);bad=entry(root,0)
            atomic(root/'ADMISSION_LEDGER.json',dict(entries={bad['hdf5_path']:bad}))
            def reject_all(path):
                atomic(path/'train_manifest.json',dict(sequences=[]));atomic(path/'val_manifest.json',dict(sequences=[]))
                return dict(errors=[],eligible_full_samples=0)
            with patch.object(checks,'_validate_locked',side_effect=reject_all):checks.validate_deep(root)
            report=publish(root,{})
            self.assertEqual(report['eligible_full_samples'],0)


if __name__=='__main__':unittest.main()
