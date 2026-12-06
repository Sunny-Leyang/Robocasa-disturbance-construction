import copy
import unittest
from branch_window_provenance_v1 import validate_branch_windows


class BranchWindowTests(unittest.TestCase):
    def setUp(self):
        self.provenance = dict(schema='RPCL_EXPERIMENTAL_BRANCH_PROVENANCE/1',
            execution_mode='SOURCE_STATE_BRANCH', artifact_kind='SIMULATED_SUFFIX',
            historical_prefix_simulated=False, simulation_start_source_frame=8,
            seam_after_source_frame=7, execution_id='SYNTHETIC_BRANCH',
            canonical_parent='a'*64, source_mapping_sha256='b'*64)
        frames = [dict(episode=6, subtask=1, control_stage='place', camera='fixture',
            source_frame=i, timestamp=i*.05,
            execution_origin='OFFICIAL_PREFIX_REFERENCE' if i < 8 else 'SIMULATED_BRANCH',
            branch_execution_id='SYNTHETIC_BRANCH' if i >= 8 else None) for i in range(25)]
        self.context = dict(origin='ACTUAL_DATASET_WINDOWS', frames=frames,
            windows=[dict(start=8,end=16)], sample_period=.05, timestamp_tolerance=1e-8,
            allowed_stages=['place'], canonical_parent='a'*64,
            source_mapping_sha256='b'*64, execution_id='SYNTHETIC_BRANCH')

    def test_suffix_window_never_grants_full_or_labels(self):
        result = validate_branch_windows(self.context, self.provenance)
        self.assertFalse(result['genuine_full'])
        self.assertFalse(result['release_granted'])
        self.assertFalse(result['labels_created'])

    def test_every_eight_transition_window_crossing_seam_is_rejected(self):
        for start in range(8):
            context = copy.deepcopy(self.context)
            context['windows'] = [dict(start=start,end=start+8)]
            with self.subTest(start=start), self.assertRaisesRegex(ValueError, 'CROSSES_REFERENCE_BRANCH_SEAM'):
                validate_branch_windows(context, self.provenance)

    def test_full_and_reconstructed_prefix_claims_rejected(self):
        for key, value in [('artifact_kind','GENUINE_FULL'),('historical_prefix_simulated',True)]:
            p = dict(self.provenance, **{key:value})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'CANNOT_CLAIM_GENUINE_FULL'):
                validate_branch_windows(self.context, p)

    def test_missing_origin_or_another_execution_rejected(self):
        for change, message in [({'execution_origin':None},'FRAME_EXECUTION_ORIGIN_REQUIRED'),
                                ({'branch_execution_id':'OTHER'},'ANOTHER_BRANCH')]:
            c = copy.deepcopy(self.context); c['frames'][8].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                validate_branch_windows(c, self.provenance)

    def test_existing_subtask_and_clock_gates_still_apply(self):
        for change, message in [({'subtask':2},'CROSSES_SUBTASK'),
                                ({'timestamp':9.},'TIMESTAMP_GRID')]:
            c = copy.deepcopy(self.context);c['frames'][12].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError,message):
                validate_branch_windows(c,self.provenance)

    def test_parent_and_mapping_binding_changes_rejected(self):
        for key in ['canonical_parent','source_mapping_sha256']:
            c = dict(self.context, **{key:'c'*64})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'BINDING_CHANGED'):
                validate_branch_windows(c,self.provenance)

    def test_frame_origin_on_wrong_side_is_rejected(self):
        c = copy.deepcopy(self.context);c['frames'][7]['execution_origin']='SIMULATED_BRANCH'
        with self.assertRaisesRegex(ValueError,'WRONG_SIDE_OF_SEAM'):
            validate_branch_windows(c,self.provenance)


if __name__ == '__main__':
    unittest.main()
