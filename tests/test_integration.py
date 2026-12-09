"""Opt-in integration tests on the installed synthetic databases.
Run: $env:VTBDQ_TEST_MYSQL='1'; PY -m unittest discover -s tests -v
Tests leave execution history and audit events, but clean up temporary metadata.
"""
import json
import os
import unittest
from app import create_app, db
from app.catalog import CATALOG
from app.checks import compile_check
from app.engine import RULE_JOIN, run_batch

@unittest.skipUnless(os.environ.get('VTBDQ_TEST_MYSQL')=='1','MySQL integration is opt-in')
class MySQLIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=create_app()
        cls.app.config['TESTING']=True

    def setUp(self):
        self.client=self.app.test_client()

    def as_user(self, user_id=1):
        with self.client.session_transaction() as session:
            session['user_id']=user_id
            session['csrf']='test-token'

    def test_01_import_counts(self):
        with self.app.app_context():
            for section in CATALOG:
                count=db.query('SELECT COUNT(*) n FROM '+section,one=True)['n']
                self.assertGreaterEqual(count,4 if section=='users' else 20,section)
            for row in db.query('SELECT schema_name,table_name FROM datasets'):
                with db.source_connection(db.query('SELECT * FROM sources LIMIT 1',one=True)) as conn:
                    with conn.cursor() as cur:
                        cur.execute('SELECT COUNT(*) n FROM `'+row['schema_name']+'`.`'+row['table_name']+'`')
                        self.assertGreaterEqual(cur.fetchone()['n'],20)

    def test_02_login_credentials(self):
        for username in ('admin','guest'):
            c=self.app.test_client()
            c.get('/login')
            with c.session_transaction() as session: token=session['csrf']
            response=c.post('/login',data={'username':username,'password':username,'csrf_token':token})
            self.assertEqual(response.status_code,302)
            self.assertEqual(c.get('/').status_code,200)

    def test_03_every_list_detail_and_filter(self):
        self.as_user()
        for section in CATALOG:
            for path in ('/'+section,'/'+section+'?q=несуществующая_запись&date_from=2020-01-01','/'+section+'/1','/'+section+'/export'):
                with self.subTest(path=path):
                    response=self.client.get(path)
                    self.assertEqual(response.status_code,200,response.get_data(as_text=True)[:500])
            page=self.client.get('/'+section).get_data(as_text=True)
            self.assertIn('aria-label="Фильтры"',page)
        self.assertEqual(self.client.get('/?source_id=1&dimension=completeness').status_code,200)
        self.assertEqual(self.client.get('/reports?dataset_id=1').status_code,200)
        self.assertEqual(self.client.get('/reports/export?dataset_id=1').status_code,200)

    def test_04_guest_cannot_mutate(self):
        self.as_user(2)
        paths=['/checks/run','/sources/1/test','/violations/1/incident']
        for section in ('sources','datasets','attributes','rules','violations','incidents','users'):
            self.assertEqual(self.client.get('/'+section+'/1/edit').status_code,403)
            paths.extend(['/'+section+'/1/edit','/'+section+'/new'])
        for path in paths:
            self.assertEqual(self.client.post(path,data={'csrf_token':'test-token'}).status_code,403,path)
        for section in CATALOG:
            self.assertEqual(self.client.get('/'+section).status_code,200,section)
        page=self.client.get('/users').get_data(as_text=True)
        self.assertNotIn('password_hash',page)
        self.assertNotIn('Редактировать',page)

    def test_05_role_matrix_and_csrf(self):
        self.as_user(4)
        self.assertEqual(self.client.get('/users').status_code,403)
        self.assertEqual(self.client.post('/checks/run',data={'csrf_token':'test-token'}).status_code,403)
        self.as_user(3)
        self.assertEqual(self.client.get('/rules/1/edit').status_code,200)
        self.assertEqual(self.client.get('/sources/1/edit').status_code,403)
        self.as_user(1)
        self.assertEqual(self.client.post('/checks/run',data={}).status_code,400)
        self.assertEqual(self.client.get('/checks/run').status_code,405)

    def test_06_read_only_warehouse(self):
        with self.app.app_context():
            source=db.query('SELECT * FROM sources LIMIT 1',one=True)
            with db.source_connection(source) as conn:
                with conn.cursor() as cur:
                    with self.assertRaises(Exception):
                        cur.execute('UPDATE vtbdq_warehouse.retail_loans SET amount=amount WHERE id=-1')
            with db.get_db().cursor() as cur:
                with self.assertRaises(Exception): cur.execute('SELECT * FROM vtbdq_warehouse.retail_loans LIMIT 1')

    def test_07_real_batch_all_templates(self):
        with self.app.app_context():
            before=db.query('SELECT COUNT(*) n FROM runs',one=True)['n']
            results=run_batch(user_id=1)
            self.assertEqual(len(results),140)
            self.assertEqual(db.query('SELECT COUNT(*) n FROM runs',one=True)['n'],before+140)
            self.assertEqual(sum(r['status']=='ERROR' for r in results),0)
            for status in ('PASS','WARNING','FAIL'):
                self.assertTrue(any(r['status']==status for r in results),status)
            scores=db.query('SELECT * FROM runs ORDER BY id DESC LIMIT 140')
            for result in scores:
                self.assertEqual(float(result['dq_score']),round((result['total_count']-result['failed_count'])/result['total_count']*100,4))
                self.assertEqual(db.query('SELECT COUNT(*) n FROM metrics WHERE run_id=%s',(result['id'],),one=True)['n'],1)

    def test_08_error_isolation_and_empty(self):
        with self.app.app_context():
            original=db.query('SELECT * FROM rules WHERE id=1',one=True)
            try:
                db.execute("UPDATE rules SET check_type='REGULAR EXPRESSION',parameters=%s WHERE id=1",(json.dumps({'pattern':'['}),))
                db.commit()
                results=run_batch([1,2],1)
                self.assertEqual(results[0]['status'],'ERROR')
                self.assertNotEqual(results[1]['status'],'ERROR')
                row=db.query('SELECT * FROM runs WHERE id=%s',(results[0]['id'],),one=True)
                self.assertIsNone(row['dq_score'])
                self.assertIn('MySQL',row['error_text'])
            finally:
                db.execute('UPDATE rules SET check_type=%s,parameters=%s WHERE id=1',(original['check_type'],original['parameters']));db.commit()
                run_batch([1],1)

    def test_09_metadata_validation_and_create(self):
        self.as_user()
        for section in ('sources','datasets','attributes','rules','users'):
            self.assertEqual(self.client.get('/'+section+'/new').status_code,200)
        form={'csrf_token':'test-token','name':'Тестовая сверка суммы платежа','description':'Контроль согласованности платежа','dataset_id':'8','attribute_id':'','dimension':'consistency','check_type':'SQL','parameters':'{"condition":"balance <= amount"}','threshold':'0','severity':'Medium','active':'1','schedule_minutes':'0'}
        response=self.client.post('/rules/new',data=form)
        self.assertEqual(response.status_code,302)
        record_id=int(response.headers['Location'].split('/')[-1])
        try:
            bad=form|{'parameters':'{"condition":"SLEEP(10)=0"}'}
            self.assertEqual(self.client.post('/rules/'+str(record_id)+'/edit',data=bad).status_code,422)
            self.assertEqual(self.client.post('/rules/'+str(record_id)+'/edit',data=form|{'attribute_id':'1'}).status_code,422)
        finally:
            with self.app.app_context(): db.execute('DELETE FROM rules WHERE id=%s',(record_id,));db.commit()

    def test_10_incident_idempotence(self):
        self.as_user(3)
        with self.app.app_context():
            v=db.query('SELECT v.id FROM violations v LEFT JOIN incidents i ON i.violation_id=v.id WHERE i.id IS NULL ORDER BY v.id DESC LIMIT 1',one=True)['id']
        first=self.client.post(f'/violations/{v}/incident',data={'csrf_token':'test-token'})
        second=self.client.post(f'/violations/{v}/incident',data={'csrf_token':'test-token'})
        self.assertEqual(first.status_code,302)
        self.assertEqual(second.status_code,302)
        with self.app.app_context():
            self.assertEqual(db.query('SELECT COUNT(*) n FROM incidents WHERE violation_id=%s',(v,),one=True)['n'],1)
            db.execute('DELETE FROM incidents WHERE violation_id=%s',(v,));db.execute("UPDATE violations SET status='NEW' WHERE id=%s",(v,));db.commit()

    def test_11_modulo_and_literal_percent(self):
        with self.app.app_context():
            source=db.query('SELECT * FROM sources LIMIT 1',one=True)
            rule=dict(schema_name='vtbdq_warehouse',table_name='branches',attribute_name=None,check_type='SQL',parameters={'condition':"id % 2 = 0 AND code LIKE 'VTB%'"})
            sql,params=compile_check(rule,['id','code'])
            with db.source_connection(source) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql,params)
                    self.assertEqual(cur.fetchone()['failed'],30)

    def test_12_real_http_server(self):
        from waitress import create_server
        from threading import Thread
        from http.cookiejar import CookieJar
        from urllib.request import build_opener, HTTPCookieProcessor, Request
        from urllib.parse import urlencode
        import re
        server=create_server(self.app,host='127.0.0.1',port=18080,threads=2)
        thread=Thread(target=server.run,daemon=True)
        thread.start()
        opener=build_opener(HTTPCookieProcessor(CookieJar()))
        try:
            with opener.open('http://127.0.0.1:18080/login',timeout=5) as response:
                html=response.read().decode('utf-8')
            token=re.search(r'name="csrf_token" value="([a-f0-9]+)"',html).group(1)
            data=urlencode({'username':'guest','password':'guest','csrf_token':token}).encode()
            with opener.open(Request('http://127.0.0.1:18080/login',data=data),timeout=5) as response:
                self.assertEqual(response.status,200)
                self.assertEqual(response.headers['X-Frame-Options'],'DENY')
                self.assertIn('Режим просмотра',response.read().decode('utf-8'))
            with opener.open('http://127.0.0.1:18080/rules?dataset_id=2',timeout=5) as response:
                html=response.read().decode('utf-8')
                self.assertIn('Потребительские кредиты',html)
                self.assertIn('Найдено: 7',html)
        finally:
            server.close()
