import unittest,types,symtable
from publication_authority_binding_v1 import bind_source_authority
class PublicationAuthorityScopeTests(unittest.TestCase):
 def fixture(self):return "control={'authority':'predecessor'}\noriginal.verify_backend_release(control)\ndef main():\n value=control['authority']\n return original.initialize(control),value\n"
 def test_original_verification_precedes_successor_and_main_reads_global(self):
  calls=[];pin=dict(path='successor.py',sha256='a'*64);source=bind_source_authority(self.fixture(),pin);stub=types.SimpleNamespace(verify_backend_release=lambda c:calls.append(c['authority']),initialize=lambda c:c['authority']);ns=dict(original=stub);exec(compile(source,'real_global_binding_regression','exec'),ns);self.assertEqual(ns['main'](),(pin,pin));self.assertEqual(calls,['predecessor']);st=symtable.symtable(source,'binding.py','exec');self.assertFalse(next(x for x in st.get_children()if x.get_name()=='main').lookup('control').is_local())
 def test_local_release_anchor_is_rejected(self):
  with self.assertRaises(ValueError):bind_source_authority('def main():\n original.verify_backend_release(control)\n',dict(path='a',sha256='a'*64))
 def test_missing_or_duplicate_anchor_is_rejected(self):
  for s in ['x=1',self.fixture()+"\noriginal.verify_backend_release(control)"]:
   with self.assertRaises(ValueError):bind_source_authority(s,dict(path='a',sha256='a'*64))
if __name__=='__main__':unittest.main()
