import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np
from cpu_candidate_search_v1 import legal_events, fingerprint
from cpu_candidate_search_v1 import d3_alcohol, d4_washing, d4_stackcans, supplier


def alcohol_parent(n_near=30):
    T = 140
    stages = ["navigate"] * 20 + ["place"] * 80 + ["done"] * 40
    names = ["Nav"] * 20 + ["PickPlaceCabinetToDining"] * 80 + ["done"] * 40
    subs = [0] * 20 + [3] * 80 + [9] * 40
    langs = [""] * 20 + ["place the liquor on the dining counter"] * 80 + ["done"] * 40
    eef = np.tile([0.0, 0.0, 1.0], (T, 1)).astype(float)
    eef[28:28 + n_near] = [0.1, 0.0, 1.0]  # 0.1 m from anchor bbox below
    return dict(family="D3", episode=17, parent_source_id="parent17",
                stages=stages, names=names, subtasks=subs, languages=langs,
                eef=eef, anchor_bbox=([0.2, -0.1, 0.9], [0.4, 0.1, 1.1]),
                obstacle_body="distr_counter_main",
                obstacle_bbox=([1.0, 1.0, 0.9], [1.2, 1.2, 1.1]),
                support_bbox_xy=([0.0, 0.0], [3.0, 3.0]),
                other_bboxes=[([2.5, 2.5, 0.9], [2.7, 2.7, 1.1])],
                source_files={"a": "0" * 64})


def washing_parent():
    T = 140
    stages = ["navigate"] * 20 + ["place"] * 80 + ["done"] * 40
    names = ["Nav"] * 20 + ["PickPlaceSinkToCabinet"] * 80 + ["done"] * 40
    subs = [0] * 20 + [2] * 80 + [9] * 40
    langs = [""] * 20 + ["place the soap dispenser in the cabinet"] * 80 + ["done"] * 40
    return dict(family="D4", episode=37, parent_source_id="parent37",
                stages=stages, names=names, subtasks=subs, languages=langs,
                door_angle=[-1.4] * T, door_joint="cab_leftdoorhinge",
                access_joint="cab_leftdoorhinge", door_side="left",
                door_body="cab_hingedoor", source_joint_verified=True,
                door_aabb_at=lambda a: ([float(a), 0.0, 0.0], [float(a) + 0.1, 0.2, 0.5]),
                held_bboxes=[([1.0, 0.0, 0.0], [1.2, 0.2, 0.5])],
                source_files={"a": "0" * 64})


class Core(unittest.TestCase):
    def test_legal_events_exhaustive_window(self):
        p = alcohol_parent()
        ev, spans = legal_events(p["stages"], p["names"], p["subtasks"], "D3")
        self.assertEqual(ev, list(range(28, 92)))  # span [20,100), 8/8 window
        self.assertIn((20, 100), spans)

    def test_stage_not_allowed_excluded(self):
        p = alcohol_parent()
        ev, _ = legal_events(p["stages"], p["names"], p["subtasks"], "D3")
        self.assertTrue(all(p["stages"][e] == "place" for e in ev))


class Alcohol(unittest.TestCase):
    def test_exhaustive_beyond_sampled_12(self):
        # Old scanner sampled <=12 near events; feasible events exist at rank >12.
        c, rej = d3_alcohol.generate(alcohol_parent(30))
        self.assertGreater(len({x["event"] for x in c}), 12)

    def test_deterministic_and_fingerprint_stable(self):
        a, _ = d3_alcohol.generate(alcohol_parent())
        b, _ = d3_alcohol.generate(alcohol_parent())
        self.assertEqual([x["proposal_fingerprint"] for x in a],
                         [x["proposal_fingerprint"] for x in b])
        self.assertEqual(a[0]["proposal_fingerprint"],
                         fingerprint("D3", "AlcoholServingPrep", "parent17", a[0]["event"],
                                     "distr_counter_main", a[0]["candidate_intervention"], {"a": "0" * 64}))

    def test_thresholds_not_weakened(self):
        p = alcohol_parent()
        p["other_bboxes"] = [([1.21, 1.0, 0.9], [1.4, 1.2, 1.1])]  # 10mm from obstacle
        c, rej = d3_alcohol.generate(p)
        self.assertTrue(any(r["reason"] == "AABB_GAP_LT_25MM" for r in rej.rows))
        p2 = alcohol_parent(); p2["support_bbox_xy"] = ([1.1, 1.1], [3.0, 3.0])
        _, rej2 = d3_alcohol.generate(p2)
        self.assertTrue(any(r["reason"] == "SUPPORT_MARGIN_LT_25MM" for r in rej2.rows))

    def test_exhausted_skipped_not_retried(self):
        c, _ = d3_alcohol.generate(alcohol_parent())
        fp = c[0]["proposal_fingerprint"]
        c2, rej = d3_alcohol.generate(alcohol_parent(), exhausted_fingerprints={fp})
        self.assertNotIn(fp, [x["proposal_fingerprint"] for x in c2])
        self.assertTrue(any(r["reason"] == "EXHAUSTED_FINGERPRINT_SKIPPED" for r in rej.rows))


