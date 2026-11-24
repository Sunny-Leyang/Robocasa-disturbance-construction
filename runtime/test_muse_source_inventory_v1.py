import copy,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path

# Use the captured Muse adapter as-is, including its exception class/delegation.
base=types.ModuleType('source_adapters')
exec((Path(__file__).parents[1]/'muse_base/source_adapters.original.py.txt').read_text(),base.__dict__)
sys.modules['source_adapters']=base
from muse_source_inventory_v1 import AdapterError,inventory_bound

class OfficialRawInventory(unittest.TestCase):
 def fixture(self,directory):
  root=Path(directory)/'lerobot';(root/'extras').mkdir(parents=True);(root/'meta').mkdir()
  (root/'extras/dataset_meta.json').write_text(json.dumps({'env_args':{'env_name':'StackCans','env_kwargs':{'obj_instance_split':'pretrain'}}}))
  (root/'meta/episodes.jsonl').write_text(json.dumps({'episode_index':0,'length':9})+'\n')
  (root/'data/chunk-000').mkdir(parents=True);(root/'data/chunk-000/episode_000000.parquet').write_bytes(b'SYNTHETIC_MEMBERSHIP_FIXTURE')
  parent=root/'extras/episode_000000';parent.mkdir()
  for n in('states.npz','model.xml.gz','ep_meta.json'):(parent/n).write_bytes(b'SYNTHETIC_FIXTURE')
  proof=Path(directory)/'proof.json';proof.write_text(json.dumps(dict(status='OFFICIAL_SOURCE_SIZE_SHA_PRETRAIN_READBACK_PASS',task='StackCans',official_registry_key='pretrain/composite/StackCans/20250731/lerobot.tar',sha256='a'*64,raw_source_root=str(root))))
  sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
  return dict(task='StackCans',family='D4',split='TRAIN',root=str(root),official_registry_path='v1.0/pretrain/composite/StackCans/20250731',proof_kind='official_archive',archive_sha256='a'*64,proof={'path':str(proof),'sha256':sha(proof)},anchor_files={'extras/dataset_meta.json':sha(root/'extras/dataset_meta.json'),'meta/episodes.jsonl':sha(root/'meta/episodes.jsonl')})
 def run_inventory(self,binding,reader=lambda p:([0]*9,list(range(9))),limit=20):
  return inventory_bound(binding,limit=limit,membership_reader=reader,canonical_parent=lambda rel,ep:'fixture-canonical-parent')
 def test_official_raw_inventory_does_not_require_a_pretrain24_hdf5_tree(self):
  with tempfile.TemporaryDirectory()as d:
   result=self.run_inventory(self.fixture(d));p=result['parents'][0]
   self.assertEqual(p['episode_index'],0);self.assertTrue(p['source_parquet'].endswith('.parquet'));self.assertFalse(result['physical_pass_inferred'])
 def test_other_episode_or_discontinuous_frames_rejected(self):
  for reader in(lambda p:([1]*9,list(range(9))),lambda p:([0]*9,[0]*9)):
   with tempfile.TemporaryDirectory()as d:
    with self.assertRaisesRegex(AdapterError,'MEMBERSHIP'):self.run_inventory(self.fixture(d),reader)
 def test_target_split_and_wrong_task_rejected(self):
  for env in({'env_name':'StackCans','env_kwargs':{'obj_instance_split':'target'}},{'env_name':'Other','env_kwargs':{'obj_instance_split':'pretrain'}}):
   with tempfile.TemporaryDirectory()as d:
    b=self.fixture(d);p=Path(b['root'])/'extras/dataset_meta.json';p.write_text(json.dumps({'env_args':env}))
    with self.assertRaisesRegex(AdapterError,'IDENTITY'):self.run_inventory(b)
 def test_proof_identity_is_rechecked_not_just_its_status(self):
  with tempfile.TemporaryDirectory()as d:
   b=self.fixture(d);p=Path(b['proof']['path']);v=json.loads(p.read_text());v['task']='Other';p.write_text(json.dumps(v));b['proof']['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
   with self.assertRaisesRegex(AdapterError,'PROOF_IDENTITY'):self.run_inventory(b)
 def test_missing_native_assets_are_not_inventoried(self):
  with tempfile.TemporaryDirectory()as d:
   b=self.fixture(d);(Path(b['root'])/'extras/episode_000000/states.npz').unlink()
   with self.assertRaisesRegex(AdapterError,'NO_MOUNTED_COMPLETE'):self.run_inventory(b)
 def test_frozen_val_episode_cannot_expand_to_unproved_parents(self):
  with tempfile.TemporaryDirectory()as d:
   b=self.fixture(d);p=Path(b['proof']['path']);p.write_text(json.dumps(dict(status='SOURCE_PREFLIGHT_PASS',task='StackCans',source=dict(root=b['root'],domain='pretrain',kind='composite',official_registry_path=b['official_registry_path'],episode_index=0))));b['proof_kind']='frozen_episode';b['proof']['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
   self.assertEqual(len(self.run_inventory(b)['parents']),1)
 def test_changed_proof_or_anchor_rejected(self):
  for field in('proof','anchor'):
   with tempfile.TemporaryDirectory()as d:
    b=self.fixture(d)
    p=Path(b['proof']['path'])if field=='proof'else Path(b['root'])/'meta/episodes.jsonl';p.write_text(p.read_text()+' ')
    with self.assertRaises(AdapterError):self.run_inventory(b)
 def test_bounded_limit_required(self):
  with tempfile.TemporaryDirectory()as d:
   b=self.fixture(d)
   for limit in(0,-1,201,True):
    with self.assertRaises(AdapterError):self.run_inventory(b,limit=limit)

if __name__=='__main__':unittest.main()
