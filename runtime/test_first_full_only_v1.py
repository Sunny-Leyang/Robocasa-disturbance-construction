import unittest
from first_full_only_v1 import wrap_selector, original_cooldown_holds

class FirstFullScope(unittest.TestCase):
    def identity(self, row, owners):
        if row['task'] not in owners:raise ValueError('Q9_REJECTED')
        return row['family'],row['task']
    def test_old_task_is_held_even_when_it_is_the_only_ready_job(self):
        calls=[]
        def original(rows,*args):
            calls.append(rows);return (rows[0]if rows else None),{'status':'ORIGINAL_SELECTOR'}
        selected,audit=wrap_selector(original,self.identity)(
            [{'id':'old','family':'D3','task':'PlaceFoodInBowls'}],
            {'PlaceFoodInBowls':True},{},{('D3','PlaceFoodInBowls'):2})
        self.assertIsNone(selected);self.assertEqual(calls,[[]]);self.assertTrue(audit['first_full_only'])
    def test_missing_task_is_still_decided_by_original_selector(self):
        rows=[{'id':'new','family':'D3','task':'AlcoholServingPrep'}]
        def refuse(rows,*args):return None,{'status':'ORIGINAL_GATE_REJECTED'}
        selected,audit=wrap_selector(refuse,self.identity)(rows,{'AlcoholServingPrep':True},{},{('D3','AlcoholServingPrep'):0})
        self.assertIsNone(selected);self.assertEqual(audit['status'],'ORIGINAL_GATE_REJECTED')
    def test_accepted_missing_job_retains_identity(self):
        row={'id':'new','family':'D3','task':'AlcoholServingPrep'}
        selected,_=wrap_selector(lambda rows,*args:(rows[0],{}),self.identity)(
            [row],{'AlcoholServingPrep':True},{},{('D3','AlcoholServingPrep'):0})
        self.assertIs(selected,row)
    def test_unknown_count_and_non_q9_fail_closed(self):
        for count in (None,True,-1):
            selected,_=wrap_selector(lambda rows,*args:(rows[0]if rows else None,{}),self.identity)(
                [{'id':'x','family':'D1','task':'X'}],{'X':True},{},{('D1','X'):count})
            self.assertIsNone(selected)
    def test_original_cannot_return_a_job_outside_the_filtered_scope(self):
        with self.assertRaisesRegex(ValueError,'SCOPE_CHANGED'):
            wrap_selector(lambda *args:({'family':'D3','task':'Old'},{}),self.identity)(
                [],{'Old':True},{},{('D3','Old'):1})
    def test_cooled_task_does_not_block_unrelated_first_task(self):
        a={'id':'a','family':'D3','task':'AlcoholServingPrep','stage':'static'}
        b={'id':'b','family':'D1','task':'RestockBowls','stage':'static'}
        costs={('D3','AlcoholServingPrep'):{'failed_parents':3,'last_failure_at':100}}
        selector=wrap_selector(lambda rows,*args:(rows[0]if rows else None,{}),self.identity,
                               lambda:(costs,200))
        chosen,audit=selector([a,b],{a['task']:True,b['task']:True},{},
                             {('D3',a['task']):0,('D1',b['task']):0})
        self.assertIs(chosen,b)
        self.assertEqual(audit['scope_held_jobs'][0]['reason'],'ORIGINAL_STATIC_FAILURE_COOLDOWN')
    def test_original_900_second_cooldown_and_height_revision_are_unchanged(self):
        row={'family':'D3','task':'A','stage':'static'}
        cost={('D3','A'):{'failed_parents':3,'last_failure_at':100}}
        self.assertTrue(original_cooldown_holds(row,cost,999))
        self.assertFalse(original_cooldown_holds(row,cost,1000))
        cost[('D3','A')]['has_new_height_revision']=True
        self.assertFalse(original_cooldown_holds(row,cost,200))
        row['stage']='prefix';cost[('D3','A')]['has_new_height_revision']=False
        self.assertFalse(original_cooldown_holds(row,cost,200))

if __name__=='__main__':unittest.main()
