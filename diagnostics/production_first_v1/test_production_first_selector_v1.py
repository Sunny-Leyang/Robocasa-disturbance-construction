import unittest
from production_first_selector_v1 import wrap_selector
class SelectionTests(unittest.TestCase):
 def setUp(self):
  self.proof={'a':dict(independent_replay_readback='PASS',candidate_fingerprint='cfg',canonical_parent='new',event=100,frames=101,first_over_09=None,max_l2=.03)}
  self.old=set();self.calls=[]
  def original(rows,owners,approved,counts,*args,**kwargs):
   self.calls.append(counts);return (rows[0]if rows and not rows[0].get('blocked')else None),{}
  self.select=wrap_selector(original,lambda r,o:('D3','Task'),lambda:(self.proof,self.old),lambda:({},0))
  self.row=dict(id='a',family='D3',task='Task',stage='prefix',canonical_parent='new',config_fingerprint='cfg',event=100)
 def run_select(self):return self.select([self.row],{}, {},{('D3','Task'):17})[0]
 def test_covered_task_new_parent_real_counts(self):
  self.assertIsNotNone(self.run_select());self.assertTrue(all(c[('D3','Task')]==17 for c in self.calls))
 def test_historical_parent_blocked(self):
  self.old.add('new');self.assertIsNone(self.run_select())
 def test_prior_crossing_event_pass_blocked(self):
  self.proof['a']['first_over_09']=4;self.assertIsNone(self.run_select())
 def test_changed_event_blocked(self):
  self.row['event']=99;self.assertIsNone(self.run_select())
 def test_original_rejection_preserved(self):
  self.row['blocked']=True;self.assertIsNone(self.run_select())
 def test_missing_readback_blocked(self):
  self.proof.clear();self.assertIsNone(self.run_select())
if __name__=='__main__':unittest.main()
