import copy
import json
from pathlib import Path
import unittest
from rpcl_stageb_targets_v1 import validate_targets


class TargetsTests(unittest.TestCase):
    def setUp(self):
        self.config=json.loads((Path(__file__).parents[1]/'configs/stageb_800_targets.v1.json').read_text())

    def test_current_requested_target(self):
        self.assertEqual(validate_targets(self.config)['task_count'],24)

    def test_old_2400_quota_cannot_pass(self):
        self.config['total']=2400
        with self.assertRaisesRegex(ValueError,'800'):validate_targets(self.config)

    def test_engineering_count_cannot_be_injection_count(self):
        self.config['measure']='engineering_full'
        with self.assertRaisesRegex(ValueError,'INJECTION'):validate_targets(self.config)

    def test_same_task_duplicate_even_in_same_family_rejected(self):
        self.config['task_assignments'][1]=copy.deepcopy(self.config['task_assignments'][0])
        with self.assertRaisesRegex(ValueError,'UNIQUE'):validate_targets(self.config)

    def test_stackbowls_cannot_move_to_d1(self):
        rows=self.config['task_assignments']
        stack=next(r for r in rows if r['task']=='StackBowlsCabinet')
        other=next(r for r in rows if r['family']=='D1' and r['split']==stack['split'])
        stack['family'],other['family']=other['family'],stack['family']
        with self.assertRaisesRegex(ValueError,'D4_ONLY'):validate_targets(self.config)

    def test_split_distribution_and_gpu_worker_limit(self):
        for key,value in [('gpu_workers',2),('missing_first_full_priority',False)]:
            with self.subTest(key=key):
                item=copy.deepcopy(self.config);item[key]=value
                with self.assertRaises(ValueError):validate_targets(item)
        self.config['task_assignments'][0]['split']='VAL'
        with self.assertRaisesRegex(ValueError,'FIVE_TRAIN'):validate_targets(self.config)


if __name__=='__main__':unittest.main()
