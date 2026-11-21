"""CPU integration of actual export/postprocess functions, without simulator imports.

The real serialization and queue functions are executed on small synthetic HDF5s.
The AST loader isolates these functions from import-time RoboCasa/Torch hooks; it
does not replace any function body or claim that a physical rollout was executed.
"""
import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

import h5py
import numpy as np

from d3_streaming_io import StreamingRGB, staged_hdf5
from rpcl_batch_orchestrator import execute_stage, pending_index, validate_stage
from rpcl_generation_v2 import VERSION
from rpcl_v2_artifacts import extract_window, validated_contract
from build_stage_b_labels import LabelSpec, _write_label_file
from disturbance_release_contract_v1 import validate_release

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'


def export_functions():
    tree = ast.parse((RUNTIME / 'robocasa_event_injection_streaming.py').read_text())
    wanted = {'_save_hdf5', '_write_string', '_json_default', '_load_episode'}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    namespace = dict(np=np, h5py=h5py, Path=Path, json=json, Any=object,
                     StreamingRGB=StreamingRGB, staged_hdf5=staged_hdf5,
                     SCHEMA_VERSION='rpcl_stage_b_event_v2')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<actual-export-functions>', 'exec'), namespace)
    return namespace


def fixture_full(path):
    n, e = 40, 15
    metadata = {
        'event': {'intervention_frame': e}, 'camera_name': 'fixture_camera',
        'episode_id': 'fixture',
        'generation_protocol_v2': {
            'version': VERSION, 'full_rollout_required': True,
            'injection_transition': e, 'execution_id': 'fixture',
            'test_contract_sha256': 'fixture',
            'plan': dict(event_transition=e, frame_start=e-8, frame_end_exclusive=e+9,
                         subtask_start=0, subtask_end_exclusive=n,
                         official_stage='place', official_subtask_name='FixturePickPlace'),
        },
    }
    labels = np.zeros(n-1); labels[e:e+16] = 1
    actual_reward = np.zeros(n); actual_done = np.zeros(n, dtype=bool)
    # A nominal success must not turn this disturbed failure into a success.
    source_reward = np.zeros(n); source_reward[-1] = 1
    source_done = np.zeros(n, dtype=bool); source_done[-1] = True
    export_functions()['_save_hdf5'](
        path=path, rgb=np.zeros((n, 8, 8, 3), dtype=np.uint8),
        state=np.zeros((n, 3)), action=np.zeros((n-1, 12)),
        embodied_state=np.zeros((n-1, 26)), timestamps=np.arange(n)*.05,
        source_native_times=.5+np.arange(n)*.05,
        runtime_sim_times=.5+np.arange(n)*.05,
        disturbance_labels=labels, verification_labels=labels,
        next_reward=actual_reward, next_done=actual_done,
        source_next_reward=source_reward, source_next_done=source_done,
        subtask_idx=np.zeros(n), subtask_stage=np.zeros(n), task_index=np.zeros(n),
        metadata=metadata, env_id='fixture', episode_id='fixture', task_name='FixtureTask',
        source='pretrain')


