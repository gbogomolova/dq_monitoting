import unittest
from decimal import Decimal
from app.checks import compile_check, custom_condition, evaluate
from app.analytics import weighted


class CheckSemantics(unittest.TestCase):
    def test_empty_and_exact_threshold(self):
        self.assertEqual(evaluate(0,0,0),(None,'WARNING'))
        self.assertEqual(evaluate(100,0,0),(Decimal('100.0000'),'PASS'))
        self.assertEqual(evaluate(100,2,2),(Decimal('98.0000'),'WARNING'))
        self.assertEqual(evaluate(100,3,2),(Decimal('97.0000'),'FAIL'))
        self.assertEqual(evaluate(3,1,Decimal('33.3333'))[1],'FAIL')
        self.assertEqual(evaluate(100,100,100)[1],'WARNING')

    def test_invalid_counters(self):
        with self.assertRaises(ValueError): evaluate(1,2,0)

    def test_weighting_excludes_errors_and_empty(self):
        rows=[dict(dq_score=100,weight=1,status='PASS'),dict(dq_score=80,weight=4,status='FAIL'),dict(dq_score=None,weight=4,status='ERROR'),dict(dq_score=None,weight=1,status='WARNING')]
        self.assertEqual(weighted(rows),84.0)
        self.assertIsNone(weighted([]))

    def test_sql_allows_bank_predicate(self):
        result=custom_condition("balance <= amount AND currency IN ('RUB','USD')",['balance','amount','currency'])
        self.assertIn('t.`balance`',result)

    def test_sql_rejects_injection_and_functions(self):
        for condition in ['1=1; DELETE FROM users','SLEEP(10)=0','EXISTS (SELECT 1)','amount > 0 --x','amount /*x*/ > 0','LOAD_FILE(\'/etc/passwd\') IS NOT NULL','@x=1','amount(5)>0','other.amount=1']:
            with self.subTest(condition=condition):
                with self.assertRaises(ValueError): custom_condition(condition,['amount'])

    def test_templates_keep_values_bound(self):
        rule=dict(check_type='RANGE',schema_name='vtbdq_warehouse',table_name='retail_loans',attribute_name='amount',parameters={'min':0,'max':100})
        sql,params=compile_check(rule,['amount'])
        self.assertIn('BETWEEN %s AND %s',sql)
        self.assertEqual(params,(Decimal(0),Decimal(100)))

    def test_reject_identifier_injection(self):
        rule=dict(check_type='NOT NULL',schema_name='x; DROP DATABASE x',table_name='retail_loans',attribute_name='amount',parameters={})
        with self.assertRaises(ValueError): compile_check(rule,['amount'])

if __name__=='__main__': unittest.main()
