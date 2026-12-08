"""Pin the archived family proposal order, mutation semantics and span exclusions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase

import numpy as np

from evert_disturbance_v2.interventions import SpanRejected, d1_grasp_target, d2_receiver, d3_obstacle, d4_door


DIRECTIONS = (np.array([1., 0., 0.]), np.array([0., 1., 0.]))


class FamilyProposals(TestCase):
    def test_d1_contact_identity_margins_and_offsets(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'parent.parquet'
            path.write_bytes(b'parent')
            source = dict(root=tmp, parquet_path=path, states=np.arange(60)[:, None])
            args = ({'target': {2, 3}}, {7}, source, 4, 0, 60, DIRECTIONS)
            proposals = d1_grasp_target.propose([(20, {}), (22, {'other': 1, 'target': 2})], *args)
            expected = [(22 - margin, (distance * direction).tolist()) for margin in (5, 8, 12)
                        for distance in (.10, .07, .14) for direction in DIRECTIONS]
            self.assertEqual([(e, m['delta_xyz']) for e, _, m, _ in proposals], expected)
            for event, role, mutation, certificate in proposals:
                self.assertEqual((role, mutation['object_name']), ('target', 'target'))
                self.assertEqual(certificate['first_native_contact_frame'], 22)
                self.assertEqual(certificate['intervention_frame'], event)
                self.assertEqual(certificate['target_collision_geom_ids'], [2, 3])
            with self.assertRaisesRegex(SpanRejected, 'NO_NATIVE_GRIPPER_OBJECT_CONTACT'):
                d1_grasp_target.propose([], *args)

    def test_d2_release_context_and_ambiguous_recipient(self):
        names = ['held', 'plate', 'bowl']
        positions = np.array([[0., 0., .3], [.01, 0., .3], [.15, 0., .3]])
        env = NS(obj_body_id={k: i for i, k in enumerate(names)}, sim=NS(data=NS(body_xpos=positions)))
        cfgs = {k: {'info': {'groups_containing_sampled_obj': ['receptacle']}} for k in names}
        args = (env, cfgs, set(names), 'held', np.zeros(3))
        proposals = d2_receiver.propose(*args, 26, 25, 0, 60, DIRECTIONS)
        expected = [(18, 'plate', (distance * direction).tolist())
                    for distance in (.10, .07, .14) for direction in DIRECTIONS]
        self.assertEqual([(e, role, m['delta_xyz']) for e, role, m, _ in proposals], expected)
        self.assertIsNone(d2_receiver.propose(*args, 13, 25, 0, 60, DIRECTIONS))
        positions[2, 0] = .03
        with self.assertRaisesRegex(SpanRejected, 'AMBIGUOUS_OR_MISSING_MOVABLE_RECIPIENT'):
            d2_receiver.propose(*args, 26, 25, 0, 60, DIRECTIONS)

    def test_d3_places_existing_geometry_on_support_near_future_hand(self):
        model = NS(ngeom=2, geom_type=[1, 1], geom_contype=[1, 1], geom_conaffinity=[0, 0],
                   geom_size=np.array([[.01, .01, .02], [.3, .3, .125]]),
                   geom_id2name=['obstacle', 'counter_top'].__getitem__)
        data = NS(geom_xmat=np.tile(np.eye(3).ravel(), (2, 1)),
                  geom_xpos=np.array([[0., 0., .5], [.25, 0., .125]]),
                  site_xpos=np.zeros((1, 3)))
        def restore(frame):
            data.site_xpos[0, 0] = frame / 100
        env = NS(sim=NS(model=model, data=data, set_state_from_flattened=restore, forward=lambda: None))
        dep = NS(np=np, mujoco=NS(mjtGeom=NS(mjGEOM_MESH=7, mjGEOM_BOX=1)),
                 engine=NS(_object_pose=lambda env, role: (None, data.geom_xpos[0], None)))
        source = dict(states=list(range(50)))
        args = (env, dep, source, {'distr1': {}}, {'distr1': {0}})
        proposals = d3_obstacle.propose(*args, 'held', 12, 50, 0, 1, DIRECTIONS)
        expected = [np.r_[np.array([.20, 0.]) + radius * direction[:2], .25 - (.5 - .02)].tolist()
                    for radius in (.06, .12, .18) for direction in DIRECTIONS]
        self.assertEqual([(e, role, m['delta_xyz']) for e, role, m, _ in proposals],
                         [(12, 'distr1', delta) for delta in expected])
        with self.assertRaisesRegex(SpanRejected, 'NO_INDEPENDENT_DISTRACTOR_OR_HELD_OBJECT_PROOF'):
            d3_obstacle.propose(*args, None, 12, 50, 0, 1, DIRECTIONS)

    def test_d4_fixture_event_order_and_signed_hinge_targets(self):
        joints = ['cab_door', 'cab_door_2', 'other_door', 'cab_slide']
        model = NS(njnt=4, jnt_type=[1, 1, 1, 2], jnt_qposadr=range(4), joint_id2name=joints.__getitem__)
        data = NS(qpos=np.array([-.75, .5, 1., 2.]))
        frames = []
        env = NS(sim=NS(model=model, data=data, set_state_from_flattened=frames.append, forward=lambda: None))
        dep = NS(mujoco=NS(mjtJoint=NS(mjJNT_HINGE=1)))
        source = dict(states=list(range(60)), episode_meta={'fixture_refs': {'cab': 'cab'}})
        args = (env, dep, source, 'Task')
        proposals = d4_door.propose(*args, 'PlaceInCabinet', 24, 50)
        expected = [(e, j, [v * fraction]) for e in (24, 32, 32)
                    for j, v in [('cab_door', -.75), ('cab_door_2', .5)]
                    for fraction in (.35, .5, .65)]
        self.assertEqual(frames, [24, 32, 32])
        self.assertEqual([(e, role, m['post_qpos']) for e, role, m, _ in proposals], expected)
        with self.assertRaisesRegex(SpanRejected, 'PLACE_NOT_GROUNDED_TO_ACCESS_FIXTURE'):
            d4_door.propose(*args, 'PlaceOnTable', 24, 50)
