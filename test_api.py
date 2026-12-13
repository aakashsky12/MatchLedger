import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import main


class ApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(main, 'DB', str(Path(folder.name) / 'test.db')))
        self.client = self.enterContext(TestClient(main.app))

    def upload(self, data):
        return self.client.post('/api/batches', content=data, headers={'Content-Type': 'text/csv'})

    def test_round_trip(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        result = self.upload(self.client.get('/sample.csv').content)
        self.assertEqual(result.status_code, 201)
        number = result.json()['id']
        rows = self.client.get(f'/api/batches/{number}').json()
        self.assertEqual(rows, self.client.get('/api/batches/0').json())
        self.assertEqual(sum(bool(r['issues']) for r in rows), 3)
        self.assertEqual(sum(max(0, r['variance']) for r in rows), 466000)

    def test_atomic_validation(self):
        source = self.client.get('/sample.csv').content
        self.upload(source)
        self.assertEqual(self.upload(source + b'incomplete').status_code, 422)
        self.assertEqual(len(self.client.get('/api/batches').json()), 1)

    def test_limits(self):
        self.assertEqual(self.upload(b'x' * 512001).status_code, 413)
        self.assertEqual(self.client.get('/api/batches/32').status_code, 404)

    def test_three_files(self):
        data = {name: (main.ROOT / (name + '.csv')).read_text()
                for name in ('orders', 'receipts', 'invoices')}
        response = self.client.post('/api/batches', json=data)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get('/api/batches/1').json(),
                         self.client.get('/api/batches/0').json())

    def test_vendor_mismatch(self):
        data = {name: (main.ROOT / (name + '.csv')).read_text()
                for name in ('orders', 'receipts', 'invoices')}
        data['orders'] = data['orders'].replace('Konkan Packaging', 'Other')
        self.assertEqual(self.client.post('/api/batches', json=data).status_code, 422)
        self.assertEqual(self.client.get('/api/batches').json(), [])