class ExportSemanticsIntegration(unittest.TestCase):
    def test_unknown_admission_or_proposed_val_is_not_a_formal_release(self):
        for split, scope, expected in [
            ('TRAIN','UNKNOWN','FORMAL_TRAIN_ADMISSION_NOT_ESTABLISHED'),
            ('VAL','VAL_PROBE','FORMAL_VAL_ASSIGNMENT_NOT_ESTABLISHED'),
        ]:
            result = validate_release({'identity':{'split':split,'scope':scope}})
            self.assertFalse(result['eligible'])
            self.assertIn(expected, result['blockers'])

    def test_actual_serializer_preserves_disturbed_result_and_separates_pending_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'full.hdf5'
            fixture_full(path)
            with h5py.File(path, 'r') as full:
                self.assertFalse(full['next.done'][-1])
                self.assertEqual(full['next.reward'][-1], 0)
                self.assertTrue(full['source_next.done'][-1])
                self.assertEqual(full['source_next.reward'][-1], 1)
                self.assertEqual(full['runtime_result_valid'][:].sum(), 39)
                self.assertFalse(full['runtime_result_valid'][-1])
                self.assertEqual(full['disturbance_labels'][:].sum(), 16)
                self.assertFalse(full['disturbance_supervision_valid'][:].any())
                self.assertFalse(full.attrs['training_release_eligible'])
                self.assertAlmostEqual(full['source_native_time'][0], .5)
                self.assertEqual(full['timestamps'][0], 0)
                np.testing.assert_array_equal(full['source_frame_index'][:], np.arange(40))

    def test_actual_source_loader_rejects_truncation_instead_of_shortening_episode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'data/chunk-000').mkdir(parents=True)
            (root/'data/chunk-000/episode_000000.parquet').touch()
            frame = SimpleNamespace(columns=['action'])
            frame.__len__ = lambda: 40
            class Table:
                columns = ['action']
                def __len__(self): return 40
                def __getitem__(self, key):
                    return SimpleNamespace(to_list=lambda: np.zeros((40,12)).tolist())
            namespace = export_functions()
            namespace['pd'] = SimpleNamespace(read_parquet=lambda _: Table())
            namespace['LU'] = SimpleNamespace(
                get_episode_states=lambda *_: np.zeros((39,3)),
                get_episode_actions=lambda *_: np.zeros((40,12)),
                get_episode_model_xml=lambda *_: '<mujoco/>',
                get_episode_meta=lambda *_: {})
            with self.assertRaisesRegex(ValueError, 'SOURCE_ARRAY_LENGTH_MISMATCH'):
                namespace['_load_episode'](root, 0)

    def test_actual_event_extractor_preserves_new_frame_and_transition_validity_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); full = root/'full.hdf5'; window = root/'window.hdf5'
            fixture_full(full)
            before = hashlib.sha256(full.read_bytes()).hexdigest()
            mapping = extract_window(full, window, evidence_only=True)
            self.assertEqual(mapping['num_frames'], 17)
            with h5py.File(window, 'r') as clip:
                self.assertEqual(len(clip['runtime_result_valid']), 17)
                self.assertEqual(len(clip['disturbance_supervision_valid']), 16)
                self.assertEqual(len(clip['source_native_time']), 17)
                np.testing.assert_array_equal(clip['source_frame_index'][:], np.arange(7,24))
                self.assertFalse(clip['disturbance_supervision_valid'][:].any())
            self.assertEqual(hashlib.sha256(full.read_bytes()).hexdigest(), before)

    def test_independent_structural_readback_rejects_fake_outcome_and_pending_mask(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'full.hdf5'; fixture_full(path)
            with h5py.File(path, 'r+') as full:
                full['runtime_result_valid'][-1] = True
            with self.assertRaisesRegex(ValueError, 'RUNTIME_RESULT_VALIDITY'):
                validated_contract(path, evidence_only=True)
            with h5py.File(path, 'r+') as full:
                full['runtime_result_valid'][-1] = False
                full['disturbance_supervision_valid'][15] = True
            with self.assertRaisesRegex(ValueError, 'PENDING_SUPERVISION'):
                validated_contract(path, evidence_only=True)

    def test_actual_postprocess_keeps_training_blocked_and_recovers_old_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); full = root/'full.hdf5'; fixture_full(full)
            artifact = {'path': str(full), 'sha256': hashlib.sha256(full.read_bytes()).hexdigest(),
                        'bytes': full.stat().st_size}
            done = {'rollout': {'full': artifact, 'journal': artifact},
                    'telemetry': {'telemetry': artifact, 'pi': artifact},
                    'window': {'window': artifact, 'mapping': artifact}, 'video': {'video': artifact}}
            spec = {'execution_id':'fixture', 'event':15, 'episode':0, 'family':'D3',
                    'source':{'task':'FixtureTask'},
                    'execution':{'reserved_bytes':0,'low_watermark_bytes':0}}
            out = root/'postprocess'; out.mkdir()
            paths, _ = execute_stage('pending_archive', spec, out, done)
            files = {'manifest': {'path': str(paths['manifest'])}}
            validate_stage('pending_archive', spec, files, done)
            record = json.loads(paths['manifest'].read_text())['disturbance_release']
            self.assertEqual(record['engineering']['full_completion'], 'PASS')
            self.assertTrue(record['boundaries']['engineering_window']['pass'])
            self.assertFalse(record['release_validation']['eligible'])
            self.assertEqual(record['supervision']['status'], 'PENDING')
            # Legacy pending-archive files remain valid engineering records.
            old = root/'old-manifest.json'
            old.write_text(json.dumps(pending_index(spec, done, include_release=False)))
            validate_stage('pending_archive', spec, {'manifest':{'path':str(old)}}, done)

    def test_completion_builder_cannot_overwrite_disturbance_or_an_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); full = root/'full.hdf5'; dest = root/'dest.hdf5'; fixture_full(full)
            dest.write_bytes(b'untouched-destination')
            source_before = full.read_bytes()
            kwargs = dict(spec=LabelSpec(),overwrite=True,temporal_window=8,stride=16,
                          report_boundary_key=None,report_loss_mode='last',report_positive_windows_per_segment=0)
            for target,in_place in [(full,True),(dest,False)]:
                with self.assertRaisesRegex(ValueError, 'DISTURBANCE_FULL_REQUIRES'):
                    _write_label_file(full,target,in_place=in_place,**kwargs)
            self.assertEqual(full.read_bytes(),source_before)
            self.assertEqual(dest.read_bytes(),b'untouched-destination')


if __name__ == '__main__':
    unittest.main()
