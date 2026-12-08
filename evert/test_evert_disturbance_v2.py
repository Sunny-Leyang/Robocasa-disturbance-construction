"""Meaningful regressions for new quality units, support union and safe cache reuse."""
from pathlib import Path
import tempfile,unittest,sys
sys.path.insert(0,str(Path(__file__).parent))
from evert_disturbance_v2.geometry import rectangle_covered
from evert_disturbance_v2.quality import fidelity_failures,contact_limit
from evert_disturbance_v2.common import sha


class V2QualityTests(unittest.TestCase):
    def test_cabinet_stack_name_requires_official_task_fixture_and_instruction(self):
        from evert_disturbance_v2.discovery import access_subtask_is_grounded
        meta=dict(fixture_refs={'cab':'hingecabinet_2'},lang='Stack two cans in the cabinet.')
        self.assertTrue(access_subtask_is_grounded('StackCans','StackCan',meta))
        self.assertFalse(access_subtask_is_grounded('OtherTask','StackCan',meta))
        self.assertFalse(access_subtask_is_grounded('StackCans','StackCan',dict(meta,fixture_refs={})))
        self.assertFalse(access_subtask_is_grounded('StackCans','StackCan',dict(meta,lang='Stack on a table.')))

    def test_coplanar_support_union_accepts_seam_but_not_gap_or_hole(self):
        self.assertTrue(rectangle_covered((0,0,2,1),[(0,0,1,1),(1,0,2,1)]))
        self.assertFalse(rectangle_covered((0,0,2,1),[(0,0,.99,1),(1,0,2,1)]))
        self.assertFalse(rectangle_covered((0,0,2,1),[(0,0,1,1),(1,0,2,.99)]))

    def test_raw_state_norm_is_diagnostic_and_bad_physics_still_rejects(self):
        config=dict(max_body_position_error_m=.01,max_eef_position_error_m=.01,
            max_body_rotation_error_rad=.087,max_robot_joint_position_error_rad=.05,
            max_linear_velocity_error_mps=.2,max_angular_velocity_error_radps=1.)
        good=dict(state_l2=.93,max_body_position_error_m=.0016,max_eef_position_error_m=.0008,
            max_body_rotation_error_rad=.012,max_robot_joint_position_error_rad=.001,
            max_linear_velocity_error_mps=.084,max_angular_velocity_error_radps=.73)
        self.assertEqual(fidelity_failures(good,config),[])
        bad=dict(good,max_body_position_error_m=.012,max_body_rotation_error_rad=.115)
        self.assertEqual(set(fidelity_failures(bad,config)),{'NOMINAL_BODY_POSITION_EXCEEDED','NOMINAL_BODY_ROTATION_EXCEEDED'})
        self.assertIn('NOMINAL_LINEAR_VELOCITY_EXCEEDED',fidelity_failures(dict(good,max_linear_velocity_error_mps=.5),config))

    def test_native_pair_contact_is_bounded_not_blanket_relaxation(self):
        config=dict(gripper_contact_hard_cap_m=.003,native_contact_slack_m=.0005)
        names=['gripper0_finger_collision','bowl_g2']
        self.assertAlmostEqual(contact_limit(names,.0018,config),.0023)
        self.assertAlmostEqual(contact_limit(names,.02,config),.003)
        self.assertAlmostEqual(contact_limit(names,0.,config),.001)

    def test_sha_cache_invalidates_same_size_content_update(self):
        import os
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source';p.write_bytes(b'aa')
            with patch.dict(os.environ,{'EVERT_V2_CACHE_ROOT':str(Path(d)/'cache')}):
                first=sha(p);self.assertEqual(first,sha(p));p.write_bytes(b'bb');self.assertNotEqual(first,sha(p))


if __name__=='__main__':unittest.main()
