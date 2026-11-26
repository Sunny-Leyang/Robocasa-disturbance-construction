"""Counter/clock fixture; engineering Full never implies successful injection."""
import unittest,tempfile,json,sqlite3,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import orchestrator as o
import autonomy_status as status

class Accounting(unittest.TestCase):
 def test_actual_recorded_ledger_clock_and_unknown_historical_injection(self):
  with tempfile.TemporaryDirectory()as name:
   root=Path(name);service=root/'resident';service.mkdir();clock=time.time()-10
   rows=[dict(execution_id='legacy',family='D1',source_task='RestockBowls',engineering='AUTO_ENGINEERING_PASS'),dict(execution_id='new',family='D2',source_task='PackIdenticalLunches',engineering='AUTO_ENGINEERING_PASS',successful_injection=True)]
   (service/'production_index.json').write_text(json.dumps(dict(samples=rows)))
   with sqlite3.connect(root/'production_events_v1.sqlite3')as db:
    db.execute('create table events(recorded real,execution_id text,phase text,status text)')
    for _ in range(2):db.execute('insert into events values(?,?,?,?)',(clock,'new','injection','SUCCESSFULLY_INJECTED'))
   store=o.Store(root/'orchestrator.sqlite3');store.close();(root/'SUPERVISOR_STATUS.json').write_text('{}');(root/'AUTOMATIC_SUPPLY_STATUS.v1.json').write_text('{}');owners=root/'owners.json';owners.write_text(json.dumps(dict(rows=[dict(family='D1',task='RestockBowls',split='TRAIN'),dict(family='D2',task='PackIdenticalLunches',split='TRAIN')])))
   config=dict(root=str(root),orchestrator=dict(path=str(root/'orchestrator.py')),autonomy=dict(service_root=str(service),continuation_root=str(root),q9_owners=dict(path=str(owners))))
   with patch.object(status.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='0,0,1',stderr='')):v=status.inspect(config)
   self.assertEqual(v['families']['D1']['verified_successful_injections'],0);self.assertEqual(v['families']['D1']['historical_injection_unknown'],1)
   self.assertEqual(v['families']['D2']['verified_successful_injections'],1);self.assertEqual(v['throughput']['successful_injections_last_hour'],1);self.assertEqual(v['last_successful_injection_at'],clock)
if __name__=='__main__':unittest.main()
