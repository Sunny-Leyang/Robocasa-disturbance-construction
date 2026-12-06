"""Isolated core SQLite phase identity and existing CLI protocol regressions."""
import json,sqlite3,tempfile,types,unittest
from pathlib import Path
from orchestrator import Store,sha
from resident_port import ResidentPort,stage_id
from factory_packet_protocol_v2 import parse_factory_packet

class PortRecovery(unittest.TestCase):
 def test_pretty_json_is_one_complete_packet(self):self.assertEqual(parse_factory_packet('note\n{\n "status":"PASS",\n "gpu_used":false\n}\n'),{'status':'PASS','gpu_used':False})
 def test_duplicate_packet_rejected(self):
  with self.assertRaises(ValueError):parse_factory_packet('{"status":"PASS"}\n{"status":"PASS"}')
 def test_core_id_advances_to_distinct_prefix_stage_job(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);store=Store(root/'audit.db');self.addCleanup(store.close);db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
   db.execute('CREATE TABLE candidate(id,family,task,parent,episode,event,status,spec,spec_sha,lease,attempts)')
   source=root/'static.json';source.write_text('{"phase":"static"}')
   row=dict(id='stable-core-candidate',family='D2',task='PackIdenticalLunches',parent='a'*64,episode=8,event=998,status='LEASE_IN_FLIGHT',spec=str(source),spec_sha=sha(source),lease='/fixture/static-lease',attempts=1)
   db.execute('INSERT INTO candidate VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(row.values()))
   port=ResidentPort.__new__(ResidentPort);port.db=db;port.children={};port.config={}
   def normalize(rows,owners):
    return [dict(r,canonical_parent='a'*64,config_fingerprint='b'*64,stage=json.loads(Path(r['spec']).read_text())['phase'])for r in rows],[]
   port.r=types.SimpleNamespace(controlled_context=types.SimpleNamespace(normalize_eligible_rows=normalize),q9_guard=types.SimpleNamespace(owners=lambda:{}))
   port.adopt_core(store);old_id=stage_id(row,'static',claimed=True);self.assertIsNotNone(store.get(old_id));store.update(old_id,'STAGE_COMPLETED')
   source=root/'prefix.json';source.write_text('{"phase":"prefix"}');row.update(spec=str(source),spec_sha=sha(source),lease='/fixture/prefix-lease',attempts=1)
   db.execute('UPDATE candidate SET spec=?,spec_sha=?,lease=?',(row['spec'],row['spec_sha'],row['lease']));port.adopt_core(store)
   new_id=stage_id(row,'prefix',claimed=True);self.assertNotEqual(old_id,new_id);self.assertIsNotNone(store.get(new_id));self.assertEqual(json.loads(store.get(new_id)['payload'])['core_candidate_id'],'stable-core-candidate')
if __name__=='__main__':unittest.main()
