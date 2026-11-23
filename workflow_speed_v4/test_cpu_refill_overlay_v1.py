import ast
import unittest
from pathlib import Path
from cpu_refill_overlay_v1 import allow_approved_source, transform_source


class CPURefillWorkflow(unittest.TestCase):
    def test_only_q9_train_under_100_can_resume_approved_source(self):
        owners = {'LoadDishwasher': {'family': 'D1', 'split': 'TRAIN'},
                  'FreshProduceOrganization': {'family': 'D1', 'split': 'VAL'}}
        approved = {'D1': dict.fromkeys(owners, {})}
        self.assertFalse(allow_approved_source('D1','LoadDishwasher',owners,approved,{('D1','LoadDishwasher'):4}))
        self.assertTrue(allow_approved_source('D1','LoadDishwasher',owners,approved,{('D1','LoadDishwasher'):0}))
        self.assertFalse(allow_approved_source('D1','LoadDishwasher',owners,approved,{('D1','LoadDishwasher'):100}))
        self.assertFalse(allow_approved_source('D1','FreshProduceOrganization',owners,approved,{('D1','FreshProduceOrganization'):0}))
        self.assertFalse(allow_approved_source('D1','KettleBoiling',owners,approved,{('D1','KettleBoiling'):0}))

    def test_wrong_family_and_missing_count_fail_closed(self):
        owners={'LoadDishwasher': ('D1','TRAIN')};approved={'D1':{'LoadDishwasher':{}}}
        self.assertFalse(allow_approved_source('D2','LoadDishwasher',owners,approved,{('D2','LoadDishwasher'):1}))
        self.assertFalse(allow_approved_source('D1','LoadDishwasher',owners,approved,{}))

    def test_actual_original_cpu_step_single_control_delta(self):
        text=Path(__file__).with_name('ORIGINAL_RESIDENT_V11.py.txt').read_text()
        source=ast.get_source_segment(text,next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='cpu_step'))
        original, changed=transform_source(source)
        old=next(n for n in ast.walk(original)if isinstance(n,ast.If)and ast.unparse(n.test)=="task in read(SERVICE / 'quota.json')['approved_tasks'].get(family, {})")
        new=next(n for n in ast.walk(changed)if isinstance(n,ast.If)and isinstance(n.test,ast.BoolOp)and '_approved_cpu_source_allowed' in ast.unparse(n.test))
        new.test=old.test
        self.assertEqual(ast.dump(original,include_attributes=False),ast.dump(changed,include_attributes=False))

    def test_changed_original_control_is_refused(self):
        with self.assertRaises(ValueError):transform_source('def cpu_step():\n return None\n')


if __name__=='__main__':unittest.main()
