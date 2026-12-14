import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import main


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        engine = create_engine('sqlite:///' + str(Path(self.temp.name) / 'test.db'))
        self.addCleanup(engine.dispose)
        self.engine_patch = patch.object(main, 'engine', engine)
        self.engine_patch.start()
        self.addCleanup(self.engine_patch.stop)
        self.client = self.enterContext(TestClient(main.app))

    def register_admin(self):
        result = self.client.post('/api/auth/register',
                                  json={'email':'admin@example.com','password':'a-strong-password'})
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()['role'], 'admin')

    def test_bootstrap_auth_and_round_trip(self):
        self.assertEqual(self.client.get('/health').json(), {'status':'ok'})
        self.assertTrue(self.client.get('/api/auth/status').json()['setup_required'])
        self.assertEqual(self.client.get('/api/batches').status_code, 401)
        self.register_admin()
        self.assertEqual(self.client.get('/api/auth/me').json()['role'], 'admin')
        self.assertEqual(self.client.post('/api/auth/register',json={'email':'x@y.com','password':'abcdefghijk'}).status_code, 403)
        result = self.client.post('/api/batches', content=(main.ROOT/'sample.csv').read_bytes(),
                                  headers={'Content-Type':'text/csv'})
        self.assertEqual(result.status_code, 201, result.text)
        number = result.json()['id']
        rows = self.client.get(f'/api/batches/{number}').json()
        self.assertEqual(rows, self.client.get('/api/batches/0').json())
        self.assertEqual(sum(bool(r['issues']) for r in rows), 3)

    def test_three_files_and_analytics(self):
        self.register_admin()
        data = {name:(main.ROOT/(name+'.csv')).read_text() for name in ('orders','receipts','invoices')}
        response=self.client.post('/api/batches',json=data)
        self.assertEqual(response.status_code,201,response.text)
        rows=self.client.get('/api/batches/1').json()
        self.assertEqual(rows,self.client.get('/api/batches/0').json())
        analytics=self.client.get('/api/analytics').json()
        self.assertEqual(analytics['lines'],8)
        self.assertEqual(analytics['exceptions'],3)

    def test_reviewer_can_read_but_cannot_import(self):
        self.register_admin()
        created=self.client.post('/api/users',json={'email':'reviewer@example.com',
             'password':'reviewer-password','role':'reviewer'})
        self.assertEqual(created.status_code,201,created.text)
        self.client.post('/api/auth/logout')
        self.assertEqual(self.client.post('/api/auth/login',json={'email':'reviewer@example.com',
             'password':'reviewer-password'}).status_code,200)
        self.assertEqual(self.client.get('/api/batches').status_code,200)
        denied=self.client.post('/api/batches',content=(main.ROOT/'sample.csv').read_bytes(),
                                headers={'Content-Type':'text/csv'})
        self.assertEqual(denied.status_code,403)

    def test_pdf_and_limits(self):
        self.register_admin()
        self.assertEqual(self.client.post('/api/documents/extract',content=b'bad',
             headers={'Content-Type':'application/pdf'}).status_code,422)
        self.assertEqual(self.client.post('/api/batches',content=b'x'*512001,
             headers={'Content-Type':'text/csv'}).status_code,413)
        self.assertEqual(self.client.get('/api/batches/32').status_code,404)

    def test_login_rejects_bad_password(self):
        self.register_admin()
        self.client.post('/api/auth/logout')
        response=self.client.post('/api/auth/login',json={'email':'admin@example.com','password':'incorrect-password'})
        self.assertEqual(response.status_code,401)
