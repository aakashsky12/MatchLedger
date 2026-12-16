import test_api
import main


class ApprovalTests(test_api.unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    register_admin = test_api.ApiTests.register_admin

    def test_review(self):
        c = self.client
        url = '/api/batches/1/reviews'
        self.assertEqual(c.get(url).status_code,401)
        self.register_admin()
        self.assertEqual(c.get('/api/batches/0/reviews').status_code,404)
        for _ in range(2):
            self.assertEqual(c.post('/api/batches',content=(main.ROOT/'sample.csv').read_bytes(),
                                    headers={'Content-Type':'text/csv'}).status_code,201)
        items = c.get(url).json()
        self.assertEqual(len(items),7)
        item = next(i for i in items if i['invoice']=='INV-1045')
        self.assertEqual(item['total'],3045000)
        path = url+'/'+str(item['id'])
        data = dict(status='Rejected',revision=0,comment=' ')
        self.assertEqual(c.post(path,json=data).status_code,422)
        data['comment']='Check amount'
        self.assertEqual(c.post(path,json=data).status_code,201)
        data['status']='Approved'
        self.assertEqual(c.post(path,json=data).status_code,409)
        c.post('/api/users',json=dict(email='review@example.com',password='review-test-pass'))
        c.post('/api/auth/logout')
        self.assertEqual(c.post(path,json=data).status_code,401)
        c.post('/api/auth/login',json=dict(email='review@example.com',password='review-test-pass'))
        self.assertEqual(item['duplicates'],[2])
        self.assertEqual(c.post(path,json=dict(status='Approved',revision=1)).status_code,422)
        self.assertEqual(c.post(path,json=dict(status='Approved',revision=1,comment='Verified original')).status_code,201)
        history=next(i for i in c.get(url).json() if i['id']==item['id'])['history']
        self.assertEqual([e['status'] for e in history],['Rejected','Approved'])
        self.assertEqual(history[1]['email'],'review@example.com')
        self.assertTrue(all(i['status']=='Pending' for i in c.get('/api/batches/2/reviews').json()))
