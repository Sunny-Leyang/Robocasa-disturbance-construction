import tempfile, unittest
from pathlib import Path
from branch_output_namespace_v1 import validate_output_namespace

class OutputBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.spec = dict(family='D3', task='AlcoholServingPrep', episode=69, event=1835)
        self.job = dict(self.spec, source=dict(task='AlcoholServingPrep'),
                        physical_contract=dict(family='D3'), output=str(self.root/'D3'/'sample'/'full_attempt_02'))
    def test_correct_family(self):
        self.assertEqual(validate_output_namespace(self.job,self.spec,root=self.root),Path(self.job['output']).resolve())
    def test_actual_alcohol_d1_binding_is_rejected(self):
        self.job['output']=str(self.root/'D1'/'AlcoholServingPrep_ep000069_event1835'/'full_attempt_01')
        with self.assertRaisesRegex(ValueError,'OUTPUT_FAMILY_NAMESPACE_MISMATCH'):
            validate_output_namespace(self.job,self.spec,root=self.root)
    def test_all_other_family_bindings_rejected(self):
        for family in ('D1','D2','D4'):
            with self.subTest(family=family):
                self.job['output']=str(self.root/family/'sample')
                with self.assertRaises(ValueError):validate_output_namespace(self.job,self.spec,root=self.root)
    def test_lexical_traversal_rejected(self):
        self.job['output']=str(self.root/'D3'/'..'/'D3'/'sample')
        with self.assertRaises(ValueError):validate_output_namespace(self.job,self.spec,root=self.root)
    def test_symlink_escape_rejected(self):
        (self.root/'D3').mkdir();(self.root/'D1').mkdir()
        (self.root/'D3'/'sample').symlink_to(self.root/'D1',target_is_directory=True)
        with self.assertRaises(ValueError):validate_output_namespace(self.job,self.spec,root=self.root)
    def test_spec_identity_and_physical_family_checked(self):
        for key,value in [('event',1836),('family','D1')]:
            with self.subTest(key=key):
                bad=dict(self.spec,**{key:value})
                with self.assertRaises(ValueError):validate_output_namespace(self.job,bad,root=self.root)
        self.job['physical_contract']['family']='D1'
        with self.assertRaises(ValueError):validate_output_namespace(self.job,self.spec,root=self.root)

if __name__=='__main__':unittest.main()