class Washing(unittest.TestCase):
    def test_half_angle_exact_and_safest_ranked(self):
        c, rej = d4_washing.generate(washing_parent())
        self.assertTrue(c)
        self.assertTrue(all(abs(x["candidate_intervention"]["target_angle_rad"]
                                - x["candidate_intervention"]["start_angle_rad"] * .5) < 1e-12 for x in c))
        self.assertEqual(c[0]["geometry_evidence"]["sweep_samples"], 65)

    def test_unverified_door_fails_closed(self):
        p = washing_parent(); p["source_joint_verified"] = False
        c, rej = d4_washing.generate(p)
        self.assertEqual(c, [])
        self.assertEqual(rej.rows[0]["reason"], "D4_UNVERIFIED_SINGLE_DOOR_VARIANT")

    def test_penetrating_sweep_rejected(self):
        p = washing_parent(); p["held_bboxes"] = [([-1.35, 0.0, 0.0], [-1.2, 0.2, 0.5])]
        c, rej = d4_washing.generate(p)
        self.assertEqual(c, [])
        self.assertTrue(any(r["reason"] == "WASHING_EXISTING_SWEEP_SAFETY" for r in rej.rows))


class StackCans(unittest.TestCase):
    def base(self):
        p = alcohol_parent()
        return dict(family="D4", episode=75, parent_source_id="parent75",
                    stages=p["stages"], names=["Stack"] * 140, subtasks=p["subtasks"],
                    n_cans=3, base_can_supported=True, base_can_tilt_deg=5.0,
                    pick_can_clearance_m=0.05, pick_can_supported=True,
                    door_body="can_main", source_files={"a": "0" * 64})

    def test_no_predicate_fails_closed_no_invention(self):
        c, rej = d4_stackcans.generate(self.base())
        self.assertEqual(c, [])
        self.assertEqual(rej.rows[-1]["reason"], "REQUIRES_TASK_SPECIFIC_PREDICATE")

    def test_recipe_thresholds(self):
        p = self.base(); p["base_can_tilt_deg"] = 15.1
        c, rej = d4_stackcans.generate(p, predicate=lambda *_: {"joint_value": 0.0})
        self.assertEqual(c, [])
        self.assertIn("BASE_CAN_TILTED", [r["reason"] for r in rej.rows])

    def test_with_approved_predicate_emits(self):
        c, _ = d4_stackcans.generate(self.base(), predicate=lambda p, e: {"joint_value": -0.7})
        self.assertTrue(c)


class Supplier(unittest.TestCase):
    def test_generate_all_deterministic(self):
        inp = {"AlcoholServingPrep": [alcohol_parent()], "ReturnWashingSupplies": [washing_parent()]}
        a = supplier.generate_all(inp); b = supplier.generate_all(inp)
        self.assertEqual([x["proposal_fingerprint"] for x in a["candidates"]],
                         [x["proposal_fingerprint"] for x in b["candidates"]])
        self.assertIn("by_reason_total", a["rejection_statistics"])


if __name__ == "__main__":
    unittest.main()

from cpu_candidate_search_v1.stackcans_predicate import access_predicate

class StackPredicate(unittest.TestCase):
    def parent(self, angle=-1.55, gap=0.05):
        return {"pick_segment": {"stage": "pick", "language": "pick up a can in the open cabinet"},
                "cans_inside_cabinet": True,
                "doors": [{"joint": "cab_leftdoorhinge", "side": "left", "start_angle_rad": angle,
                           "sweep_min_gap_m": gap, "new_penetrations": []},
                          {"joint": "cab_rightdoorhinge", "side": "right", "start_angle_rad": 1.50,
                           "sweep_min_gap_m": gap, "new_penetrations": []}]}
    def test_open_cabinet_half_close_safest_door(self):
        iv = access_predicate(self.parent(), 10)
        self.assertEqual(iv["joint"], "cab_leftdoorhinge")
        self.assertAlmostEqual(iv["target_angle_rad"], -0.775)
    def test_closed_door_or_unsafe_sweep_rejected(self):
        p=self.parent(angle=-0.5); p["doors"][1]["start_angle_rad"]=0.4
        self.assertIsNone(access_predicate(p, 10))
        self.assertIsNone(access_predicate(self.parent(gap=0.024), 10))
