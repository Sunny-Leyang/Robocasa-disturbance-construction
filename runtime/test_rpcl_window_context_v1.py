import copy
import unittest
from rpcl_window_context_v1 import validate_window_context


def fixture():
    return dict(origin='ACTUAL_DATASET_WINDOWS', sample_period=.05,
                execution_id='synthetic-test-only', full_sha256='a'*64,
                timestamp_tolerance=1e-9, source_mapping_sha256='a'*64,
                allowed_stages=['place'], windows=[dict(start=0, end=8)],
                frames=[dict(episode='synthetic', subtask=0, control_stage='place',
                             camera='right', source_frame=i, timestamp=i*.05)
                        for i in range(10)])


class WindowContextTests(unittest.TestCase):
    def test_legal_window_has_nine_frames(self):
        self.assertEqual(validate_window_context(fixture())['windows'], 1)

    def test_each_boundary_including_terminal_endpoint(self):
        for field, value in [('episode','other'), ('subtask',1),
                             ('control_stage','pick'), ('camera','left')]:
            for index in (1, 8):
                with self.subTest(field=field, index=index):
                    item=fixture(); item['frames'][index][field]=value
                    with self.assertRaisesRegex(ValueError, 'WINDOW_CROSSES_' + field.upper()):
                        validate_window_context(item)

    def test_bad_clocks_cannot_be_approvals(self):
        for value in (0, .3, .45, float('nan'), float('inf')):
            with self.subTest(value=value):
                item=fixture(); item['frames'][8]['timestamp']=value
                with self.assertRaises(ValueError): validate_window_context(item)

    def test_frame_gap_rejected_even_when_timestamps_are_regular(self):
        item=fixture();item['frames'][8]['source_frame']=9
        with self.assertRaisesRegex(ValueError,'NONCONTIGUOUS'):validate_window_context(item)

    def test_empty_unknown_or_absent_identity_is_not_constant_valid_identity(self):
        for value in (None, '', 'UNKNOWN', True):
            item=fixture()
            for frame in item['frames']:frame['camera']=value
            with self.assertRaisesRegex(ValueError,'MISSING_FRAME_CAMERA'):validate_window_context(item)

    def test_bounds_and_empty_index_rejected(self):
        for windows in ([], [dict(start=-1,end=7)], [dict(start=2,end=10)]):
            item=fixture();item['windows']=windows
            with self.assertRaises(ValueError):validate_window_context(item)

    def test_no_estimated_clock_or_missing_mapping(self):
        for key in ('sample_period','timestamp_tolerance','source_mapping_sha256','origin'):
            item=fixture();del item[key]
            with self.assertRaises(ValueError):validate_window_context(item)

    def test_does_not_mutate_input_or_label_outside_windows(self):
        item=fixture();item['frames'][9]['camera']='other'; original=copy.deepcopy(item)
        validate_window_context(item);self.assertEqual(item,original)

    def test_release_gate_rechecks_context_not_a_pass_flag(self):
        from disturbance_release_contract_v1 import validate_release
        item={'supervision':{'status':'APPROVED','realized_window_context':fixture()},
              'identity':{'execution_id':'synthetic-test-only','full_sha256':'a'*64},
              'media_provenance':{'disturbed_render':{'camera':'right'}}}
        self.assertFalse(any(b.startswith('REALIZED_WINDOW_CONTEXT:') for b in validate_release(item)['blockers']))
        item['supervision']['realized_window_context']['frames'][8]['camera']='other'
        self.assertIn('REALIZED_WINDOW_CONTEXT:WINDOW_CROSSES_CAMERA',validate_release(item)['blockers'])

    def test_other_full_context_cannot_authorize_this_full(self):
        from disturbance_release_contract_v1 import validate_release
        item={'supervision':{'realized_window_context':fixture()},
              'identity':{'execution_id':'other-full','full_sha256':'a'*64}}
        self.assertIn('REALIZED_WINDOW_CONTEXT:WINDOW_FULL_IDENTITY_MISMATCH',
                      validate_release(item)['blockers'])

    def test_approved_flag_cannot_substitute_for_three_temporal_records(self):
        from disturbance_release_contract_v1 import validate_release
        item={'supervision':{'status':'APPROVED'},'boundaries':{'transition_count':70}}
        blockers=validate_release(item)['blockers']
        for name in ('injection_transition','first_visible_transition','positive_end_transition'):
            self.assertIn('TEMPORAL_EVIDENCE_MISSING_OR_INVALID:'+name,blockers)

    def test_terminal_frame_boolean_and_nan_are_not_transition_indices(self):
        from disturbance_release_contract_v1 import validate_release
        for value in (70, True, float('nan')):
            item={'boundaries':{'transition_count':70},'supervision':{'temporal_evidence':{
                'first_visible_transition':{'transition':value,'status':'VERIFIED',
                    'evidence_path':'/SYNTHETIC_ONLY','evidence_sha256':'a'*64}}}}
            self.assertIn('TEMPORAL_EVIDENCE_MISSING_OR_INVALID:first_visible_transition',
                          validate_release(item)['blockers'])


if __name__=='__main__':unittest.main()
