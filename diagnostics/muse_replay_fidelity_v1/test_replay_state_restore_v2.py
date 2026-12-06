"""Focused regression tests for replay_state_restore_v2 (pure-logic, run anywhere)."""
import os, sys, unittest
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from replay_state_restore_v2 import restore_full_state


class FakeData:
    def __init__(self, nq=3, nv=3, nu=2, na=2):
        self.qpos = np.zeros(nq); self.qvel = np.zeros(nv)
        self.qacc = np.array([0.1, 0.2, 0.3]); self.qacc_warmstart = np.zeros(nv)
        self.ctrl = np.zeros(nu); self.act = np.zeros(na); self.time = 0.0


class FakeSim:
    def __init__(self):
        self.data = FakeData()
    def set_state_from_flattened(self, flat):
        self.data.time = float(flat[0])
        nq = len(self.data.qpos)
        self.data.qpos[:] = flat[1:1 + nq]; self.data.qvel[:] = flat[1 + nq:]
    def forward(self):
        pass


class FakeCtrl:
    def __init__(self): self.reset_calls = 0
    def reset(self): self.reset_calls += 1


class FakeEnv:
    def __init__(self):
        self.sim = FakeSim()
        self.robots = [type('R', (), {'name': 'r0', 'controller': FakeCtrl()})()]
        self.pre_action_calls = []
    def _pre_action(self, action, policy_step=False):
        self.pre_action_calls.append((np.array(action), policy_step))
        self.sim.data.ctrl[:] = [action[0], action[1]]
        self.sim.data.act[:] = [0.5, 0.5]
        self.sim.data.qpos[:] += 99.0  # prove physics state is re-asserted after


class TestRestore(unittest.TestCase):
    def setUp(self):
        self.flat = np.array([1.5, 1., 2., 3., 0.1, 0.2, 0.3])
        self.init = dict(states=self.flat)

    def test_physics_state_bit_identical_after_warm(self):
        env = FakeEnv()
        restore_full_state(env, self.init, first_action=np.array([0.7, -0.2]))
        np.testing.assert_array_equal(env.sim.data.qpos, [1., 2., 3.])
        np.testing.assert_array_equal(env.sim.data.qvel, [0.1, 0.2, 0.3])
        self.assertEqual(env.sim.data.time, 1.5)

    def test_ctrl_act_and_warmstart_populated(self):
        env = FakeEnv()
        applied = restore_full_state(env, self.init, first_action=np.array([0.7, -0.2]))
        np.testing.assert_array_equal(env.sim.data.ctrl, [0.7, -0.2])
        np.testing.assert_array_equal(env.sim.data.act, [0.5, 0.5])
        np.testing.assert_array_equal(env.sim.data.qacc_warmstart, env.sim.data.qacc)
        self.assertTrue(applied['ctrl_warm'])

    def test_controller_synced_and_no_future_state_used(self):
        env = FakeEnv()
        restore_full_state(env, self.init, first_action=np.array([0.0, 0.0]))
        self.assertEqual(env.robots[0].controller.reset_calls, 1)
        # only the recorded first action reached the controller, exactly once
        self.assertEqual(len(env.pre_action_calls), 1)
        self.assertTrue(env.pre_action_calls[0][1])

    def test_ablation_disables_warm(self):
        os.environ['RPCL_RESTORE_ABLATE'] = 'no_ctrl_warm,no_warmstart'
        try:
            env = FakeEnv()
            applied = restore_full_state(env, self.init, first_action=np.array([1., 1.]))
            self.assertEqual(env.pre_action_calls, [])
            np.testing.assert_array_equal(env.sim.data.qacc_warmstart, np.zeros(3))
            self.assertNotIn('ctrl_warm', applied)
        finally:
            del os.environ['RPCL_RESTORE_ABLATE']


if __name__ == '__main__':
    unittest.main(verbosity=2)
