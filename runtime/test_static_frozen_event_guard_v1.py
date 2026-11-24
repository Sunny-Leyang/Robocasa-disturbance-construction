import ast,unittest
from static_frozen_event_guard_v1 import patch_worker,require_frozen_event
class EventIdentityTest(unittest.TestCase):
 def test_recorded_disagreement_rejected(self):
  with self.assertRaisesRegex(ValueError,'FROZEN_EVENT_REQUIRES_VERSIONED_CANDIDATE'):require_frozen_event(647,687)
 def test_same_event_allowed(self):require_frozen_event(647,647)
 def test_no_coercion(self):
  for a,b in [('647',647),(True,1),(647,647.)]:
   with self.assertRaises(ValueError):require_frozen_event(a,b)
 def test_guard_runs_before_geometry(self):
  raw="CODE=Path('fixture')\ndef worker():\n event,first=choose_event(rows,5,len(states)-1,allowed);segment=subtask_span(stages,names,ids,event)\n geometry(event)\n"
  result=patch_worker(raw);ns={};exec(result,dict(Path=lambda x:x),ns)
  self.assertLess(result.index('require_frozen_event(event,derived_event)'),result.index('geometry(event)'))
  self.assertNotIn('event,first=choose_event(',result.replace('derived_event,first=choose_event(',''))
 def test_template_drift_rejected(self):
  with self.assertRaises(ValueError):patch_worker('')
if __name__=='__main__':unittest.main()
